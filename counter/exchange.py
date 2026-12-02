from __future__ import annotations

from counter.errors import Conflict

_RECEIPT_FIELDS = {
    'ticket_id': int,
    'edition_id': int,
    'page': dict,
    'range': dict,
    'shift_id': str,
    'device_issue_id': int,
    'transfer_id': (int, type(None)),
}


def _positive_int(value: object, name: str) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError(f'{name} must be a positive record id')
    return value


def _nonblank(value: object, name: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(f'{name} must be nonblank')
    return value


def _line_range(value: object) -> dict:
    if not isinstance(value, dict) or set(value) != {'first', 'last'}:
        raise ValueError('range must carry first and last')
    first = _positive_int(value['first'], 'range.first')
    last = _positive_int(value['last'], 'range.last')
    if last < first:
        raise ValueError('range.last must not precede range.first')
    return {'first': first, 'last': last}


def validate_page(value: object) -> dict:
    if not isinstance(value, dict):
        raise ValueError('page must be an object')
    _nonblank(value.get('page_id'), 'page.page_id')
    lines = value.get('lines')
    if not isinstance(lines, list) or any(type(line) is not str for line in lines):
        raise ValueError('page.lines must be a list of strings')
    return value


def validate_evidence(item: object) -> dict:
    if not isinstance(item, dict) or set(item) != {'kind', 'receipt'}:
        raise ValueError('a pickup evidence item carries only kind and receipt')
    receipt = item['receipt']
    if not isinstance(receipt, dict) or set(receipt) != set(_RECEIPT_FIELDS):
        raise ValueError('a receipt carries exactly the agreed fields')
    for name, kind in _RECEIPT_FIELDS.items():
        value = receipt[name]
        if kind is int:
            _positive_int(value, name)
        elif kind is str:
            _nonblank(value, name)
        elif kind is dict:
            if name == 'page':
                validate_page(value)
            else:
                receipt[name] = _line_range(value)
        elif value is not None:
            _positive_int(value, name)
    return receipt


def validate_ack(item: object) -> dict:
    fields = {'kind', 'ticket_id', 'shift_id', 'transfer_id', 'receipt'}
    if not isinstance(item, dict) or set(item) != fields:
        raise ValueError('a transfer acknowledgement carries the agreed fields')
    _positive_int(item['ticket_id'], 'ticket_id')
    _nonblank(item['shift_id'], 'shift_id')
    if item['transfer_id'] is not None:
        _positive_int(item['transfer_id'], 'transfer_id')
    if item['receipt'] is not None:
        validate_evidence({'kind': 'pickup-evidence', 'receipt': item['receipt']})
    return item


def validate_ticket_item(item: object) -> dict:
    fields = {'kind', 'ticket_id', 'shift_id', 'edition_id', 'page', 'range'}
    if not isinstance(item, dict) or set(item) != fields:
        raise ValueError('a pickup ticket item carries the agreed fields')
    _positive_int(item['ticket_id'], 'ticket_id')
    _nonblank(item['shift_id'], 'shift_id')
    _positive_int(item['edition_id'], 'edition_id')
    validate_page(item['page'])
    _line_range(item['range'])
    return item


def validate_transfer_item(item: object) -> dict:
    fields = {'kind', 'ticket_id', 'from_shift', 'to_shift', 'transfer_id'}
    if not isinstance(item, dict) or set(item) != fields:
        raise ValueError('a pickup transfer item carries the agreed fields')
    _positive_int(item['ticket_id'], 'ticket_id')
    _nonblank(item['from_shift'], 'from_shift')
    _nonblank(item['to_shift'], 'to_shift')
    _positive_int(item['transfer_id'], 'transfer_id')
    return item


def paper_item(ticket: dict) -> dict:
    return {
        'kind': 'pickup-ticket',
        'ticket_id': ticket['ticket_id'],
        'shift_id': ticket['shift_id'],
        'edition_id': ticket['edition_id'],
        'page': ticket['page'],
        'range': ticket['range'],
    }


def transfer_item(ticket: dict, transfer: dict) -> dict:
    return {
        'kind': 'pickup-transfer',
        'ticket_id': ticket['ticket_id'],
        'from_shift': transfer['from_shift'],
        'to_shift': transfer['to_shift'],
        'transfer_id': transfer['transfer_id'],
    }


def evidence_item(receipt: dict) -> dict:
    return {'kind': 'pickup-evidence', 'receipt': receipt}


def ack_item(ticket_id: int, shift_id: str, transfer_id: int | None, receipt: dict | None) -> dict:
    return {
        'kind': 'pickup-transfer-ack',
        'ticket_id': ticket_id,
        'shift_id': shift_id,
        'transfer_id': transfer_id,
        'receipt': receipt,
    }


def assert_same_ticket(ticket: dict, receipt: dict) -> None:
    if (receipt['ticket_id'] != ticket['ticket_id']
            or receipt['edition_id'] != ticket['edition_id']
            or receipt['page']['page_id'] != ticket['page']['page_id']
            or receipt['range'] != ticket['range']):
        raise Conflict(f'item belongs to a different pickup ticket')
