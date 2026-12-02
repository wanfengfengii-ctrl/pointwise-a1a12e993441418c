from typing import TypedDict

from manuscript.references import ReferenceIntent
from proof.pagination import ProofPage
from proof.ranges import LineRange, span_for_page


class ProofReference(TypedDict):
    reference_id: str
    source_occurrence_id: str
    source_page_id: str
    target_page_id: str
    target_occurrence_ids: list[str]
    target_range: LineRange


def resolve_references(
    intents: list[ReferenceIntent], pages: list[ProofPage]
) -> list[ProofReference]:
    placed = [
        (page['page_id'], occurrence)
        for page in pages
        for occurrence in page['occurrences']
    ]
    indices = {item['occurrence_id']: idx for idx, (_, item) in enumerate(placed)}
    resolved: list[ProofReference] = []
    for intent in intents:
        first = indices[intent['first']]
        last = indices[intent['last']]
        identity = intent['reference_id']
        if first > last:
            raise ValueError(f'reference {identity} has reversed target endpoints')
        target = placed[first:last + 1]
        target_range = span_for_page(target)
        resolved.append({
            'reference_id': identity,
            'source_occurrence_id': intent['source'],
            'source_page_id': placed[indices[intent['source']]][0],
            'target_page_id': target[0][0],
            'target_occurrence_ids': [item['occurrence_id'] for _, item in target],
            'target_range': target_range,
        })
    return resolved
