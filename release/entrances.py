from typing import TypedDict

from proof.pagination import ProofPage


class EditionEntrance(TypedDict):
    name: str
    page_id: str


def validate_entrances(raw: object, pages: list[ProofPage]) -> list[EditionEntrance]:
    if not isinstance(raw, list) or not raw:
        raise ValueError('entrances must be a nonempty list')
    printable = {page['page_id'] for page in pages if page['lines']}
    seen: set[str] = set()
    entrances: list[EditionEntrance] = []
    for item in raw:
        if not isinstance(item, dict) or set(item) != {'name', 'page_id'}:
            raise ValueError('an entrance needs name and page_id')
        name = item['name']
        page_id = item['page_id']
        if not isinstance(name, str) or not name.strip() or name in seen:
            raise ValueError('entrance names must be nonblank and unique')
        if not isinstance(page_id, str) or page_id not in printable:
            raise ValueError(f'entrance {name} does not point to a printable proof page')
        seen.add(name)
        entrances.append({'name': name, 'page_id': page_id})
    return entrances
