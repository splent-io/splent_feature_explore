"""What /api/v1/search takes, checked before anything is asked of the index
(DC-3).

uvlhub read every parameter as it came: a size of a million went to
Elasticsearch, a date it could not read narrowed nothing, and a number
of features written "x" was dropped without a word. Here each parameter
has a type and its limits, and a request that breaks one is answered
with a 400 that names it, as JSON:

    {"error": "invalid_request", "message": "...",
     "fields": {"size": "Must be a whole number from 1 to 50."}}

A parameter left empty is a parameter not sent, as the explore page sends
its untouched filters. One this schema does not know is ignored, so a
client written for a later release still gets an answer.

| Parameter | Type |
|---|---|
| ``q`` | Words, at most 200 characters |
| ``page``, ``size`` | Whole numbers: the page from 1, the size from 1 to 50 |
| ``sorting`` | An order explore or a feature registered (facets.py) |
| ``type`` | ``dataset`` or ``hubfile`` |
| ``publication_type`` | One of dataset's publication types |
| ``tags`` | Up to 10 tags, comma separated, each up to 50 characters |
| ``date_from``, ``date_to`` | ISO dates, YYYY-MM-DD, the first not after the second |
| ``year`` | A year |
| ``only_with_authors`` | ``true`` or ``false`` |
| ``<facet>_min``, ``<facet>_max`` | Whole numbers from 0, for a registered facet |
| ``search_after`` | The ``next`` of the page before, instead of ``page`` |

The search never goes further than MAX_WINDOW results by pages: past that
a client follows ``next``, which costs the index the same on every page.
"""

from __future__ import annotations

import base64
import binascii
import json
from dataclasses import dataclass, field
from datetime import date

from splent_io.splent_feature_dataset.models import PublicationType
from splent_io.splent_feature_explore import facets

MAX_QUERY = 200
MAX_SIZE = 50
DEFAULT_SIZE = 10
MAX_TAGS = 10
MAX_TAG = 50
# Elasticsearch's index.max_result_window, the furthest from + size reach.
MAX_WINDOW = 10_000
TYPES = ("dataset", "hubfile")
TRUE = ("true", "1", "yes", "on")
FALSE = ("false", "0", "no", "off")


class InvalidSearch(ValueError):
    """A request that breaks the schema, with what is wrong with each
    parameter."""

    def __init__(self, fields: dict[str, str]):
        self.fields = fields
        super().__init__("; ".join(f"{key}: {why}" for key, why in fields.items()))

    def to_dict(self) -> dict:
        return {
            "error": "invalid_request",
            "message": "The search request is not valid.",
            "fields": self.fields,
        }


@dataclass
class SearchRequest:
    query: str = ""
    page: int = 1
    size: int = DEFAULT_SIZE
    sorting: str = facets.NEWEST
    type: str | None = None
    publication_type: str | None = None
    tags: list[str] = field(default_factory=list)
    date_from: date | None = None
    date_to: date | None = None
    year: int | None = None
    only_with_authors: bool = False
    # The facets asked for, by key: (lowest, highest), either None.
    ranges: dict[str, tuple[int | None, int | None]] = field(default_factory=dict)
    search_after: list | None = None


def _given(args, key):
    value = args.get(key)
    if value is None:
        return None
    value = value.strip()
    return value or None


def _whole(raw, lowest, highest=None):
    try:
        number = int(raw)
    except (TypeError, ValueError):
        return None
    if number < lowest or (highest is not None and number > highest):
        return None
    return number


def _iso_date(raw):
    try:
        return date.fromisoformat(raw) if len(raw) == 10 else None
    except ValueError:
        return None


