"""Explore asks the search and says what it found.

Explore holds no index and knows no dataset: the search feature
(splent_feature_search) browses the public sources the features register in
the framework's search registry (a hub's datasets and files, their facets,
their orders), with Elasticsearch or, on a light hub, in memory. Explore
turns a request of its page or of /api/v1/search into that browse, shows
each result as its source presents it, and answers in the shape
/api/v1/search has always had (RESULT_SCHEMA_VERSION).
"""

from __future__ import annotations

import logging

from flask import current_app

from splent_framework.search.schema import get_search_facets, get_search_sorts
from splent_framework.search.search_registry import (
    get_search_source,
    present_search_result,
)
from splent_framework.services.service_locator import get_service_class

from splent_io.splent_feature_explore.schema import (
    RELEVANCE,
    ExploreRequest,
    public_sources,
)

logger = logging.getLogger(__name__)

#: The version of what a result holds. A key that goes or changes meaning
#: raises it; a key added does not.
RESULT_SCHEMA_VERSION = 1

#: How many results the header's box lists.
SUGGESTIONS = 10


class SearchUnavailable(RuntimeError):
    """The product has no search feature to ask."""


class ExploreService:
    def search(self):
        """The search feature's service, asked for by name."""
        try:
            service = get_service_class(
                current_app._get_current_object(), "SearchService"
            )()
        except (KeyError, RuntimeError) as error:
            raise SearchUnavailable("This product has no search feature.") from error
        if not hasattr(service, "browse"):
            raise SearchUnavailable("This product's search browses nothing.")
        return service

    # ── What the page offers ─────────────────────────────────────────────

    @staticmethod
    def sources() -> list[dict]:
        return [get_search_source(key) for key in public_sources()]

    @staticmethod
    def facets() -> list:
        return get_search_facets()

    @staticmethod
    def facet_groups() -> list[tuple]:
        """The facets under the heading of their group, (label, facets), the
        groups in the order of their first facet (the datasets', the
        models', the files')."""
        groups: list[tuple] = []
        for facet in get_search_facets():
            for label, members in groups:
                if str(label or "") == str(facet.group or ""):
                    members.append(facet)
                    break
            else:
                groups.append((facet.group, [facet]))
        return groups

    @classmethod
    def panel(cls, counts: dict, args) -> list[dict]:
        """The filters as the page draws them: each group with its facets,
        whether it opens (the first, and any with a choice made) and
        whether it shows at all. A facet with nothing to offer and nothing
        chosen hides (the datasets' facets while looking in the files), and
        a group of such facets with it."""
        groups = []
        for label, members in cls.facet_groups():
            facets = []
            for facet in members:
                found = counts.get(facet.key)
                names = (
                    facet.key,
                    f"{facet.key}_min",
                    f"{facet.key}_max",
                    f"{facet.key}_from",
                    f"{facet.key}_to",
                )
                chosen = any(str(args.get(name) or "").strip() for name in names)
                if facet.kind == "range":
                    has = bool(found) and any(
                        found.get(end) is not None for end in ("min", "max")
                    )
                elif facet.kind == "boolean":
                    has = any(
                        v.get("value") is True and v.get("count") for v in found or []
                    )
                else:
                    has = bool(found)
                facets.append(
                    {"facet": facet, "chosen": chosen, "hidden": not has and not chosen}
                )
            groups.append(
                {
                    "label": label,
                    "facets": facets,
                    "hidden": all(item["hidden"] for item in facets),
                    "chosen": any(item["chosen"] for item in facets),
                }
            )
        shown = [group for group in groups if not group["hidden"]]
        for group in groups:
            group["open"] = group["chosen"] or (bool(shown) and group is shown[0])
        return groups

    @staticmethod
    def sorts() -> list:
        """The orders the page offers: the best match, then the registered."""
        from flask_babel import lazy_gettext as _l

        from splent_framework.search.schema import Sort

        return [Sort(RELEVANCE, _l("Best match"), (), order=0)] + get_search_sorts()

    # ── Asking ───────────────────────────────────────────────────────────

    def browse(self, request: ExploreRequest) -> dict:
        from splent_io.splent_feature_search.faceted import Browse, decode_cursor

        return self.search().browse(
            Browse(
                query=request.query,
                sources=request.sources,
                choices=request.choices,
                sorting=request.sorting,
                size=request.size,
                page=request.page,
                search_after=(
                    decode_cursor(request.search_after)
                    if request.search_after
                    else None
                ),
            )
        )

    @staticmethod
    def present(result: dict) -> dict:
        shown = present_search_result(result["source"], result["document"])
        shown.setdefault("type", result["source"])
        # The stored document holds no id (the search keeps it apart): a
        # source that does not present its own still answers with one.
        shown.setdefault("id", result["id"])
        return shown

    def answer(self, request: ExploreRequest) -> dict:
        """What /api/v1/search answers: {schema_version, results, total,
        page, size, facets, next}. ``facets`` has how many results each
        source has with the choices made (``type``), and per facet key its
        values with their counts, or its least and most."""
        found = self.browse(request)
        facets = {
            "type": {key: found["sources"].get(key, 0) for key in public_sources()}
        }
        for key, values in found["facets"].items():
            facets[key] = values
        return {
            "schema_version": RESULT_SCHEMA_VERSION,
            "results": [self.present(result) for result in found["results"]],
            "total": found["total"],
            "page": request.page,
            "size": request.size,
            "facets": facets,
            "next": found["next"],
        }

    def suggestions(self, query: str) -> dict:
        """The header box's: the first results of the words, {results, total}
        as in uvlhub 2.12 (DC-1)."""
        found = self.browse(
            ExploreRequest(query=query, size=SUGGESTIONS, sorting=RELEVANCE)
        )
        return {
            "results": [self.present(result) for result in found["results"]],
            "total": found["total"],
        }

    # ── The index ────────────────────────────────────────────────────────

    def index_counts(self) -> dict:
        """How many documents of each public source the search holds."""
        found = self.browse(ExploreRequest(size=1))
        return {key: found["sources"].get(key, 0) for key in public_sources()}

    def reindex_all(self) -> dict:
        """Build the index of every public source again. Answers the report
        of each, by source."""
        search = self.search()
        if not search.available():
            # No engine: the search reads the sources themselves, so there
            # is nothing to build but what memory keeps of them.
            browser = search.faceted()
            return {key: browser.reindex(key) for key in public_sources()}
        return {key: search.reindex(key).get(key, {}) for key in public_sources()}
