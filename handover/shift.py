import sqlite3
from collections.abc import Iterable
from typing import TypedDict

from handover.repository import HandoverRepository


class Shift(TypedDict):
    shift_id: str
    closed: bool


def register_shifts(connection: sqlite3.Connection, shift_ids: Iterable[str]) -> None:
    repository = HandoverRepository(connection)
    for shift_id in shift_ids:
        if not isinstance(shift_id, str) or not shift_id.strip():
            raise ValueError('configured shift ids must be nonblank strings')
        repository.add_shift_if_absent(shift_id)


def get_shift(connection: sqlite3.Connection, shift_id: str) -> Shift:
    shift = HandoverRepository(connection).load_shift(shift_id)
    if shift is None:
        raise LookupError(f'unknown shift {shift_id}')
    return shift


def require_open_shift(connection: sqlite3.Connection, shift_id: str) -> Shift:
    shift = get_shift(connection, shift_id)
    if shift['closed']:
        raise ValueError(f'shift {shift_id} has a sealed handover')
    return shift
