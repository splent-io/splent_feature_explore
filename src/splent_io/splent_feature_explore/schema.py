"""What /api/v1/search and the explore page take, checked before anything is
asked of the search (DC-3).

Each parameter has a type and its limits, and a request that breaks one is
answered with a 400 that names it, as JSON:

    {"error": "invalid_request", "message": "...",
     "fields": {"size": "Must be a whole number from 1 to 50."}}

A parameter left empty is a parameter not sent, as the page sends its
untouched filters. One this schema does not know is ignored, so a client
written for a later release still gets an answer.

| Parameter | Type |
|---|---|
| ``q`` | Words, at most 200 characters |
| ``page``, ``size`` | Whole numbers: the page from 1, the size from 1 to 50 |
| ``sorting`` | ``relevance`` or an order a feature registered (newest, oldest, most_liked...) |
| ``type`` | A public source of the search (``dataset``, ``hubfile`` in a hub) |
| ``search_after`` | The ``next`` of the page before, instead of ``page`` |
| ``<facet>`` | A registered facet, by its kind: below |

Every facet the features register is asked for by its key, whatever hub
this is:

- TERMS (``tags``, ``publication_type``, ``artifact_type``...): one or more
  values, the parameter repeated or comma separated;
- RANGE (``features``, ``models``...): ``<key>_min`` and ``<key>_max``,
  whole numbers from 0;
- LOG_RANGE (``configurations``): orders of magnitude, as the facet lists
  them (``1k``, ``1M``...);
- BOOLEAN (``has_doi``, ``named_authors``...): ``true`` or ``false``;
- DATE (``published``): years, or ``<key>_from`` and ``<key>_to`` as ISO
  dates.

The parameters of uvlhub 2.12 and of explore before keep meaning what they
meant: ``year``, ``date_from`` and ``date_to`` the publication date,
``only_with_authors`` the datasets that name their authors.

The search never goes further than MAX_WINDOW results by pages: past that
a client follows ``next``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from splent_framework.search.schema import (
    BOOLEAN_FACET,
    DATE_FACET,
    LOG_RANGE,
    RANGE,
    TERMS,
    get_search_facets,
    get_search_sort,
    get_search_sorts,
)
from splent_framework.search.search_registry import get_search_sources

MAX_QUERY = 200
MAX_SIZE = 50
DEFAULT_SIZE = 10
MAX_VALUES = 10
MAX_VALUE = 100
MAX_WINDOW = 10_000
RELEVANCE = "relevance"
NEWEST = "newest"
TRUE = ("true", "1", "yes", "on")
FALSE = ("false", "0", "no", "off")

#: The parameters of before, as (parameter, facet, how).
LEGACY = {
    "year": "published",
    "date_from": "published",
    "date_to": "published",
    "only_with_authors": "named_authors",
}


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
class ExploreRequest:
    query: str = ""
    page: int = 1
    size: int = DEFAULT_SIZE
    sorting: str = ""
    sources: tuple = ()
    choices: dict = field(default_factory=dict)
    search_after: str | None = None


def public_sources() -> list[str]:
    return [source["key"] for source in get_search_sources() if source.get("public")]


def _given(args, key):
    value = args.get(key)
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def _many(args, key) -> list[str]:
    """Every value of ``key``: the parameter repeated, each comma separated."""
    getlist = getattr(args, "getlist", None)
    raw = getlist(key) if getlist else [args.get(key)]
    values = []
    for item in raw:
        for part in str(item or "").split(","):
            if part.strip():
                values.append(part.strip())
    return values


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
        return date.fromisoformat(raw).isoformat() if len(raw) == 10 else None
    except ValueError:
        return None


def _facet_choice(args, facet, errors):
    """What ``args`` choose of ``facet``, or None for no choice."""
    key = facet.key
    if facet.kind in (TERMS, LOG_RANGE):
        values = _many(args, key)
        if len(values) > MAX_VALUES:
            errors[key] = f"At most {MAX_VALUES} values."
        elif any(len(value) > MAX_VALUE for value in values):
            errors[key] = f"A value has at most {MAX_VALUE} characters."
        return values or None
    if facet.kind == BOOLEAN_FACET:
        raw = _given(args, key)
        if raw is None:
            return None
        if raw.lower() not in TRUE + FALSE:
            errors[key] = "true or false."
            return None
        return raw.lower() in TRUE
    if facet.kind == RANGE:
        bounds = []
        for end in ("min", "max"):
            name = f"{key}_{end}"
            raw = _given(args, name)
            value = None if raw is None else _whole(raw, 0)
            if raw is not None and value is None:
                errors[name] = "Must be a whole number from 0."
            bounds.append(value)
        least, most = bounds
        if least is not None and most is not None and least > most:
            errors[f"{key}_max"] = f"Not below {key}_min."
        return (least, most) if least is not None or most is not None else None
    if facet.kind == DATE_FACET:
        years = []
        for raw in _many(args, key):
            year = _whole(raw, 1, 9999)
            if year is None:
                errors[key] = "Years, such as 2024."
            else:
                years.append(year)
        bounds = []
        for end in ("from", "to"):
            name = f"{key}_{end}"
            raw = _given(args, name)
            value = None if raw is None else _iso_date(raw)
            if raw is not None and value is None:
                errors[name] = "An ISO date, YYYY-MM-DD."
            bounds.append(value)
        if bounds[0] and bounds[1] and bounds[0] > bounds[1]:
            errors[f"{key}_to"] = f"Not before {key}_from."
        if bounds[0] or bounds[1]:
            return tuple(bounds)
        return years or None
    return None


def _legacy(args, errors) -> dict:
    """The parameters of before, as the facets they meant."""
    asked = {}
    for name, end in (("date_from", "published_from"), ("date_to", "published_to")):
        raw = _given(args, name)
        if raw is not None:
            value = _iso_date(raw)
            if value is None:
                errors[name] = "An ISO date, YYYY-MM-DD."
            asked[end] = value
    year = _given(args, "year")
    if year is not None:
        value = _whole(year, 1, 9999)
        if value is None:
            errors["year"] = "A year, such as 2024."
        else:
            asked["published"] = [value]
    authors = _given(args, "only_with_authors")
    if authors is not None:
        if authors.lower() not in TRUE + FALSE:
            errors["only_with_authors"] = "true or false."
        elif authors.lower() in TRUE:
            asked["named_authors"] = True
    return asked


def parse_search(args) -> ExploreRequest:
    """The search ``args`` (a request's query string) ask for, or
    InvalidSearch naming every parameter that is wrong."""
    errors: dict[str, str] = {}
    request = ExploreRequest()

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
    if (
        sorting is not None
        and sorting != RELEVANCE
        and get_search_sort(sorting) is None
    ):
        errors["sorting"] = "One of: " + ", ".join(
            [RELEVANCE] + [sort.key for sort in get_search_sorts()]
        )
    elif sorting in (None, RELEVANCE) and not query:
        # Without words every result scores the same: the newest first.
        request.sorting = NEWEST if get_search_sort(NEWEST) else ""
    else:
        request.sorting = sorting or RELEVANCE

    kind = _given(args, "type")
    if kind is not None:
        if kind not in public_sources():
            errors["type"] = "One of: " + ", ".join(public_sources())
        else:
            request.sources = (kind,)

    legacy = _legacy(args, errors)
    for facet in get_search_facets():
        choice = _facet_choice(args, facet, errors)
        if facet.kind == DATE_FACET and choice is None:
            least = legacy.get(f"{facet.key}_from")
            most = legacy.get(f"{facet.key}_to")
            if least or most:
                choice = (least, most)
            elif facet.key in legacy:
                choice = legacy[facet.key]
        elif choice is None and facet.key in legacy:
            choice = legacy[facet.key]
        if choice is not None:
            request.choices[facet.key] = choice

    cursor = _given(args, "search_after")
    if cursor is not None:
        from splent_io.splent_feature_search.faceted import decode_cursor

        try:
            decode_cursor(cursor)
        except ValueError:
            errors["search_after"] = "Not a next this search gave."
        else:
            if request.page != 1:
                errors["search_after"] = "Either page or search_after."
            request.search_after = cursor

    if errors:
        raise InvalidSearch(errors)
    return request
