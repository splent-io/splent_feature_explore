from flask import jsonify, render_template, request, url_for

from splent_framework.decorators.decorators import role_required

from splent_io.splent_feature_dataset.models import PUBLICATION_TYPE_LABELS
from splent_io.splent_feature_explore import explore_bp, facets
from splent_io.splent_feature_explore.schema import (
    MAX_QUERY,
    InvalidSearch,
    SearchRequest,
    parse_search,
)


def _published_years() -> list[int]:
    """The years a public dataset was created in, newest first: the choices
    of the page's Year, which named 2017 to 2024 whatever the hub held."""
    from sqlalchemy import extract

    from splent_framework.db import db
    from splent_io.splent_feature_dataset.access import DatasetAccessPolicy
    from splent_io.splent_feature_dataset.models import DataSet

    year = extract("year", DataSet.created_at)
    rows = (
        db.session.query(year)
        .filter(DatasetAccessPolicy.public_clause())
        .distinct()
        .order_by(year.desc())
    )
    return [int(value) for (value,) in rows if value]


def _published_types() -> list[tuple[str, str]]:
    """The publication types the public datasets have, as (value, label) by
    their label: the choices of the page's Publication type, which named
    every type Zenodo knows whatever the hub held (UXA-21)."""
    from splent_framework.db import db
    from splent_io.splent_feature_dataset.access import DatasetAccessPolicy
    from splent_io.splent_feature_dataset.models import DataSet, DSMetaData

    rows = (
        db.session.query(DSMetaData.publication_type)
        .join(DataSet, DataSet.ds_meta_data_id == DSMetaData.id)
        .filter(DatasetAccessPolicy.public_clause())
        .distinct()
    )
    types = {value for (value,) in rows if value is not None}
    return sorted(
        (
            (kind.value, PUBLICATION_TYPE_LABELS.get(kind, kind.name.title()))
            for kind in types
        ),
        key=lambda choice: choice[1],
    )


@explore_bp.route("/explore", methods=["GET"])
def index():
    """The explore page, open on the search its address asks for (?q=,
    and each filter by its name in /api/v1/search), so a search can be
    reloaded, gone back to and shared (UXA-19)."""
    from splent_io.splent_feature_explore.services import SearchService

    service = SearchService()
    return render_template(
        "explore/index.html",
        args=request.args,
        publication_types=_published_types(),
        # The ranges and the orders the features that know the files offer
        # (facets.py), those the search can give: without an index, explore's
        # own orders and no range.
        facets=service.ranges(),
        sorts=service.sorts(),
        years=_published_years(),
    )


@explore_bp.route("/search")
def search():
    """The header search box's, as in uvlhub 2.12: the first ten results of
    the words, as {results, total} (DC-1)."""
    from splent_io.splent_feature_explore.services import SearchService

    query = (request.args.get("q") or "").strip()[:MAX_QUERY]
    try:
        sorting = facets.RELEVANCE if query else facets.NEWEST
        results, total = SearchService().search(
            SearchRequest(query=query, sorting=sorting)
        )
        return jsonify({"results": results, "total": total})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@explore_bp.route("/api/v1/search")
def api_search():
    """
    Search the hub's datasets and files
    ---
    tags:
      - Search
    description: >
      One result per dataset, at the newest version anyone may read, with
      every public version listed (versions), and the files of that version.
      The order is the best match when q has words, else the newest first.
      A parameter left empty counts as not sent; a parameter the search
      does not know is ignored. A request that breaks the schema gets a 400
      naming the parameters. Past the first 10000 results, follow next.
      schema_version names the shape of the results; it goes up when a key
      goes or changes meaning, not when one is added. A hub without a search
      index answers from its database, with the same keys: a dataset is
      found by its title, description, tags and authors, a file by its
      name, and a facet's range or an order a feature adds gets a 400.
    parameters:
      - {name: q, in: query, type: string, maxLength: 200, description: "Words to look for"}
      - {name: page, in: query, type: integer, minimum: 1, default: 1}
      - {name: size, in: query, type: integer, minimum: 1, maximum: 50, default: 10}
      - {name: sorting, in: query, type: string, description: "relevance, newest, oldest, or an order a feature adds (most_liked with rating)"}
      - {name: type, in: query, type: string, enum: [dataset, hubfile]}
      - {name: publication_type, in: query, type: string}
      - {name: tags, in: query, type: string, description: "Up to 10, comma separated"}
      - {name: date_from, in: query, type: string, format: date}
      - {name: date_to, in: query, type: string, format: date}
      - {name: year, in: query, type: integer}
      - {name: only_with_authors, in: query, type: boolean}
      - {name: search_after, in: query, type: string, description: "The next of the page before, in place of page"}
    responses:
      200:
        description: >
          {schema_version, results, total, page, size, facets: {type:
          {dataset, hubfile}}, next}. Each result has type, id, doi (a
          DOI, or null), pid and pid_scheme (its identifier, whatever its
          scheme), identifier_label (DOI, or ID for an identifier of the
          hub's own), landing_path, published_at (ISO 8601) and size_bytes,
          besides the keys of uvlhub 2.12 (title, url, dataset_doi,
          filename, created_at...), and the numbers the facets of the
          product add.
      400:
        description: "{error: invalid_request, message, fields: {parameter: why}}"
    """
    from splent_io.splent_feature_explore.services import SearchService

    try:
        return jsonify(SearchService().answer(parse_search(request.args)))
    except InvalidSearch as invalid:
        return jsonify(invalid.to_dict()), 400


@explore_bp.route("/explore/admin/reindex", methods=["POST"])
@role_required("admin")
def admin_reindex():
    """Reindex every public dataset and file, from the panel's card
    (hooks.search_index_card): what `feature:explore reindex` does."""
    from flask import abort, flash, redirect
    from flask_babel import gettext as _

    from splent_io.splent_feature_explore.services import SearchService

    service = SearchService()
    if service.engine is None:
        abort(404)
    datasets, hubfiles = service.reindex_all()
    flash(
        _(
            "The search index holds %(datasets)s datasets and %(files)s files again.",
            datasets=datasets,
            files=hubfiles,
        ),
        "success",
    )
    return redirect(url_for("admin.dashboard"))
