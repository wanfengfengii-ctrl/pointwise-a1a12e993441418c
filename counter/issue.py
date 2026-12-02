import sqlite3

from counter.ledger import record_issue
from counter.receipts import IssueReceipt
from release.pages import resolve_entrance_page


def issue_entrance(
    connection: sqlite3.Connection, edition_id: int, entrance: str, shift_id: str
) -> IssueReceipt:
    page = resolve_entrance_page(connection, edition_id, entrance)
    return record_issue(
        connection,
        edition_id=edition_id,
        page=page,
        bounds={'first': 1, 'last': len(page['lines'])},
        shift_id=shift_id,
        source={'kind': 'entrance', 'entrance': entrance},
    )
