"""Functional tests for splent_feature_explore (ported from uvlhub's explore
tests, with the search service stubbed instead of the Elasticsearch client)."""

import re
from unittest.mock import patch

import pytest
from splent_framework.hooks.template_hooks import get_template_hooks

from splent_io.splent_feature_explore.services import SearchService

HIT = {"type": "dataset", "title": "Pizza models", "dataset_id": 1}


def test_explore_page_lists_the_publication_types_the_datasets_have(
    test_client, make_user, make_dataset
):
    # Only the types of the public datasets, not every type Zenodo knows
    # (UXA-21); make_dataset's are books.
    with test_client.application.app_context():
        make_dataset(make_user())

    body = test_client.get("/explore").data.decode()
    types = body[
        body.index('id="filter-publication-type"') : body.index(
            "</select>", body.index('id="filter-publication-type"')
        )
    ]

    assert 'value="book"' in types and "Book" in types
    assert "Taxonomic Treatment" not in types
    assert "explore.bundle.js" in body


def test_the_page_opens_on_the_search_its_address_asks(test_client):
    # UXA-19: a search reloaded, gone back to or shared is the same search.
    body = test_client.get(
        "/explore?q=pizza&tags=uvl&only_with_authors=true&sorting=newest"
    ).data.decode()

    assert re.search(r'<input id="search-query" name="q"[^>]*value="pizza"', body)
    assert re.search(r'<input id="filter-tags" name="tags"[^>]*value="uvl"', body)
    assert re.search(r'id="filter-only-authors"[^>]*checked', body)
    assert '<option value="newest" selected>' in body
    assert 'action="/explore" method="get"' in body


def test_every_control_of_the_search_has_its_label(test_client):
    # UXA-18: a label for each field, and the field's name as the API's.
    body = test_client.get("/explore").data.decode()
    start = body.index('id="explore-form"')
    form = body[start : body.index("</form>", start)]
    fields = re.findall(r'<(?:input|select)\b[^>]*\bid="([^"]+)"[^>]*>', form)

    assert "search-query" in fields and "filter-year" in fields
    for field in fields:
        assert f'for="{field}"' in form, field
    for tag in re.findall(r"<(?:input|select)\b[^>]*>", form):
        assert ' name="' in tag, tag


def test_the_page_offers_a_range_per_facet_with_a_label(
    test_client, isolated_facets, with_index
):
    """The facets come from the features that know the files: explore draws
    a range for each, and none for a value a hit only carries."""
    isolated_facets.register_facet("stars", "Number of stars", field="stars", order=20)
    isolated_facets.register_facet("weight", "Weight", field="weight", order=10)
    isolated_facets.register_facet("hidden", None, field="hidden")

    body = test_client.get("/explore").data.decode()

    assert body.index("Weight") < body.index("Number of stars")
    assert 'data-facet-param="stars_min"' in body
    assert 'data-facet-param="weight_max"' in body
    assert "hidden_min" not in body


def test_the_page_offers_the_registered_orders_best_match_first(
    test_client, isolated_facets, with_index
):
    isolated_facets.register_sort("most_liked", "Most liked", {"net_likes": "desc"})

    body = test_client.get("/explore").data.decode()
    select = body[body.index('id="filter-sorting"') :]

    assert select.index('value="relevance"') < select.index('value="newest"')
    assert 'value="most_liked"' in select


def test_without_an_index_the_page_offers_what_the_database_gives(
    test_client, isolated_facets, without_index
):
    """No range, since the facets' values are the index's, and explore's
    own orders, not the ones the features order the index by."""
    isolated_facets.register_facet("stars", "Number of stars", field="stars")
    isolated_facets.register_sort("most_liked", "Most liked", {"net_likes": "desc"})

    body = test_client.get("/explore").data.decode()
    select = body[body.index('id="filter-sorting"') :]

    assert "stars_min" not in body
    assert 'value="most_liked"' not in select
    for own in ("relevance", "newest", "oldest"):
        assert f'value="{own}"' in select


def test_the_years_offered_are_those_of_the_public_datasets(
    test_client, make_user, make_dataset
):
    with test_client.application.app_context():
        user = make_user()
        make_dataset(user)
        make_dataset(user, doi=None)  # a draft names no year

    body = test_client.get("/explore").data.decode()
    years = body[
        body.index('id="filter-year"') : body.index(
            "</select>", body.index('id="filter-year"')
        )
    ]

    from datetime import datetime

    assert f'value="{datetime.now().year}"' in years
    assert 'value="2017"' not in years


def test_explore_answers_get_only(test_client):
    assert test_client.post("/explore").status_code == 405


