import sqlite3

from counter.receipts import IssueReceipt, IssueSource
from counter.repository import IssueRepository
from handover.shift import require_open_shift
from proof.ranges import LineRange
from release.edition import EditionPage


def record_issue(
    connection: sqlite3.Connection,
    *,
    edition_id: int,
    page: EditionPage,
    bounds: LineRange,
    shift_id: str,
    source: IssueSource,
) -> IssueReceipt:
    require_open_shift(connection, shift_id)
    repository = IssueRepository(connection)
    sequence = repository.next_sequence()
    receipt: IssueReceipt = {
        'issue_id': sequence,
        'sequence': sequence,
        'edition_id': edition_id,
        'page': page,
        'range': bounds,
        'shift_id': shift_id,
        'source': source,
    }
    repository.append_receipt(receipt)
    return receipt
