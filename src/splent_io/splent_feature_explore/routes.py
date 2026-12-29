from flask import jsonify, render_template, request, url_for

from splent_framework.decorators.decorators import role_required

from splent_io.splent_feature_explore import explore_bp
from splent_io.splent_feature_explore.schema import (
    MAX_QUERY,
    InvalidSearch,
    parse_search,
)
from splent_io.splent_feature_explore.services import ExploreService


@explore_bp.route("/explore", methods=["GET"])
def index():
    """The explore page, open on the search its address asks for (?q=, and
    each filter by its name in /api/v1/search), so a search can be reloaded,
    gone back to and shared (UXA-19). The filters are those the features
    register, each drawn by its kind with how many results each choice
    leaves, from the first answer, which the page's script refreshes."""
    service = ExploreService()
    try:
        asked = parse_search(request.args)
    except InvalidSearch:
        asked = parse_search({})
    try:
        first = service.answer(asked)
    except Exception:  # noqa: BLE001 - the page draws, the script tells
        first = {"facets": {}, "total": None}
    return render_template(
        "explore/index.html",
        args=request.args,
        sources=service.sources(),
        panel=service.panel(first["facets"], request.args),
        sorts=service.sorts(),
        sorting=asked.sorting,
        counts=first["facets"],
    )


@explore_bp.route("/search")
def search():
    """The header search box's, as it always was: the first results of the
    words, as {results, total} (DC-1)."""
    query = (request.args.get("q") or "").strip()[:MAX_QUERY]
    try:
        return jsonify(ExploreService().suggestions(query))
    except Exception as e:  # noqa: BLE001
        return jsonify({"error": str(e)}), 500


@explore_bp.route("/api/v1/search")
def api_search():
    """
    Search the hub
    ---
    tags:
      - Search
    description: >
      The public sources of the hub, its datasets (one result per lineage,
      at the newest version anyone may read, with every public version
      listed) and their files. The order is the best match when q has words,
      else the newest first. Every facet the hub registers is a parameter,
      by its kind: values for a list (tags=a,b), <key>_min and <key>_max for
      a range, true or false, years or <key>_from and <key>_to for a date.
      The parameters of before keep their meaning (year, date_from, date_to,
      only_with_authors). A parameter left empty counts as not sent; one the
      search does not know is ignored. A request that breaks the schema
      gets a 400 naming the parameters. Past the first 10000 results,
      follow next. schema_version names the shape of the results; it goes
      up when a key goes or changes meaning, not when one is added.
    parameters:
      - {name: q, in: query, type: string, maxLength: 200, description: "Words to look for"}
      - {name: page, in: query, type: integer, minimum: 1, default: 1}
      - {name: size, in: query, type: integer, minimum: 1, maximum: 50, default: 10}
      - {name: sorting, in: query, type: string, description: "relevance, newest, oldest, or an order a feature adds (most_liked with rating)"}
      - {name: type, in: query, type: string, description: "A source: dataset or hubfile in a hub"}
      - {name: publication_type, in: query, type: string}
      - {name: tags, in: query, type: string, description: "Comma separated, or the parameter repeated"}
      - {name: published, in: query, type: string, description: "Years, comma separated"}
      - {name: has_doi, in: query, type: boolean}
      - {name: named_authors, in: query, type: boolean}
      - {name: search_after, in: query, type: string, description: "The next of the page before, in place of page"}
    responses:
      200:
        description: >
          {schema_version, results, total, page, size, facets, next}. facets
          has type ({dataset, hubfile}: how many of each with the choices
          made) and, per facet key, its values with their counts, or its
          least and most. Each result has type, id, doi (a DOI, or null),
          pid and pid_scheme, identifier_label (DOI, or ID for an identifier
          of the hub's own), landing_path, published_at (ISO 8601) and
          size_bytes, besides the keys API v1 always answered with (title, url,
          dataset_doi, filename, created_at...), and the values the features
          of the product add.
      400:
        description: "{error: invalid_request, message, fields: {parameter: why}}"
    """
    try:
        return jsonify(ExploreService().answer(parse_search(request.args)))
    except InvalidSearch as invalid:
        return jsonify(invalid.to_dict()), 400


@explore_bp.route("/explore/admin/reindex", methods=["POST"])
@role_required("admin")
def admin_reindex():
    """Build the search again, from the panel's card (hooks.search_index_card):
    what `feature:explore reindex` does."""
    from flask import abort, flash, redirect
    from flask_babel import gettext as _
    from splent_framework.urls import has_endpoint

    from splent_io.splent_feature_explore.services import SearchUnavailable

    try:
        reports = ExploreService().reindex_all()
    except SearchUnavailable:
        abort(404)
    held = sum(
        report.get("indexed", 0)
        for report in reports.values()
        if isinstance(report, dict)
    )
    flash(_("The search holds %(n)s documents again.", n=held), "success")
    home = "admin.dashboard" if has_endpoint("admin.dashboard") else "explore.index"
    return redirect(url_for(home))


# API v2's search (api_v2.py), on this blueprint.
from splent_io.splent_feature_explore import api_v2  # noqa: E402,F401
