import sqlite3
from typing import TypedDict

from manuscript.drafts import load_draft
from proof.pagination import ProofPage, paginate
from proof.profile import PageProfile, parse_page_profile
from proof.repository import ProofRepository
from proof.targets import ProofReference, resolve_references


class ProofContent(TypedDict):
    draft_id: int
    book: str
    revision: int
    profile: PageProfile
    pages: list[ProofPage]
    references: list[ProofReference]


class ProofSheet(ProofContent):
    proof_id: int


def create_proof(
    connection: sqlite3.Connection, draft_id: int, lines_per_page: object
) -> ProofSheet:
    profile = parse_page_profile(lines_per_page)
    draft = load_draft(connection, draft_id)
    pages = paginate(draft['paragraphs'], profile)
    references = resolve_references(draft['references'], pages)
    content: ProofContent = {
        'draft_id': draft_id,
        'book': draft['book'],
        'revision': draft['revision'],
        'profile': profile,
        'pages': pages,
        'references': references,
    }
    return ProofRepository(connection).add_sheet(content)


def load_proof(connection: sqlite3.Connection, proof_id: int) -> ProofSheet:
    proof = ProofRepository(connection).get_sheet(proof_id)
    if proof is None:
        raise LookupError(f'unknown proof {proof_id}')
    return proof
