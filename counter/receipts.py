import sqlite3
from typing import TypedDict

from counter.repository import IssueRepository
from proof.ranges import LineRange
from release.edition import EditionPage


class _SourceKind(TypedDict):
    kind: str


class IssueSource(_SourceKind, total=False):
    entrance: str
    source_issue_id: int
    reference_id: str


class IssueReceipt(TypedDict):
    issue_id: int
    sequence: int
    edition_id: int
    page: EditionPage
    range: LineRange
    shift_id: str
    source: IssueSource


def get_receipt(connection: sqlite3.Connection, issue_id: int) -> IssueReceipt:
    receipt = IssueRepository(connection).load_receipt(issue_id)
    if receipt is None:
        raise LookupError(f'unknown issued page {issue_id}')
    return receipt
