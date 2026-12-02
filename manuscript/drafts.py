import sqlite3
from typing import TypedDict

from manuscript.paragraphs import ParagraphOccurrence, parse_occurrences
from manuscript.references import ReferenceIntent, parse_reference_intents
from manuscript.repository import DraftRepository


class DraftRevision(TypedDict):
    draft_id: int
    book: str
    revision: int
    paragraphs: list[ParagraphOccurrence]
    references: list[ReferenceIntent]


def save_draft(
    connection: sqlite3.Connection, book: str, paragraphs: object, references: object
) -> DraftRevision:
    if not isinstance(book, str) or not book.strip():
        raise ValueError('book must be nonblank')
    occurrences = parse_occurrences(paragraphs)
    intents = parse_reference_intents(references, occurrences)
    return DraftRepository(connection).append_revision(book, occurrences, intents)


def load_draft(connection: sqlite3.Connection, draft_id: int) -> DraftRevision:
    draft = DraftRepository(connection).get_revision(draft_id)
    if draft is None:
        raise LookupError(f'unknown draft {draft_id}')
    return draft
