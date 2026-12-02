from typing import TypedDict

from manuscript.paragraphs import ParagraphOccurrence


class ReferenceIntent(TypedDict):
    reference_id: str
    source: str
    first: str
    last: str


def parse_reference_intents(
    raw: object, occurrences: list[ParagraphOccurrence]
) -> list[ReferenceIntent]:
    if not isinstance(raw, list):
        raise ValueError('references must be a list')

    occurrence_ids = {item['occurrence_id'] for item in occurrences}
    fields = {'reference_id', 'source', 'first', 'last'}
    seen: set[str] = set()
    intents: list[ReferenceIntent] = []
    for item in raw:
        if not isinstance(item, dict) or set(item) != fields:
            raise ValueError('a reference needs reference_id, source, first and last')
        if not all(isinstance(value, str) and value.strip() for value in item.values()):
            raise ValueError('reference fields must be nonblank strings')
        identity = item['reference_id']
        if identity in seen:
            raise ValueError(f'duplicate reference {identity}')
        for field in ('source', 'first', 'last'):
            if item[field] not in occurrence_ids:
                raise ValueError(f'reference {identity} has unknown {field} occurrence')
        seen.add(identity)
        intents.append({
            'reference_id': identity,
            'source': item['source'],
            'first': item['first'],
            'last': item['last'],
        })
    return intents
