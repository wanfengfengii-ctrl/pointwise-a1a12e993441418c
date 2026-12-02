from __future__ import annotations

import json
import sqlite3
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from proof.sheets import ProofContent, ProofSheet


class ProofRepository:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def initialize(self) -> None:
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS proofs (
                proof_id INTEGER PRIMARY KEY,
                draft_id INTEGER NOT NULL REFERENCES drafts(draft_id),
                payload TEXT NOT NULL
            )
        ''')

    def add_sheet(self, content: ProofContent) -> ProofSheet:
        cursor = self.connection.execute(
            'INSERT INTO proofs (draft_id, payload) VALUES (?, ?)',
            (content['draft_id'], json.dumps(content)),
        )
        return {**content, 'proof_id': cursor.lastrowid}

    def get_sheet(self, proof_id: int) -> ProofSheet | None:
        row = self.connection.execute(
            'SELECT payload FROM proofs WHERE proof_id = ?', (proof_id,)
        ).fetchone()
        if row is None:
            return None
        return {**json.loads(row[0]), 'proof_id': proof_id}
