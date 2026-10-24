"""What the explore page can narrow its results by, declared by the features
that know it, so explore names none of them.

A facet is a whole number the index keeps on the document of a dataset, of
a file or of both, and a range the page and /api/v1/search narrow by. In
uvlhub the uvl feature registers the number of UVL models of a dataset and
the feature model of each file, and factlabel the number of features; a hub
of another kind registers its own, or none:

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
  on the document of a dataset and of a file;
- ``order`` places its control among the others, lower first.

Like the other registries, it is filled from init_feature, once per app,
and read while serving. Registering a key again replaces it.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Facet:
    key: str
    label: object
    field: str
    dataset_value: object = None
    hubfile_value: object = None
    order: int = 100


_facets: dict[str, Facet] = {}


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
