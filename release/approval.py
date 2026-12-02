import sqlite3

from proof.sheets import load_proof
from release.edition import freeze_edition
from release.entrances import validate_entrances
from release.repository import EditionRepository


def approve_edition(
    connection: sqlite3.Connection, proof_id: int, entrances: object
) -> dict:
    proof = load_proof(connection, proof_id)
    approved = validate_entrances(entrances, proof['pages'])
    repository = EditionRepository(connection)
    edition = repository.save_edition(freeze_edition(proof, approved))
    repository.set_current(edition)
    current = repository.current_edition(edition['book'])
    if current is None or current['edition_id'] != edition['edition_id']:
        raise RuntimeError('the edition activation did not update the current pointer')
    return {'edition': edition, 'current_edition_id': current['edition_id']}
