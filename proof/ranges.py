from typing import TypedDict


class LineRange(TypedDict):
    first: int
    last: int


class PlacedOccurrence(TypedDict):
    occurrence_id: str
    range: LineRange


def span_for_page(placements: list[tuple[str, PlacedOccurrence]]) -> LineRange:
    if not placements:
        raise ValueError('reference target cannot be empty')
    page_id, first_placement = placements[0]
    first = first_placement['range']['first']
    last = first - 1
    for placed_page, placement in placements:
        bounds = placement['range']
        if placed_page != page_id or bounds['first'] != last + 1:
            raise ValueError('reference target must be continuous on one page')
        last = bounds['last']
    return {'first': first, 'last': last}
