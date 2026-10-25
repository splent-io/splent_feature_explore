"""What the explore page can narrow its results by, and order them by,
declared by the features that know it, so explore names none of them.

A facet is a whole number the index keeps on the document of a dataset, of
a file or of both, and a range the page and /api/v1/search narrow by. In
uvlhub the uvl feature registers the number of UVL models of a dataset and
the feature model of each file, factlabel the number of features, and
rating the votes a dataset has; a hub of another kind registers its own, or
none:

    register_facet(
        "models", "Number of models", field="number_of_models",
        dataset_value=lambda dataset: ..., order=20,
    )

- ``key`` names it: the search API takes ``<key>_min`` and ``<key>_max``,
  and the page's inputs carry it;
- ``label`` is what the page calls it, None for a value a hit only carries,
  with no control on the page;
- ``field`` is the integer field of the index it goes in;
- ``dataset_value(dataset)`` and ``hubfile_value(hubfile)`` give its value
  on the document of a dataset and of a file. The dataset is the version
  its lineage shows, the newest one anyone may read (D15);
- ``order`` places its control among the others, lower first.

A sort is an order of the results, the ``sorting`` of the search API and
the choices of the page's "Sort by". explore offers the best match first
(``relevance``, the order of a query with words), the newest and the
oldest; a feature adds the orders its fields give, as rating does with the
most liked first:

    register_sort(
        "most_liked", "Most liked",
        {"net_likes": {"order": "desc", "missing": "_last"}},
        order=30,
    )

Its clauses are Elasticsearch sort clauses, on fields of the index, and
explore adds the newest first and the document's key after them, so equal
results come in one order and a page can follow another (search_after).

Like the other registries, both are filled from init_feature, once per
app, and read while serving. Registering a key again replaces it.
"""

from dataclasses import dataclass, field

from flask_babel import lazy_gettext as _l


@dataclass(frozen=True)
class Facet:
    key: str
    label: object
    field: str
    dataset_value: object = None
    hubfile_value: object = None
    order: int = 100


@dataclass(frozen=True)
class Sort:
    key: str
    label: object
    clauses: tuple = field(default_factory=tuple)
    order: int = 100


#: The order of a query with words: Elasticsearch's score. Without words
#: every document scores the same, and the newest come first.
RELEVANCE = "relevance"
NEWEST = "newest"

_facets: dict[str, Facet] = {}

_sorts: dict[str, Sort] = {
    RELEVANCE: Sort(RELEVANCE, _l("Best match"), ("_score",), order=0),
    NEWEST: Sort(NEWEST, _l("Newest first"), ({"created_at": {"order": "desc"}},), 10),
    "oldest": Sort(
        "oldest", _l("Oldest first"), ({"created_at": {"order": "asc"}},), 20
    ),
}


def register_facet(
    key: str,
    label,
    *,
    field: str,
    dataset_value=None,
    hubfile_value=None,
    order: int = 100,
) -> None:
    _facets[key] = Facet(key, label, field, dataset_value, hubfile_value, order)


def get_facet(key: str) -> Facet | None:
    return _facets.get(key)


def facets() -> list[Facet]:
    """Every facet, in the order of their controls."""
    return sorted(_facets.values(), key=lambda facet: (facet.order, facet.key))


def ranges() -> list[Facet]:
    """The facets the page and the API narrow by: those with a label."""
    return [facet for facet in facets() if facet.label]


def mapping() -> dict:
    """The fields of the index the facets keep."""
    return {facet.field: {"type": "integer"} for facet in facets()}


def values(document_of: str, item) -> dict:
    """The fields the facets add to the document of ``item``, a dataset or
    a file (``document_of`` is "dataset" or "hubfile")."""
    fields = {}
    for facet in facets():
        value = getattr(facet, f"{document_of}_value")
        if value is not None:
            fields[facet.field] = value(item)
    return fields


def register_sort(key: str, label, *clauses, order: int = 100) -> None:
    _sorts[key] = Sort(key, label, tuple(clauses), order)


def get_sort(key: str) -> Sort | None:
    return _sorts.get(key)


def sorts() -> list[Sort]:
    """Every order, as the page offers them."""
    return sorted(_sorts.values(), key=lambda sort: (sort.order, sort.key))
