"""API v2's search: GET /api/v2/search.

The search of /api/v1/search (schema.py's parameters, ExploreService's
browse), answered as API v2 answers a list (splent_framework.api): ``data``,
``page`` and ``links`` with an opaque cursor, the ``Link`` header, an ETag,
and errors as problem+json.

- ``limit`` from 1 to 100, 20 by default. The search engine gives at most
  50 results a call, so a longer page asks it again from where it stopped.
- ``cursor`` is the engine's own ``search_after`` (``next`` in v1): a page
  costs what the first does, however far it is.
- ``sort`` is v1's ``sorting``: relevance, newest, oldest, or an order a
  feature adds.
- Every facet the hub registers is a parameter, as in v1, and ``facets``
  says how many results each choice leaves.

Each result is ``type`` (its source), ``score`` and what its source shows of
it. A feature that serves API v2's resources presents its own results as
those resources, ``register_api_presenter`` (dataset_api presents a dataset
as /api/v2/datasets/{id} answers it); a source nobody presents shows the
document the search keeps.

A caller without a token is counted against the public reads of its
address, apikeys' (bearer.py), in a product that has apikeys.
"""

from __future__ import annotations

from typing import Callable

from flask import request
from splent_framework.api import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    PROBLEM,
    Page,
    Problem,
    conditional,
    page_answer,
    read_limit,
)
from werkzeug.datastructures import MultiDict

from splent_io.splent_feature_explore import explore_bp
from splent_io.splent_feature_explore.schema import (
    MAX_SIZE,
    InvalidSearch,
    parse_search,
    public_sources,
)
from splent_io.splent_feature_explore.services import (
    ExploreService,
    SearchUnavailable,
)

#: How each source's results are shown in API v2, by source key.
_presenters: dict[str, Callable] = {}

#: The parameters of v1 that v2 names otherwise, or reads itself.
_OWN = ("limit", "cursor", "sort", "page", "size", "sorting", "search_after")

#: What a document keeps for the search alone.
_INTERNAL = ("content",)


def register_api_presenter(source: str, present: Callable) -> None:
    """Show the results of ``source`` in API v2 as ``present(documents)``
    says: one dict for each document the search keeps (with the search's
    ``id`` when it holds none), in their order, or None for one it no
    longer shows (it is left out of the page)."""
    _presenters[source] = present


def clear_api_presenters() -> None:
    _presenters.clear()


def _caller() -> None:
    """The caller's token, when it sends one, or the public reads of its
    address: apikeys', in a product with apikeys."""
    try:
        from splent_io.splent_feature_apikeys.bearer import authenticate
    except ImportError:
        return
    authenticate(None, public=True)


def _asked():
    """The search the request asks for, as v1 reads it, with v2's names."""
    args = MultiDict(
        [
            (key, value)
            for key, value in request.args.items(multi=True)
            if key not in _OWN
        ]
    )
    sort = (request.args.get("sort") or "").strip()
    if sort:
        args["sorting"] = sort
    try:
        asked = parse_search(args)
    except InvalidSearch as invalid:
        fields = dict(invalid.fields)
        if "sorting" in fields:
            fields["sort"] = fields.pop("sorting")
        raise Problem(
            400, "invalid_parameter", "The search request is not valid.", errors=fields
        ) from None
    cursor = (request.args.get("cursor") or "").strip()
    if cursor:
        from splent_io.splent_feature_search.faceted import decode_cursor

        try:
            decode_cursor(cursor)
        except ValueError:
            message = "Not a cursor this search gave out."
            raise Problem(
                400, "invalid_cursor", message, errors={"cursor": message}
            ) from None
        asked.search_after = cursor
    return asked


def _present(results: list[dict]) -> list[dict]:
    """Each result as its source shows it in v2, in the engine's order."""
    by_source: dict[str, list[int]] = {}
    for index, result in enumerate(results):
        by_source.setdefault(result["source"], []).append(index)
    shown: list = [None] * len(results)
    for source, indexes in by_source.items():
        # The stored document holds no id of its own: the search keeps it.
        documents = [
            {"id": results[i]["id"], **results[i]["document"]} for i in indexes
        ]
        present = _presenters.get(source)
        if present is None:
            items = [
                {k: v for k, v in document.items() if k not in _INTERNAL}
                for document in documents
            ]
        else:
            items = present(documents)
        for index, item in zip(indexes, items):
            if item is not None:
                shown[index] = {
                    "type": source,
                    "score": results[index].get("score"),
                    **item,
                }
    return [item for item in shown if item is not None]


