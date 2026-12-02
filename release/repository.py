from __future__ import annotations

import json
import sqlite3

from release.edition import Edition, EditionContent


def _edition_from_row(row: tuple | None) -> Edition | None:
    if row is None:
        return None
    edition_id, payload = row
    return {**json.loads(payload), 'edition_id': edition_id}


class EditionRepository:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def initialize(self) -> None:
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS editions (
                edition_id INTEGER PRIMARY KEY,
                book TEXT NOT NULL REFERENCES books(book),
                proof_id INTEGER NOT NULL REFERENCES proofs(proof_id),
                payload TEXT NOT NULL,
                UNIQUE (book, edition_id)
            )
        ''')
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS current_editions (
                book TEXT PRIMARY KEY REFERENCES books(book),
                edition_id INTEGER NOT NULL,
                FOREIGN KEY (book, edition_id) REFERENCES editions(book, edition_id)
            )
        ''')

    def save_edition(self, content: EditionContent) -> Edition:
        cursor = self.connection.execute(
            'INSERT INTO editions (book, proof_id, payload) VALUES (?, ?, ?)',
            (content['book'], content['proof_id'], json.dumps(content)),
        )
        return {**content, 'edition_id': cursor.lastrowid}

    def set_current(self, edition: Edition) -> None:
        self.connection.execute(
            '''INSERT INTO current_editions (book, edition_id) VALUES (?, ?)
               ON CONFLICT (book) DO UPDATE SET edition_id = excluded.edition_id''',
            (edition['book'], edition['edition_id']),
        )

    def load_edition(self, edition_id: int) -> Edition | None:
        row = self.connection.execute(
            'SELECT edition_id, payload FROM editions WHERE edition_id = ?', (edition_id,)
        ).fetchone()
        return _edition_from_row(row)

    def current_edition(self, book: str) -> Edition | None:
        row = self.connection.execute(
            '''SELECT editions.edition_id, editions.payload
               FROM current_editions
               JOIN editions USING (book, edition_id)
               WHERE current_editions.book = ?''',
            (book,),
        ).fetchone()
        return _edition_from_row(row)
