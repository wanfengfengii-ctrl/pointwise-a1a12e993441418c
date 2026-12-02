from typing import TypedDict


class ParagraphOccurrence(TypedDict):
    occurrence_id: str
    lines: list[str]


def parse_occurrences(raw: object) -> list[ParagraphOccurrence]:
    if not isinstance(raw, list) or not raw:
        raise ValueError('paragraphs must be a nonempty list')

    occurrences: list[ParagraphOccurrence] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict) or set(item) != {'occurrence_id', 'lines'}:
            raise ValueError('a paragraph needs occurrence_id and lines')
        identity = item['occurrence_id']
        if not isinstance(identity, str) or not identity.strip():
            raise ValueError('occurrence_id must be nonblank')
        if identity in seen:
            raise ValueError(f'duplicate occurrence {identity}')
        lines = item['lines']
        if not isinstance(lines, list) or not all(
            isinstance(line, str) and '\n' not in line and '\r' not in line
            for line in lines
        ):
            raise ValueError(f'occurrence {identity} requires explicit text lines')
        if not any(line.strip() for line in lines):
            raise ValueError(f'occurrence {identity} is blank')
        seen.add(identity)
        occurrences.append({'occurrence_id': identity, 'lines': list(lines)})
    return occurrences
