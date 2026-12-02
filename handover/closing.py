import sqlite3

from counter.pickup import handover_missing
from handover.reconcile import reconcile_shift
from handover.report import ShiftReport, make_report
from handover.repository import HandoverRepository
from handover.shift import get_shift


def close_shift(connection: sqlite3.Connection, shift_id: str) -> ShiftReport:
    get_shift(connection, shift_id)
    repository = HandoverRepository(connection)
    previous = repository.load_report_for_shift(shift_id)
    if previous is not None:
        return previous
    missing = handover_missing(connection, shift_id)
    if missing:
        from counter.errors import Deferred
        raise Deferred({'shift_id': shift_id, 'missing': missing})
    entries = reconcile_shift(connection, shift_id)
    return repository.seal_shift(make_report(shift_id, entries))


def get_report(connection: sqlite3.Connection, handover_id: int) -> ShiftReport:
    report = HandoverRepository(connection).load_report(handover_id)
    if report is None:
        raise LookupError(f'unknown handover {handover_id}')
    return report