@explore_bp.route("/api/v2/search", methods=["GET"])
def v2_search():
    """Search the hub."""
    _caller()
    limit = read_limit()
    asked = _asked()
    service = ExploreService()
    results: list[dict] = []
    first = None
    try:
        while True:
            asked.size = min(limit - len(results), MAX_SIZE)
            found = service.browse(asked)
            first = first or found
            results.extend(found["results"])
            if len(results) >= limit or not found["next"]:
                break
            asked.search_after = found["next"]
    except SearchUnavailable:
        raise Problem(503, "search_unavailable", "This hub has no search.") from None
    facets = {"type": {key: first["sources"].get(key, 0) for key in public_sources()}}
    facets.update(first["facets"])
    page = Page(
        items=results, limit=limit, next_cursor=found["next"], total=first["total"]
    )
    return conditional(page_answer(_present(results), page, facets=facets))


_TEXT = {"type": "string"}


def _query(name: str, description: str, schema=None) -> dict:
    return {
        "name": name,
        "in": "query",
        "required": False,
        "description": description,
        "schema": schema or _TEXT,
    }


def _problem(description: str) -> dict:
    return {
        "description": description,
        "content": {
            PROBLEM: {
                "schema": {
                    "title": "ProblemV2",
                    "type": "object",
                    "properties": {
                        "type": _TEXT,
                        "title": _TEXT,
                        "status": {"type": "integer"},
                        "code": _TEXT,
                        "detail": _TEXT,
                        "errors": {"type": "object", "additionalProperties": _TEXT},
                    },
                }
            }
        },
    }


v2_search.openapi = {
    "tags": ["Search"],
    "summary": "Search the hub",
    "description": " ".join(
        """The public sources of the hub, its datasets (one result per
        lineage, at the newest version anyone may read) and their files. The
        best match first when q has words, else the newest. Every facet the
        hub registers is a parameter, by its kind: values for a list
        (tags=a,b), <key>_min and <key>_max for a range, true or false, years
        or <key>_from and <key>_to for a date. Each result has type, its
        source, and score, with what its source shows: a dataset as
        /api/v2/datasets/{id} answers it, a file as /api/v2/files/{id}.""".split()
    ),
    "security": [{}, {"ApiKeyAuth": []}],
    "parameters": [
        _query("q", "Words to look for", {"type": "string", "maxLength": 200}),
        _query("type", "A source: dataset or hubfile in a hub"),
        _query(
            "sort",
            "relevance, newest, oldest, or an order a feature adds (most_liked)",
        ),
        _query("publication_type", "One of its values"),
        _query("tags", "Comma separated, or the parameter repeated"),
        _query("published", "Years, comma separated"),
        _query("has_doi", "true or false", {"type": "boolean"}),
        _query(
            "limit",
            f"How many results a page holds, from 1 to {MAX_LIMIT}",
            {
                "type": "integer",
                "minimum": 1,
                "maximum": MAX_LIMIT,
                "default": DEFAULT_LIMIT,
            },
        ),
        _query("cursor", "Where the page starts: the cursor in links.next"),
    ],
    "responses": {
        "200": {
            "description": "A page of results, and the facets",
            "content": {
                "application/json": {
                    "schema": {
                        "title": "SearchPageV2",
                        "type": "object",
                        "properties": {
                            "data": {"type": "array", "items": {"type": "object"}},
                            "page": {"type": "object"},
                            "links": {"type": "object"},
                            "facets": {
                                "type": "object",
                                "description": "type, how many results each source "
                                "has with the choices made, and per facet key its "
                                "values with their counts, or its least and most",
                            },
                        },
                    }
                }
            },
        },
        "304": {"description": "The page has not changed since the ETag"},
        "400": _problem(
            "A parameter that breaks the schema (invalid_parameter), or a cursor "
            "this search did not give (invalid_cursor), named under errors"
        ),
        "401": _problem("A token that is unknown, revoked or expired"),
        "429": _problem(
            "Too many calls without a token from one address this minute "
            "(rate_limited), with Retry-After"
        ),
        "503": _problem("The hub has no search (search_unavailable)"),
    },
}
