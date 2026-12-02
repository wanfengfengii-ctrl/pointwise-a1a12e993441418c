from typing import TypedDict

from manuscript.paragraphs import ParagraphOccurrence
from proof.profile import PageProfile
from proof.ranges import PlacedOccurrence


class ProofPage(TypedDict):
    page_id: str
    lines: list[str]
    occurrences: list[PlacedOccurrence]


def _page_label(number: int) -> str:
    letters: list[str] = []
    while number:
        number, offset = divmod(number - 1, 26)
        letters.append(chr(ord('A') + offset))
    return ''.join(reversed(letters))


def paginate(
    occurrences: list[ParagraphOccurrence], profile: PageProfile
) -> list[ProofPage]:
    if not occurrences:
        raise ValueError('a proof needs at least one paragraph')
    capacity = profile['lines_per_page']
    pages: list[ProofPage] = []
    for item in occurrences:
        lines = item['lines']
        identity = item['occurrence_id']
        if len(lines) > capacity:
            raise ValueError(f'occurrence {identity} exceeds page capacity')
        if not pages or len(pages[-1]['lines']) + len(lines) > capacity:
            pages.append({
                'page_id': _page_label(len(pages) + 1),
                'lines': [],
                'occurrences': [],
            })
        page = pages[-1]
        first = len(page['lines']) + 1
        page['lines'].extend(lines)
        page['occurrences'].append({
            'occurrence_id': identity,
            'range': {'first': first, 'last': len(page['lines'])},
        })
    return pages
