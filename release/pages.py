import sqlite3

from proof.targets import ProofReference
from release.edition import Edition, EditionPage
from release.repository import EditionRepository


def _load_edition(connection: sqlite3.Connection, edition_id: int) -> Edition:
    edition = EditionRepository(connection).load_edition(edition_id)
    if edition is None:
        raise LookupError(f'unknown edition {edition_id}')
    return edition


def _page_in(edition: Edition, page_id: str) -> EditionPage:
    for page in edition['pages']:
        if page['page_id'] == page_id:
            return page
    raise LookupError(f'unknown page {page_id} in edition {edition["edition_id"]}')


def load_edition_page(
    connection: sqlite3.Connection, edition_id: int, page_id: str
) -> EditionPage:
    return _page_in(_load_edition(connection, edition_id), page_id)


def resolve_entrance_page(
    connection: sqlite3.Connection, edition_id: int, entrance: str
) -> EditionPage:
    edition = _load_edition(connection, edition_id)
    for named in edition['entrances']:
        if named['name'] == entrance:
            return _page_in(edition, named['page_id'])
    raise LookupError(f'unknown entrance {entrance} in edition {edition_id}')


def find_page_reference(page: EditionPage, reference_id: str) -> ProofReference:
    for reference in page['references']:
        if reference['reference_id'] == reference_id:
            return reference
    raise ValueError(f'reference {reference_id} is absent from source page {page["page_id"]}')
