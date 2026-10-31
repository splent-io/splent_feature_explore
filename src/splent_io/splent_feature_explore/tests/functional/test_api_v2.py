"""API v2's search (api_v2.py), over notes_hub (conftest.py), a hub that is
no hub of datasets: the page, its cursor and its limit, the facets, the
errors as problem+json, and the results of a source a feature presents."""

import pytest

from splent_io.splent_feature_explore import api_v2

PROBLEM = "application/problem+json"


@pytest.fixture
def own_presenters(monkeypatch):
    monkeypatch.setattr(api_v2, "_presenters", {})
    return api_v2


def test_a_search_is_a_page_with_its_facets(test_client, notes_hub, own_presenters):
    response = test_client.get("/api/v2/search?q=pizza")

    assert response.status_code == 200
    body = response.get_json()
    assert set(body) == {"data", "page", "links", "facets"}
    assert body["page"] == {"limit": 20, "total": 3}
    assert body["facets"]["type"] == {"notes": 2, "photos": 1}
    assert {result["type"] for result in body["data"]} == {"notes", "photos"}
    assert all("score" in result and "id" in result for result in body["data"])
    assert "content" not in body["data"][0]
    assert response.headers["ETag"]


def test_the_cursor_walks_every_result_once(test_client, notes_hub, own_presenters):
    seen, url = [], "/api/v2/search?q=pizza&limit=1"
    while url:
        body = test_client.get(url).get_json()
        seen.extend(result["id"] for result in body["data"])
        url = body["links"].get("next")

    assert sorted(seen) == ["note-1", "note-3", "photo-1"]


def test_a_page_longer_than_the_engine_gives_asks_it_again(
    test_client, notes_hub, own_presenters
):
    notes_hub.notes = [
        {"id": f"note-{n}", "title": f"Note {n}", "written": "2024-01-01"}
        for n in range(70)
    ]

    body = test_client.get("/api/v2/search?type=notes&limit=60").get_json()
    rest = test_client.get(body["links"]["next"]).get_json()

    assert len(body["data"]) == 60
    assert len(rest["data"]) == 10
    assert not {r["id"] for r in body["data"]} & {r["id"] for r in rest["data"]}


def test_what_does_not_fit_is_a_problem_naming_it(test_client, notes_hub):
    for query, name, code in (
        ("limit=0", "limit", "invalid_parameter"),
        ("limit=101", "limit", "invalid_parameter"),
        ("cursor=@@", "cursor", "invalid_cursor"),
        ("pages_min=many", "pages_min", "invalid_parameter"),
        ("sort=loudest", "sort", "invalid_parameter"),
    ):
        response = test_client.get(f"/api/v2/search?{query}")
        assert response.status_code == 400, query
        assert response.mimetype == PROBLEM
        body = response.get_json()
        assert body["code"] == code, query
        assert name in body["errors"], query


def test_a_source_a_feature_presents_shows_as_it_says(
    test_client, notes_hub, own_presenters
):
    own_presenters.register_api_presenter(
        "notes",
        lambda documents: [
            None if d["id"] == "note-3" else {"id": d["id"].upper(), "kind": "note"}
            for d in documents
        ],
    )

    body = test_client.get("/api/v2/search?q=pizza").get_json()

    notes = [r for r in body["data"] if r["type"] == "notes"]
    assert notes == [
        {"type": "notes", "score": notes[0]["score"], "id": "NOTE-1", "kind": "note"}
    ]