def test_api_search_passes_every_filter(test_client, isolated_facets):
    isolated_facets.register_facet("features", "Features", field="number_of_features")
    isolated_facets.register_facet("models", "Models", field="number_of_models")
    answer = {"schema_version": 1, "results": [HIT], "total": 1, "page": 2, "size": 5}
    with patch.object(SearchService, "answer", return_value=answer) as search:
        response = test_client.get(
            "/api/v1/search?q=pizza&publication_type=book&sorting=oldest&tags=a,%20b"
            "&date_from=2024-01-01&features_min=3&models_min=1&year=2024"
            "&only_with_authors=true&page=2&size=5"
        )

    assert response.status_code == 200
    assert response.get_json() == answer
    request = search.call_args.args[0]
    assert request.query == "pizza" and request.tags == ["a", "b"]
    assert request.ranges == {"features": (3, None), "models": (1, None)}
    assert request.year == 2024 and request.only_with_authors is True


def test_api_search_refuses_a_request_out_of_its_schema(test_client, isolated_facets):
    """DC-3: a 400 in JSON that names each parameter, and the index is
    never asked."""
    isolated_facets.register_facet("features", "Features", field="number_of_features")
    with patch.object(SearchService, "answer") as search:
        response = test_client.get(
            "/api/v1/search?size=500&features_max=x&date_to=soon"
        )

    assert response.status_code == 400
    body = response.get_json()
    assert body["error"] == "invalid_request"
    assert set(body["fields"]) == {"size", "features_max", "date_to"}
    search.assert_not_called()


def test_api_search_refuses_what_a_hub_without_an_index_cannot_do(
    test_client, isolated_facets, without_index
):
    """A facet's range and an order a feature adds: a 400 that names them,
    not an answer that narrows or orders by nothing."""
    isolated_facets.register_facet("features", "Features", field="number_of_features")
    isolated_facets.register_sort("most_liked", "Most liked", {"net_likes": "desc"})

    response = test_client.get("/api/v1/search?features_min=3&sorting=most_liked")

    assert response.status_code == 400
    body = response.get_json()
    assert body["error"] == "invalid_request"
    assert set(body["fields"]) == {"features_min", "sorting"}


def test_api_search_answers_nothing_before_the_index_exists(test_client, with_index):
    with_index.missing_index = True

    response = test_client.get("/api/v1/search?q=pizza")

    assert response.status_code == 200
    assert response.get_json()["total"] == 0


def test_api_search_answers_get_only(test_client):
    assert test_client.post("/api/v1/search").status_code == 405


def test_legacy_search_endpoint(test_client):
    """/search answers {results, total}, the shape DC-1 names, with the
    best match first."""
    with patch.object(SearchService, "search", return_value=([HIT], 1)) as search:
        response = test_client.get("/search?q=pizza")

    assert response.status_code == 200
    assert response.get_json() == {"results": [HIT], "total": 1}
    request = search.call_args.args[0]
    assert (request.query, request.sorting, request.size) == ("pizza", "relevance", 10)


def test_legacy_search_reports_an_engine_failure(test_client):
    with patch.object(SearchService, "search", side_effect=RuntimeError("down")):
        response = test_client.get("/search?q=pizza")

    assert response.status_code == 500
    assert response.get_json() == {"error": "down"}


def test_without_an_index_the_search_answers_from_the_database(
    test_client, make_user, make_dataset, without_index
):
    """A hub without Elasticsearch: /api/v1/search, the header search box's
    /search and the explore page answer, from the database."""
    with test_client.application.app_context():
        make_dataset(make_user(), title="Pizza models")

    api = test_client.get("/api/v1/search?q=pizza").get_json()
    box = test_client.get("/search?q=pizza").get_json()

    assert [result["title"] for result in api["results"]] == ["Pizza models"]
    assert box == {"results": api["results"], "total": 1}
    assert test_client.get("/explore").status_code == 200


def test_layout_has_the_header_search(test_app):
    """The box, its script and the stylesheet, in the slots of the shell's
    header (the product's base template opens them)."""
    from splent_io.splent_feature_explore.hooks import (
        explore_stylesheet,
        header_search,
        header_search_script,
    )

    assert header_search in get_template_hooks("layout.header.menu")
    assert header_search_script in get_template_hooks("layout.scripts")
    with test_app.test_request_context("/explore"):
        box = str(header_search())
        script = str(header_search_script())
        stylesheet = str(explore_stylesheet())

    # A box in view, a GET form to Explore, labelled, its matches listed
    # under it as a combobox (UXA-04).
    search = box[box.index("data-search>") :]
    assert 'action="/explore" method="get"' in box
    assert 'name="q"' in search and 'role="combobox"' in search
    assert 'for="header-search-input"' in search
    assert "data-bs-toggle" not in search
    assert "data-search-input" in search
    assert "header_search.js" in script
    assert "/explore/css/explore.css" in stylesheet


