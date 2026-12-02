import sqlite3

from counter.ledger import record_issue
from counter.receipts import IssueReceipt, get_receipt
from release.pages import find_page_reference, load_edition_page


def follow_reference(
    connection: sqlite3.Connection, source_issue_id: int, reference_id: str, shift_id: str
) -> IssueReceipt:
    original = get_receipt(connection, source_issue_id)
    reference = find_page_reference(original['page'], reference_id)
    edition_id = original['edition_id']
    target = load_edition_page(connection, edition_id, reference['target_page_id'])
    return record_issue(
        connection,
        edition_id=edition_id,
        page=target,
        bounds=reference['target_range'],
        shift_id=shift_id,
        source={
            'kind': 'reference',
            'source_issue_id': source_issue_id,
            'reference_id': reference_id,
        },
    )
