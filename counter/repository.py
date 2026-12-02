from __future__ import annotations

import json
import sqlite3
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from counter.receipts import IssueReceipt


class IssueRepository:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def initialize(self) -> None:
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS issues (
                issue_id INTEGER PRIMARY KEY,
                shift_id TEXT NOT NULL REFERENCES shifts(shift_id),
                edition_id INTEGER NOT NULL REFERENCES editions(edition_id),
                payload TEXT NOT NULL
            )
        ''')
        self.connection.execute('''
            CREATE INDEX IF NOT EXISTS issues_by_shift ON issues (shift_id, issue_id)
        ''')

    def next_sequence(self) -> int:
        return self.connection.execute(
            'SELECT COALESCE(MAX(issue_id), 0) + 1 FROM issues'
        ).fetchone()[0]

    def append_receipt(self, receipt: IssueReceipt) -> None:
        self.connection.execute(
            'INSERT INTO issues (issue_id, shift_id, edition_id, payload) VALUES (?, ?, ?, ?)',
            (receipt['issue_id'], receipt['shift_id'], receipt['edition_id'], json.dumps(receipt)),
        )

    def load_receipt(self, issue_id: int) -> IssueReceipt | None:
        row = self.connection.execute(
            'SELECT payload FROM issues WHERE issue_id = ?', (issue_id,)
        ).fetchone()
        return None if row is None else json.loads(row[0])

    def list_shift_issues(self, shift_id: str) -> list[IssueReceipt]:
        rows = self.connection.execute(
            'SELECT payload FROM issues WHERE shift_id = ? ORDER BY issue_id', (shift_id,)
        )
        return [json.loads(row[0]) for row in rows]