def test_the_header_search_box_goes_with_its_parameter(test_app, monkeypatch):
    """EXPLORE_HEADER_SEARCH = false: a product whose header has the
    catalog's search draws neither the box nor its script (DC-1)."""
    from splent_io.splent_feature_explore.hooks import (
        header_search,
        header_search_script,
    )

    monkeypatch.setitem(test_app.config, "EXPLORE_HEADER_SEARCH", False)

    with test_app.test_request_context("/explore"):
        assert header_search() == header_search_script() == ""


def test_explore_draws_its_assets_from_the_feature(test_client):
    body = test_client.get("/explore").data.decode()

    assert 'class="splent-icon orcid-icon me-1 splent-icon-orcid"' in body
    assert "/explore/vendor/orcid" not in body
    assert "media/logos/orcid.svg" not in body
    assert test_client.get("/explore/css/explore.css").status_code == 200


EXPLORE_MORE = '<a href="/explore" class="btn btn-primary datasets-home-explore">'


@pytest.fixture
def home(test_client):
    """The test client, in a product with a home page (public's), where
    dataset draws its top datasets."""
    if not any(
        rule.rule == "/" for rule in test_client.application.url_map.iter_rules()
    ):
        pytest.skip("the app has no home page")
    return test_client


@pytest.fixture
def spanish(home, monkeypatch):
    """The test client, reading the pages in Spanish."""
    app = home.application
    supported = list(app.config.get("BABEL_SUPPORTED_LOCALES") or ["en"])
    monkeypatch.setitem(app.config, "BABEL_SUPPORTED_LOCALES", [*supported, "es"])
    with home.session_transaction() as session:
        session["locale"] = "es"
    return home


def test_home_offers_explore_more_datasets(home, make_user, make_dataset):
    # The link sits in dataset's top datasets section, which the home page
    # draws once there is a published dataset.
    with home.application.app_context():
        make_dataset(make_user())

    body = home.get("/").data.decode()

    assert EXPLORE_MORE in body
    assert "Explore more datasets" in body


def test_the_explore_link_is_in_the_slot_dataset_opens_for_it():
    # dataset's home section names no explore page: this feature puts the
    # link in the slot under the list.
    from splent_io.splent_feature_explore.hooks import explore_more_datasets

    assert explore_more_datasets in get_template_hooks("dataset.home.actions")


def test_the_explore_link_speaks_spanish(spanish, make_user, make_dataset):
    # The catalog that translates it is this feature's own.
    with spanish.application.app_context():
        make_dataset(make_user())

    body = spanish.get("/").data.decode()

    assert EXPLORE_MORE in body
    assert "Explorar más datasets" in body


# ── The search index on the admin panel (UXA-25) ─────────────────────────────


def test_the_panel_card_compares_the_index_with_the_hub(
    test_client, make_user, make_dataset, with_index, monkeypatch
):
    # The index holds one dataset, the hub has one public: in step.
    from flask_login import login_user

    from splent_io.splent_feature_explore.hooks import search_index_card
    from splent_io.splent_feature_explore.services import SearchService

    monkeypatch.setattr(
        SearchService, "index_counts", lambda self: {"dataset": 1, "hubfile": 3}
    )
    with test_client.application.test_request_context("/admin"):
        admin = make_user("root@example.com")
        admin.role = "admin"
        make_dataset(admin)
        login_user(admin)
        card = str(search_index_card())

    assert "It holds the 1 public datasets, and 3 files." in card
    assert 'action="/explore/admin/reindex"' in card


def test_the_panel_card_says_when_the_index_lags(
    test_client, make_user, make_dataset, with_index, monkeypatch
):
    from flask_login import login_user

    from splent_io.splent_feature_explore.hooks import search_index_card
    from splent_io.splent_feature_explore.services import SearchService

    monkeypatch.setattr(
        SearchService, "index_counts", lambda self: {"dataset": 0, "hubfile": 0}
    )
    with test_client.application.test_request_context("/admin"):
        admin = make_user("root@example.com")
        admin.role = "admin"
        make_dataset(admin)
        login_user(admin)
        card = str(search_index_card())

    assert "It holds 0 datasets, and the hub has 1 public." in card


def test_only_an_administrator_sees_the_card_or_reindexes(
    test_client, make_user, login, with_index
):
    from flask_login import login_user

    from splent_io.splent_feature_explore.hooks import search_index_card

    with test_client.application.test_request_context("/admin"):
        login_user(make_user())
        assert str(search_index_card()) == ""
    login()

    assert test_client.post("/explore/admin/reindex").status_code == 403