def encode_cursor(values: list) -> str:
    """The ``next`` of a page: where the following one starts."""
    raw = json.dumps(values, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> list | None:
    padded = cursor + "=" * (-len(cursor) % 4)
    try:
        values = json.loads(base64.urlsafe_b64decode(padded.encode()))
    except (binascii.Error, ValueError, UnicodeDecodeError):
        return None
    return values if isinstance(values, list) and values else None


def parse_search(args) -> SearchRequest:
    """The search ``args`` (a request's query string) ask for, or
    InvalidSearch naming every parameter that is wrong."""
    errors: dict[str, str] = {}
    request = SearchRequest()

    query = _given(args, "q") or ""
    if len(query) > MAX_QUERY:
        errors["q"] = f"At most {MAX_QUERY} characters."
    request.query = query

    raw = _given(args, "page")
    if raw is not None:
        request.page = _whole(raw, 1) or 0
        if not request.page:
            errors["page"] = "Must be a whole number from 1."
    raw = _given(args, "size")
    if raw is not None:
        request.size = _whole(raw, 1, MAX_SIZE) or 0
        if not request.size:
            errors["size"] = f"Must be a whole number from 1 to {MAX_SIZE}."
    if request.page and request.size and request.page * request.size > MAX_WINDOW:
        errors["page"] = (
            f"Pages reach the first {MAX_WINDOW} results; follow next past them."
        )

    sorting = _given(args, "sorting")
    if sorting is None:
        request.sorting = facets.RELEVANCE if query else facets.NEWEST
    elif facets.get_sort(sorting) is None:
        errors["sorting"] = "One of: " + ", ".join(s.key for s in facets.sorts())
    else:
        # Without words every document scores the same.
        request.sorting = (
            facets.NEWEST if sorting == facets.RELEVANCE and not query else sorting
        )

    kind = _given(args, "type")
    if kind is not None and kind not in TYPES:
        errors["type"] = "One of: " + ", ".join(TYPES)
    request.type = kind

    publication_type = _given(args, "publication_type")
    if publication_type is not None:
        if publication_type not in {pt.value for pt in PublicationType}:
            errors["publication_type"] = "Not a publication type."
        request.publication_type = publication_type

    tags = _given(args, "tags")
    if tags is not None:
        request.tags = [tag.strip() for tag in tags.split(",") if tag.strip()]
        if len(request.tags) > MAX_TAGS:
            errors["tags"] = f"At most {MAX_TAGS} tags."
        elif any(len(tag) > MAX_TAG for tag in request.tags):
            errors["tags"] = f"A tag has at most {MAX_TAG} characters."

    for key in ("date_from", "date_to"):
        raw = _given(args, key)
        if raw is not None:
            value = _iso_date(raw)
            if value is None:
                errors[key] = "An ISO date, YYYY-MM-DD."
            setattr(request, key, value)
    if request.date_from and request.date_to and request.date_from > request.date_to:
        errors["date_to"] = "Not before date_from."

    raw = _given(args, "year")
    if raw is not None:
        request.year = _whole(raw, 1, 9999)
        if request.year is None:
            errors["year"] = "A year, such as 2024."

    raw = _given(args, "only_with_authors")
    if raw is not None:
        if raw.lower() not in TRUE + FALSE:
            errors["only_with_authors"] = "true or false."
        request.only_with_authors = raw.lower() in TRUE

    for facet in facets.ranges():
        bounds = []
        for end in ("min", "max"):
            key = f"{facet.key}_{end}"
            raw = _given(args, key)
            value = None if raw is None else _whole(raw, 0)
            if raw is not None and value is None:
                errors[key] = "Must be a whole number from 0."
            bounds.append(value)
        low, high = bounds
        if low is not None and high is not None and low > high:
            errors[f"{facet.key}_max"] = f"Not below {facet.key}_min."
        if low is not None or high is not None:
            request.ranges[facet.key] = (low, high)

    cursor = _given(args, "search_after")
    if cursor is not None:
        request.search_after = decode_cursor(cursor)
        if request.search_after is None:
            errors["search_after"] = "Not a next this search gave."
        elif request.page != 1:
            errors["search_after"] = "Either page or search_after."

    if errors:
        raise InvalidSearch(errors)
    return request
