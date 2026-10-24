"""Functional tests for splent_feature_explore (ported from uvlhub's explore
tests, with the search service stubbed instead of the Elasticsearch client)."""

from unittest.mock import patch

import pytest
from splent_framework.hooks.template_hooks import get_template_hooks

from splent_io.splent_feature_explore.services import UvlhubSearchService

HIT = {"type": "dataset", "title": "Pizza models", "dataset_id": 1}


def test_explore_page_lists_the_publication_types(test_client):
    body = test_client.get("/explore").data.decode()

    assert "Conference Paper" in body
    assert "explore.bundle.js" in body


def test_the_page_offers_a_range_per_facet_with_a_label(test_client, isolated_facets):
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


def test_api_search_passes_every_filter(test_client, isolated_facets):
    isolated_facets.register_facet("features", "Features", field="number_of_features")
    isolated_facets.register_facet("models", "Models", field="number_of_models")
    with patch.object(UvlhubSearchService, "search", return_value=([HIT], 1)) as search:
        response = test_client.get(
            "/api/v1/search?q=pizza&publication_type=book&sorting=oldest&tags=a,%20b"
            "&date_from=2024-01-01&features_min=3&features_max=x&models_min=1&year=2024"
            "&only_with_authors=true&page=2&size=5"
        )

    assert response.get_json() == {"results": [HIT], "total": 1, "page": 2, "size": 5}
    kwargs = search.call_args.kwargs
    assert kwargs["query"] == "pizza" and kwargs["tags"] == ["a", "b"]
    assert kwargs["ranges"] == {"features": (3, None), "models": (1, None)}
    assert kwargs["year"] == 2024 and kwargs["only_with_authors"] is True


def test_legacy_search_endpoint(test_client):
    with patch.object(UvlhubSearchService, "search", return_value=([HIT], 1)):
        response = test_client.get("/search?q=pizza")

    assert response.status_code == 200
    assert "results" in response.get_json()


def test_legacy_search_reports_an_engine_failure(test_client):
    with patch.object(UvlhubSearchService, "search", side_effect=RuntimeError("down")):
        response = test_client.get("/search?q=pizza")

    assert response.status_code == 500
    assert response.get_json() == {"error": "down"}


def test_layout_has_the_header_search(test_client):
    body = test_client.get("/explore").data.decode()

    # A Bootstrap dropdown that stays open while the reader types in it.
    search = body[body.index("data-search>") :]
    assert 'data-bs-toggle="dropdown" data-bs-auto-close="outside"' in search
    assert "data-search-input" in search
    assert "header_search.js" in body
    assert "/explore/css/explore.css" in body


def test_explore_draws_its_assets_from_the_feature(test_client):
    body = test_client.get("/explore").data.decode()

    assert "/explore/vendor/orcid/orcid-id.svg" in body
    assert "media/logos/orcid.svg" not in body
    assert test_client.get("/explore/vendor/orcid/orcid-id.svg").status_code == 200
    assert test_client.get("/explore/css/explore.css").status_code == 200


EXPLORE_MORE = '<a href="/explore" class="btn btn-primary datasets-home-explore">'


@pytest.fixture
def spanish(test_client, monkeypatch):
    """The test client, reading the pages in Spanish."""
    app = test_client.application
    supported = list(app.config.get("BABEL_SUPPORTED_LOCALES") or ["en"])
    monkeypatch.setitem(app.config, "BABEL_SUPPORTED_LOCALES", [*supported, "es"])
    with test_client.session_transaction() as session:
        session["locale"] = "es"
    return test_client


def test_home_offers_explore_more_datasets(test_client, make_user, make_dataset):
    # The link sits in dataset's top datasets section, which the home page
    # draws once there is a published dataset.
    with test_client.application.app_context():
        make_dataset(make_user())

    body = test_client.get("/").data.decode()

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
