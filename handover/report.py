from typing import TypedDict


class ReportEntry(TypedDict):
    issue_id: int
    sequence: int
    edition_id: int
    page_id: str
    range: dict[str, int]
    source: dict


class ReportContent(TypedDict):
    shift_id: str
    count: int
    entries: list[ReportEntry]


class ShiftReport(ReportContent):
    handover_id: int


def make_report(shift_id: str, entries: list[ReportEntry]) -> ReportContent:
    return {'shift_id': shift_id, 'count': len(entries), 'entries': entries}
