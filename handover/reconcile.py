import sqlite3

from counter.pickup import shift_deliveries
from counter.repository import IssueRepository
from handover.report import ReportEntry


def _ordinary_entries(connection: sqlite3.Connection, shift_id: str) -> list[ReportEntry]:
    receipts = IssueRepository(connection).list_shift_issues(shift_id)
    entries: list[ReportEntry] = []
    for receipt in receipts:
        entries.append({
            'issue_id': receipt['issue_id'],
            'sequence': receipt['sequence'],
            'edition_id': receipt['edition_id'],
            'page_id': receipt['page']['page_id'],
            'range': dict(receipt['range']),
            'source': dict(receipt['source']),
        })
    return entries


def _pickup_entries(connection: sqlite3.Connection, shift_id: str) -> list[ReportEntry]:
    entries: list[ReportEntry] = []
    for receipt in shift_deliveries(connection, shift_id):
        entries.append({
            'edition_id': receipt['edition_id'],
            'page_id': receipt['page']['page_id'],
            'range': dict(receipt['range']),
            'source': {
                'kind': 'pickup',
                'ticket_id': receipt['ticket_id'],
                'device_issue_id': receipt['device_issue_id'],
                'transfer_id': receipt['transfer_id'],
            },
        })
    return entries


def reconcile_shift(connection: sqlite3.Connection, shift_id: str) -> list[ReportEntry]:
    return _ordinary_entries(connection, shift_id) + _pickup_entries(connection, shift_id)
