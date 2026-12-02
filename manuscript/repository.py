from __future__ import annotations

import json
import sqlite3
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from manuscript.drafts import DraftRevision
    from manuscript.paragraphs import ParagraphOccurrence
    from manuscript.references import ReferenceIntent


class DraftRepository:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def initialize(self) -> None:
        self.connection.execute('CREATE TABLE IF NOT EXISTS books (book TEXT PRIMARY KEY)')
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS drafts (
                draft_id INTEGER PRIMARY KEY,
                book TEXT NOT NULL REFERENCES books(book),
                revision INTEGER NOT NULL,
                paragraphs TEXT NOT NULL,
                references_json TEXT NOT NULL,
                UNIQUE (book, revision)
            )
        ''')

    def append_revision(
        self, book: str, paragraphs: list[ParagraphOccurrence], references: list[ReferenceIntent]
    ) -> DraftRevision:
        self.connection.execute(
            'INSERT INTO books (book) VALUES (?) ON CONFLICT (book) DO NOTHING', (book,)
        )
        revision = self.connection.execute(
            'SELECT COALESCE(MAX(revision), 0) + 1 FROM drafts WHERE book = ?', (book,)
        ).fetchone()[0]
        cursor = self.connection.execute(
            '''INSERT INTO drafts (book, revision, paragraphs, references_json)
               VALUES (?, ?, ?, ?)''',
            (book, revision, json.dumps(paragraphs), json.dumps(references)),
        )
        return {
            'draft_id': cursor.lastrowid,
            'book': book,
            'revision': revision,
            'paragraphs': paragraphs,
            'references': references,
        }

    def get_revision(self, draft_id: int) -> DraftRevision | None:
        row = self.connection.execute(
            'SELECT book, revision, paragraphs, references_json FROM drafts WHERE draft_id = ?',
            (draft_id,),
        ).fetchone()
        if row is None:
            return None
        book, revision, paragraphs, references = row
        return {
            'draft_id': draft_id,
            'book': book,
            'revision': revision,
            'paragraphs': json.loads(paragraphs),
            'references': json.loads(references),
        }
