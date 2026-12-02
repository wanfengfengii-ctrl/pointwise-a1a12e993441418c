from __future__ import annotations

import json
import sqlite3
from typing import TypedDict

from counter.errors import Conflict, Deferred
from counter.exchange import (
    assert_same_ticket,
    paper_item,
    transfer_item,
    validate_ack,
    validate_evidence,
)
from handover.shift import get_shift
from release.pages import resolve_entrance_page


class PickupTicket(TypedDict):
    ticket_id: int
    shift_id: str
    edition_id: int
    entrance: str
    page: dict
    range: dict


class Transfer(TypedDict):
    transfer_id: int
    request_id: str
    from_shift: str
    to_shift: str
    ticket_ids: list[int]


class _Resolution(TypedDict, total=False):
    ticket_id: int
    shift_id: str
    transfer_id: int | None
    receipt: dict


class PickupDeskRepository:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def initialize(self) -> None:
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS pickup_tickets (
                ticket_id INTEGER PRIMARY KEY,
                request_id TEXT NOT NULL UNIQUE,
                shift_id TEXT NOT NULL REFERENCES shifts(shift_id),
                edition_id INTEGER NOT NULL,
                entrance TEXT NOT NULL,
                payload TEXT NOT NULL
            )
        ''')
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS pickup_transfers (
                transfer_id INTEGER PRIMARY KEY,
                request_id TEXT NOT NULL UNIQUE,
                payload TEXT NOT NULL
            )
        ''')
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS pickup_resolutions (
                ticket_id INTEGER PRIMARY KEY REFERENCES pickup_tickets(ticket_id),
                shift_id TEXT,
                transfer_id INTEGER,
                device_issue_id INTEGER,
                receipt TEXT
            )
        ''')

    # -- tickets ---------------------------------------------------------

    @staticmethod
    def _ticket_from_row(row: tuple | None) -> PickupTicket | None:
        if row is None:
            return None
        return json.loads(row[0])

    def add_ticket(self, ticket: PickupTicket, request_id: str) -> None:
        self.connection.execute(
            '''INSERT INTO pickup_tickets
               (ticket_id, request_id, shift_id, edition_id, entrance, payload)
               VALUES (?, ?, ?, ?, ?, ?)''',
            (
                ticket['ticket_id'], request_id, ticket['shift_id'],
                ticket['edition_id'], ticket['entrance'], json.dumps(ticket),
            ),
        )

    def next_ticket_id(self) -> int:
        return self.connection.execute(
            'SELECT COALESCE(MAX(ticket_id), 0) + 1 FROM pickup_tickets'
        ).fetchone()[0]

    def load_ticket(self, ticket_id: int) -> PickupTicket | None:
        return self._ticket_from_row(self.connection.execute(
            'SELECT payload FROM pickup_tickets WHERE ticket_id = ?', (ticket_id,)
        ).fetchone())

    def load_ticket_by_request(self, request_id: str) -> PickupTicket | None:
        return self._ticket_from_row(self.connection.execute(
            'SELECT payload FROM pickup_tickets WHERE request_id = ?', (request_id,)
        ).fetchone())

    def list_shift_tickets(self, shift_id: str) -> list[PickupTicket]:
        rows = self.connection.execute(
            'SELECT payload FROM pickup_tickets WHERE shift_id = ? ORDER BY ticket_id',
            (shift_id,),
        ).fetchall()
        return [json.loads(row[0]) for row in rows]

    # -- transfers -------------------------------------------------------

    def add_transfer(self, transfer: Transfer) -> None:
        self.connection.execute(
            'INSERT INTO pickup_transfers (transfer_id, request_id, payload) VALUES (?, ?, ?)',
            (transfer['transfer_id'], transfer['request_id'], json.dumps(transfer)),
        )

    def next_transfer_id(self) -> int:
        return self.connection.execute(
            'SELECT COALESCE(MAX(transfer_id), 0) + 1 FROM pickup_transfers'
        ).fetchone()[0]

    def load_transfer(self, transfer_id: int) -> Transfer | None:
        row = self.connection.execute(
            'SELECT payload FROM pickup_transfers WHERE transfer_id = ?', (transfer_id,)
        ).fetchone()
        return None if row is None else json.loads(row[0])

    def load_transfer_by_request(self, request_id: str) -> Transfer | None:
        row = self.connection.execute(
            'SELECT payload FROM pickup_transfers WHERE request_id = ?', (request_id,)
        ).fetchone()
        return None if row is None else json.loads(row[0])

    def load_transfer_from(self, from_shift: str) -> Transfer | None:
        rows = self.connection.execute(
            'SELECT payload FROM pickup_transfers ORDER BY transfer_id'
        ).fetchall()
        for row in rows:
            transfer = json.loads(row[0])
            if transfer['from_shift'] == from_shift:
                return transfer
        return None

    def load_transfer_from_to(self, to_shift: str) -> Transfer | None:
        rows = self.connection.execute(
            'SELECT payload FROM pickup_transfers ORDER BY transfer_id'
        ).fetchall()
        for row in rows:
            transfer = json.loads(row[0])
            if transfer['to_shift'] == to_shift:
                return transfer
        return None

    # -- resolutions -----------------------------------------------------

    def load_resolution(self, ticket_id: int) -> _Resolution | None:
        row = self.connection.execute(
            '''SELECT ticket_id, shift_id, transfer_id, device_issue_id, receipt
               FROM pickup_resolutions WHERE ticket_id = ?''', (ticket_id,)
        ).fetchone()
        if row is None:
            return None
        resolution: _Resolution = {
            'ticket_id': row[0],
            'shift_id': row[1],
            'transfer_id': row[2],
        }
        if row[4] is not None:
            resolution['receipt'] = json.loads(row[4])
        return resolution

    def record_evidence(self, receipt: dict) -> None:
        """Record a delivery. The machine's first delivery is authoritative."""
        ticket_id = receipt['ticket_id']
        existing = self.load_resolution(ticket_id)
        if existing is not None and 'receipt' in existing:
            if existing['receipt']['device_issue_id'] == receipt['device_issue_id']:
                return
            raise Conflict(f'ticket {ticket_id} already has a different delivery')
        self.connection.execute(
            '''INSERT INTO pickup_resolutions
               (ticket_id, shift_id, transfer_id, device_issue_id, receipt)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT (ticket_id) DO UPDATE SET
                 shift_id = excluded.shift_id,
                 transfer_id = excluded.transfer_id,
                 device_issue_id = excluded.device_issue_id,
                 receipt = excluded.receipt''',
            (
                ticket_id, receipt['shift_id'], receipt['transfer_id'],
                receipt['device_issue_id'], json.dumps(receipt),
            ),
        )

    def record_attribution(
        self, ticket_id: int, shift_id: str, transfer_id: int | None
    ) -> None:
        """Record where an undelivered ticket now belongs, never moving backwards."""
        existing = self.load_resolution(ticket_id)
        if existing is not None:
            if 'receipt' in existing:
                return
            previous = existing['transfer_id']
            if previous is not None and (transfer_id is None or transfer_id < previous):
                return
            if previous == transfer_id and existing['shift_id'] == shift_id:
                return
        self.connection.execute(
            '''INSERT INTO pickup_resolutions (ticket_id, shift_id, transfer_id)
               VALUES (?, ?, ?)
               ON CONFLICT (ticket_id) DO UPDATE SET
                 shift_id = excluded.shift_id,
                 transfer_id = excluded.transfer_id''',
            (ticket_id, shift_id, transfer_id),
        )

    def list_shift_deliveries(self, shift_id: str) -> list[dict]:
        rows = self.connection.execute(
            '''SELECT receipt FROM pickup_resolutions
               WHERE receipt IS NOT NULL ORDER BY device_issue_id'''
        ).fetchall()
        deliveries = [json.loads(row[0]) for row in rows]
        return [receipt for receipt in deliveries if receipt['shift_id'] == shift_id]


def _ticket_response(ticket: PickupTicket) -> dict:
    return {
        'ticket_id': ticket['ticket_id'],
        'edition_id': ticket['edition_id'],
        'page': ticket['page'],
        'range': ticket['range'],
        'items': [paper_item(ticket)],
    }


def create_ticket(
    connection: sqlite3.Connection,
    request_id: str,
    shift_id: str,
    edition_id: int,
    entrance: str,
) -> dict:
    repository = PickupDeskRepository(connection)
    previous = repository.load_ticket_by_request(request_id)
    if previous is not None:
        if (previous['shift_id'], previous['edition_id'], previous['entrance']) != (
                shift_id, edition_id, entrance):
            raise Conflict(f'request {request_id} already opened another pickup ticket')
        return _ticket_response(previous)

    shift = get_shift(connection, shift_id)
    if shift_id != 'early':
        raise Conflict('only the early shift opens pickup tickets')
    if shift['closed'] or repository.load_transfer_from(shift_id) is not None:
        raise Conflict(f'shift {shift_id} no longer opens pickup tickets')

    page = resolve_entrance_page(connection, edition_id, entrance)
    ticket: PickupTicket = {
        'ticket_id': repository.next_ticket_id(),
        'shift_id': shift_id,
        'edition_id': edition_id,
        'entrance': entrance,
        'page': page,
        'range': {'first': 1, 'last': len(page['lines'])},
    }
    repository.add_ticket(ticket, request_id)
    return _ticket_response(ticket)


def get_ticket(connection: sqlite3.Connection, ticket_id: int) -> dict:
    repository = PickupDeskRepository(connection)
    ticket = repository.load_ticket(ticket_id)
    if ticket is None:
        raise LookupError(f'unknown pickup ticket {ticket_id}')
    resolution = repository.load_resolution(ticket_id)
    if resolution is None or 'receipt' not in resolution:
        raise Deferred({'ticket_id': ticket_id})
    return {'ticket_id': ticket_id, 'receipt': resolution['receipt']}


def _transfer_missing(connection: sqlite3.Connection, transfer: Transfer) -> list[int]:
    repository = PickupDeskRepository(connection)
    missing: list[int] = []
    for ticket_id in transfer['ticket_ids']:
        resolution = repository.load_resolution(ticket_id)
        if resolution is None:
            missing.append(ticket_id)
        elif 'receipt' not in resolution and resolution['transfer_id'] != transfer['transfer_id']:
            # The machine has not yet moved this ticket to the receiving shift.
            missing.append(ticket_id)
    return missing


def _transfer_response(
    connection: sqlite3.Connection, transfer: Transfer, *, deferred: bool
) -> dict:
    repository = PickupDeskRepository(connection)
    tickets = [repository.load_ticket(ticket_id) for ticket_id in transfer['ticket_ids']]
    body = {
        'transfer_id': transfer['transfer_id'],
        'items': [transfer_item(ticket, transfer) for ticket in tickets if ticket],
    }
    if deferred:
        raise Deferred(body)
    return body


def create_transfer(
    connection: sqlite3.Connection,
    request_id: str,
    from_shift: str,
    to_shift: str,
) -> dict:
    repository = PickupDeskRepository(connection)
    previous = repository.load_transfer_by_request(request_id)
    if previous is not None:
        if (previous['from_shift'], previous['to_shift']) != (from_shift, to_shift):
            raise Conflict(f'request {request_id} already opened another transfer')
        return _transfer_response(
            connection, previous, deferred=bool(_transfer_missing(connection, previous))
        )

    source = get_shift(connection, from_shift)
    target = get_shift(connection, to_shift)
    if from_shift != 'early' or to_shift != 'late' or from_shift == to_shift:
        raise Conflict('a shift change runs from early to late')
    if source['closed'] or target['closed']:
        raise Conflict('a sealed shift cannot take part in a shift change')
    if repository.load_transfer_from(from_shift) is not None:
        raise Conflict(f'shift {from_shift} has already been handed over')

    transfer: Transfer = {
        'transfer_id': repository.next_transfer_id(),
        'request_id': request_id,
        'from_shift': from_shift,
        'to_shift': to_shift,
        'ticket_ids': [ticket['ticket_id']
                       for ticket in repository.list_shift_tickets(from_shift)],
    }
    repository.add_transfer(transfer)
    return _transfer_response(
        connection, transfer, deferred=bool(_transfer_missing(connection, transfer))
    )


def get_transfer(connection: sqlite3.Connection, transfer_id: int) -> dict:
    transfer = PickupDeskRepository(connection).load_transfer(transfer_id)
    if transfer is None:
        raise LookupError(f'unknown pickup transfer {transfer_id}')
    missing = _transfer_missing(connection, transfer)
    body = {'transfer_id': transfer_id, 'missing': missing}
    if missing:
        raise Deferred(body)
    return body


def desk_exchange(connection: sqlite3.Connection, item: object) -> dict:
    if not isinstance(item, dict) or not isinstance(item.get('kind'), str):
        raise ValueError('item must be a JSON object with a kind')
    repository = PickupDeskRepository(connection)
    kind = item['kind']
    if kind == 'pickup-evidence':
        receipt = validate_evidence(item)
        ticket = repository.load_ticket(receipt['ticket_id'])
        if ticket is None:
            raise LookupError(f'unknown pickup ticket {receipt["ticket_id"]}')
        assert_same_ticket(ticket, receipt)
        repository.record_evidence(receipt)
        return {'items': []}
    if kind == 'pickup-transfer-ack':
        ack = validate_ack(item)
        ticket = repository.load_ticket(ack['ticket_id'])
        if ticket is None:
            raise LookupError(f'unknown pickup ticket {ack["ticket_id"]}')
        if ack.get('receipt') is not None:
            assert_same_ticket(ticket, ack['receipt'])
            repository.record_evidence(ack['receipt'])
            return {'items': []}
        if ack['transfer_id'] is not None:
            transfer = repository.load_transfer(ack['transfer_id'])
            if transfer is None:
                raise LookupError(f'unknown pickup transfer {ack["transfer_id"]}')
            if ack['shift_id'] != transfer['to_shift']:
                raise Conflict('attribution does not match its transfer')
        elif ack['shift_id'] != ticket['shift_id']:
            raise Conflict('attribution does not match the ticket shift')
        repository.record_attribution(ack['ticket_id'], ack['shift_id'], ack['transfer_id'])
        return {'items': []}
    raise Conflict(f'the desk cannot accept an item of kind {kind}')


def handover_missing(connection: sqlite3.Connection, shift_id: str) -> list[int]:
    repository = PickupDeskRepository(connection)
    if shift_id == 'early':
        missing: list[int] = []
        for ticket in repository.list_shift_tickets('early'):
            ticket_id = ticket['ticket_id']
            resolution = repository.load_resolution(ticket_id)
            if resolution is None:
                missing.append(ticket_id)
            elif 'receipt' in resolution:
                continue
            elif resolution['transfer_id'] is None:
                # Still counted against this shift and not yet handed over.
                missing.append(ticket_id)
        return missing

    transfer = repository.load_transfer_from_to(shift_id)
    if transfer is None:
        return []
    missing = []
    for ticket_id in transfer['ticket_ids']:
        resolution = repository.load_resolution(ticket_id)
        if resolution is None:
            missing.append(ticket_id)
        elif 'receipt' not in resolution and resolution['transfer_id'] == transfer['transfer_id']:
            # Attributed here but not yet actually delivered.
            missing.append(ticket_id)
    return missing


def shift_deliveries(connection: sqlite3.Connection, shift_id: str) -> list[dict]:
    return PickupDeskRepository(connection).list_shift_deliveries(shift_id)
