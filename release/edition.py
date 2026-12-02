from collections import defaultdict
from typing import TypedDict

from proof.pagination import ProofPage
from proof.profile import PageProfile
from proof.sheets import ProofSheet
from proof.targets import ProofReference
from release.entrances import EditionEntrance


class EditionPage(ProofPage):
    references: list[ProofReference]


class EditionContent(TypedDict):
    book: str
    draft_id: int
    proof_id: int
    revision: int
    profile: PageProfile
    pages: list[EditionPage]
    entrances: list[EditionEntrance]


class Edition(EditionContent):
    edition_id: int


def freeze_edition(proof: ProofSheet, entrances: list[EditionEntrance]) -> EditionContent:
    by_source: dict[str, list[ProofReference]] = defaultdict(list)
    for reference in proof['references']:
        by_source[reference['source_page_id']].append(reference)
    pages: list[EditionPage] = [
        {**page, 'references': by_source[page['page_id']]}
        for page in proof['pages']
    ]
    return {
        'book': proof['book'],
        'draft_id': proof['draft_id'],
        'proof_id': proof['proof_id'],
        'revision': proof['revision'],
        'profile': proof['profile'],
        'pages': pages,
        'entrances': entrances,
    }
