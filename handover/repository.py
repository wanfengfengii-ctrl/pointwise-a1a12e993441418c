from __future__ import annotations

import json
import sqlite3
from typing import TYPE_CHECKING

from handover.report import ReportContent, ShiftReport

if TYPE_CHECKING:
    from handover.shift import Shift


def _read_report(row: tuple | None) -> ShiftReport | None:
    if row is None:
        return None
    identity, shift_id, count, entries = row
    return {
        'handover_id': identity,
        'shift_id': shift_id,
        'count': count,
        'entries': json.loads(entries),
    }


class HandoverRepository:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def initialize(self) -> None:
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS shifts (shift_id TEXT PRIMARY KEY)
        ''')
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS handovers (
                handover_id INTEGER PRIMARY KEY,
                shift_id TEXT NOT NULL UNIQUE REFERENCES shifts(shift_id),
                issue_count INTEGER NOT NULL CHECK (issue_count >= 0),
                entries TEXT NOT NULL
            )
        ''')

    def add_shift_if_absent(self, shift_id: str) -> None:
        self.connection.execute(
            'INSERT INTO shifts (shift_id) VALUES (?) ON CONFLICT (shift_id) DO NOTHING',
            (shift_id,),
        )

    def load_shift(self, shift_id: str) -> Shift | None:
        row = self.connection.execute(
            '''SELECT shifts.shift_id, handovers.handover_id
               FROM shifts LEFT JOIN handovers USING (shift_id)
               WHERE shifts.shift_id = ?''',
            (shift_id,),
        ).fetchone()
        if row is None:
            return None
        return {'shift_id': row[0], 'closed': row[1] is not None}

    def load_report(self, handover_id: int) -> ShiftReport | None:
        row = self.connection.execute(
            '''SELECT handover_id, shift_id, issue_count, entries
               FROM handovers WHERE handover_id = ?''',
            (handover_id,),
        ).fetchone()
        return _read_report(row)

    def load_report_for_shift(self, shift_id: str) -> ShiftReport | None:
        row = self.connection.execute(
            '''SELECT handover_id, shift_id, issue_count, entries
               FROM handovers WHERE shift_id = ?''',
            (shift_id,),
        ).fetchone()
        return _read_report(row)

    def seal_shift(self, report: ReportContent) -> ShiftReport:
        cursor = self.connection.execute(
            'INSERT INTO handovers (shift_id, issue_count, entries) VALUES (?, ?, ?)',
            (report['shift_id'], report['count'], json.dumps(report['entries'])),
        )
        return {**report, 'handover_id': cursor.lastrowid}
