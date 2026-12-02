from __future__ import annotations

import json
import sqlite3
from typing import TypedDict

from counter.errors import Conflict, Deferred
from counter.exchange import (
    ack_item,
    assert_same_ticket,
    evidence_item,
    validate_ack,
    validate_ticket_item,
    validate_transfer_item,
)


class DeviceTicket(TypedDict):
    ticket_id: int
    shift_id: str
    edition_id: int
    page: dict
    range: dict


class MachineRepository:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def initialize(self) -> None:
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS machine_tickets (
                ticket_id INTEGER PRIMARY KEY,
                payload TEXT NOT NULL
            )
        ''')
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS machine_deliveries (
                ticket_id INTEGER PRIMARY KEY,
                device_issue_id INTEGER NOT NULL UNIQUE,
                payload TEXT NOT NULL
            )
        ''')
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS machine_assignments (
                ticket_id INTEGER PRIMARY KEY,
                shift_id TEXT NOT NULL,
                transfer_id INTEGER NOT NULL
            )
        ''')

    # -- tickets ---------------------------------------------------------

    def save_ticket(self, ticket: DeviceTicket) -> None:
        self.connection.execute(
            '''INSERT INTO machine_tickets (ticket_id, payload) VALUES (?, ?)
               ON CONFLICT (ticket_id) DO UPDATE SET payload = excluded.payload''',
            (ticket['ticket_id'], json.dumps(ticket)),
        )

    def load_ticket(self, ticket_id: int) -> DeviceTicket | None:
        row = self.connection.execute(
            'SELECT payload FROM machine_tickets WHERE ticket_id = ?', (ticket_id,)
        ).fetchone()
        return None if row is None else json.loads(row[0])

    # -- pending attribution --------------------------------------------

    def save_assignment(self, ticket_id: int, shift_id: str, transfer_id: int) -> None:
        self.connection.execute(
            '''INSERT INTO machine_assignments (ticket_id, shift_id, transfer_id)
               VALUES (?, ?, ?)
               ON CONFLICT (ticket_id) DO UPDATE SET
                 shift_id = excluded.shift_id,
                 transfer_id = excluded.transfer_id''',
            (ticket_id, shift_id, transfer_id),
        )

    def pop_assignment(self, ticket_id: int) -> tuple[str, int] | None:
        row = self.connection.execute(
            'SELECT shift_id, transfer_id FROM machine_assignments WHERE ticket_id = ?',
            (ticket_id,),
        ).fetchone()
        if row is None:
            return None
        self.connection.execute(
            'DELETE FROM machine_assignments WHERE ticket_id = ?', (ticket_id,)
        )
        return row[0], row[1]

    def load_assignment(self, ticket_id: int) -> tuple[str, int] | None:
        row = self.connection.execute(
            'SELECT shift_id, transfer_id FROM machine_assignments WHERE ticket_id = ?',
            (ticket_id,),
        ).fetchone()
        return None if row is None else (row[0], row[1])

    # -- deliveries ------------------------------------------------------

    def next_issue_id(self) -> int:
        return self.connection.execute(
            'SELECT COALESCE(MAX(device_issue_id), 0) + 1 FROM machine_deliveries'
        ).fetchone()[0]

    def load_delivery(self, ticket_id: int) -> dict | None:
        row = self.connection.execute(
            'SELECT payload FROM machine_deliveries WHERE ticket_id = ?', (ticket_id,)
        ).fetchone()
        return None if row is None else json.loads(row[0])

    def save_delivery(self, receipt: dict) -> None:
        self.connection.execute(
            'INSERT INTO machine_deliveries (ticket_id, device_issue_id, payload) VALUES (?, ?, ?)',
            (receipt['ticket_id'], receipt['device_issue_id'], json.dumps(receipt)),
        )


def _delivery_response(receipt: dict) -> dict:
    return {'receipt': receipt, 'items': [evidence_item(receipt)]}


def deliver(connection: sqlite3.Connection, ticket_id: int) -> dict:
    repository = MachineRepository(connection)
    ticket = repository.load_ticket(ticket_id)
    if ticket is None:
        raise LookupError(f'unknown pickup ticket {ticket_id}')
    existing = repository.load_delivery(ticket_id)
    if existing is not None:
        return _delivery_response(existing)
    receipt = {
        'ticket_id': ticket_id,
        'edition_id': ticket['edition_id'],
        'page': ticket['page'],
        'range': ticket['range'],
        'shift_id': ticket['shift_id'],
        'device_issue_id': repository.next_issue_id(),
        'transfer_id': ticket.get('transfer_id'),
    }
    repository.save_delivery(receipt)
    return _delivery_response(receipt)


def get_pickup(connection: sqlite3.Connection, ticket_id: int) -> dict:
    repository = MachineRepository(connection)
    existing = repository.load_delivery(ticket_id)
    if existing is not None:
        return {'receipt': existing}
    if repository.load_ticket(ticket_id) is not None \
            or repository.load_assignment(ticket_id) is not None:
        raise Deferred({'ticket_id': ticket_id})
    raise LookupError(f'unknown pickup ticket {ticket_id}')


def _acknowledge(repository: MachineRepository, ticket_id: int) -> list[dict]:
    ticket = repository.load_ticket(ticket_id)
    if ticket is None:
        assignment = repository.load_assignment(ticket_id)
        if assignment is None:
            return []
        shift_id, transfer_id = assignment
        return [ack_item(ticket_id, shift_id, transfer_id, None)]
    return [ack_item(ticket_id, ticket['shift_id'], ticket.get('transfer_id'),
                     repository.load_delivery(ticket_id))]


def _accept_ticket(repository: MachineRepository, item: dict) -> dict:
    ticket_item = validate_ticket_item(item)
    ticket_id = ticket_item['ticket_id']
    existing = repository.load_ticket(ticket_id)
    if existing is not None:
        if (existing['edition_id'], existing['page']['page_id'], existing['range']) != (
                ticket_item['edition_id'], ticket_item['page']['page_id'],
                ticket_item['range']):
            raise Conflict('a known pickup ticket cannot change edition, page or range')
        return {'items': _acknowledge(repository, ticket_id)}
    ticket: DeviceTicket = {
        'ticket_id': ticket_id,
        'shift_id': ticket_item['shift_id'],
        'edition_id': ticket_item['edition_id'],
        'page': ticket_item['page'],
        'range': ticket_item['range'],
    }
    assignment = repository.pop_assignment(ticket_id)
    if assignment is not None:
        ticket['shift_id'], ticket['transfer_id'] = assignment
    repository.save_ticket(ticket)
    return {'items': _acknowledge(repository, ticket_id)}


def _accept_transfer(repository: MachineRepository, item: dict) -> dict:
    transfer = validate_transfer_item(item)
    ticket_id = transfer['ticket_id']
    delivery = repository.load_delivery(ticket_id)
    if delivery is not None:
        # The first delivery already fixed this ticket to its original shift.
        return {'items': [evidence_item(delivery)]}
    ticket = repository.load_ticket(ticket_id)
    if ticket is None:
        repository.save_assignment(ticket_id, transfer['to_shift'], transfer['transfer_id'])
    else:
        ticket['shift_id'] = transfer['to_shift']
        ticket['transfer_id'] = transfer['transfer_id']
        repository.save_ticket(ticket)
    # The machine owns the effective shift even before the paper arrives.
    return {'items': [ack_item(ticket_id, transfer['to_shift'], transfer['transfer_id'], None)]}


def _accept_ack(repository: MachineRepository, item: dict) -> dict:
    ack = validate_ack(item)
    if ack.get('receipt') is not None:
        ticket = repository.load_ticket(ack['ticket_id'])
        if ticket is None:
            raise LookupError(f'unknown pickup ticket {ack["ticket_id"]}')
        assert_same_ticket(ticket, ack['receipt'])
    return {'items': []}

def machine_exchange(connection: sqlite3.Connection, item: object) -> dict:
    if not isinstance(item, dict) or not isinstance(item.get('kind'), str):
        raise ValueError('item must be a JSON object with a kind')
    repository = MachineRepository(connection)
    kind = item['kind']
    if kind == 'pickup-ticket':
        return _accept_ticket(repository, item)
    if kind == 'pickup-transfer':
        return _accept_transfer(repository, item)
    if kind == 'pickup-transfer-ack':
        return _accept_ack(repository, item)
    raise Conflict(f'the pickup machine cannot accept an item of kind {kind}')
