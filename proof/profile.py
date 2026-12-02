from typing import TypedDict


class PageProfile(TypedDict):
    lines_per_page: int


def parse_page_profile(lines_per_page: object) -> PageProfile:
    if type(lines_per_page) is not int or lines_per_page < 1:
        raise ValueError('lines_per_page must be a positive integer')
    return {'lines_per_page': lines_per_page}
