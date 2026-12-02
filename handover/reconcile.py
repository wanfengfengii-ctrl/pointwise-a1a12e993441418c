import sqlite3

from counter.repository import IssueRepository
from handover.report import ReportEntry


def reconcile_shift(connection: sqlite3.Connection, shift_id: str) -> list[ReportEntry]:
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
