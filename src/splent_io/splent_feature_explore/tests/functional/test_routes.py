"""The explore page, the header box's /search and /api/v1/search, over the
public sources the features register.

Most tests search ``notes_hub`` (conftest.py), a hub of notes and photos
with a facet of every kind: explore names no kind of material, so it must
search that hub as it searches a hub of datasets. The few that need the
product's own sources make their data in fixtures. The search browses in
memory, as on a hub without a search node.
"""

import re
from datetime import datetime
from unittest.mock import patch

import pytest
from splent_framework.hooks.template_hooks import get_template_hooks
from splent_framework.urls import has_endpoint

from splent_io.splent_feature_explore.services import ExploreService


def _fieldset(body, key):
    """The control the page draws for the facet ``key``."""
    match = re.search(
        rf'<fieldset[^>]*data-facet="{key}"[^>]*>(.*?)</fieldset>', body, re.S
    )
    assert match, f"the page has no control for {key}"
    return match.group(0)


def _values(fieldset):
    """(value, label, count) of each value a list of the page offers."""
    return re.findall(
        r'value="([^"]*)"[^>]*>\s*<label[^>]*>\s*<span>([^<]*)</span>'
        r"<span[^>]*data-count>([^<]*)</span>",
        fieldset,
    )


# ── The page ─────────────────────────────────────────────────────────────────


def test_the_page_draws_the_facets_under_the_heading_of_their_group(
    test_client, notes_hub
):
    """Each group folds under its heading, the groups in the order of their
    first facet, so a facet of a group placed after another group still
    joins its own; the facets with no group gather under one of their own.
    The first group opens, the others wait folded."""
    body = test_client.get("/explore").get_data(as_text=True)
    filters = body[body.index('id="filters-title"') : body.index('id="clear-filters"')]
    headings = re.findall(
        r'<summary class="explore-group-title">([^<]*)</summary>', filters
    )
    order = [
        filters.index(mark)
        for mark in (
            'data-facet="written"',
            ">About the notes</summary>",
            'data-facet="topic"',
            'data-facet="pages"',
            'data-facet="reviewed"',
            ">Reach</summary>",
            'data-facet="views"',
        )
    ]
    opened = re.findall(r'<details class="explore-group"( open)?', filters)

    assert headings == ["More filters", "About the notes", "Reach"]
    assert order == sorted(order)
    assert opened == [" open", "", ""]


def test_a_facet_with_nothing_to_offer_hides_and_a_choice_opens_its_group(
    test_client, notes_hub
):
    """Looking in the photos, the notes' facets have nothing to offer and
    hide; a choice made opens the group it belongs to."""
    photos = test_client.get("/explore?type=photos").get_data(as_text=True)
    topic = re.search(r'<fieldset[^>]*data-facet="topic"[^>]*>', photos).group(0)
    assert " hidden" in topic

    chosen = test_client.get("/explore?views_min=1").get_data(as_text=True)
    reach = re.search(
        r'<details class="explore-group"[^>]*>\s*<summary[^>]*>Reach<', chosen
    )
    assert reach and " open" in reach.group(0)


def test_each_facet_is_drawn_by_its_kind_with_what_each_choice_leaves(
    test_client, notes_hub
):
    body = test_client.get("/explore").get_data(as_text=True)

    topic = _fieldset(body, "topic")
    assert 'data-facet-kind="terms"' in topic
    assert _values(topic) == [("food", "Food", "2"), ("systems", "Systems", "1")]
    assert 'name="topic"' in topic and 'type="checkbox"' in topic

    pages = _fieldset(body, "pages")
    assert re.search(r'name="pages_min"[^>]*placeholder="3"', pages, re.S)
    assert re.search(r'name="pages_max"[^>]*placeholder="40"', pages, re.S)

    reviewed = _fieldset(body, "reviewed")
    assert re.search(r'name="reviewed" value="true"', reviewed)
    assert re.search(r"Only reviewed notes</span><span[^>]*data-count>2<", reviewed)

    # A date by its years, newest first, among every source's documents.
    assert _values(_fieldset(body, "written")) == [
        ("2024", "2024", "2"),
        ("2023", "2023", "1"),
        ("2022", "2022", "1"),
    ]
    # Orders of magnitude, smallest first.
    assert [value for value, _, _ in _values(_fieldset(body, "views"))] == [
        "10",
        "100",
        "1k",
    ]


def test_the_page_draws_the_card_of_each_public_source(test_client, notes_hub):
    """Each source's own Mustache template, from the feature that owns it,
    and a button per public source with how many results it has."""
    body = test_client.get("/explore").get_data(as_text=True)
    cards = dict(
        re.findall(
            r'<script id="card-(\w+)" type="x-tmpl-mustache">(.*?)</script>',
            body,
            re.S,
        )
    )

    assert set(cards) == {"notes"}  # photos have no card, drafts are not public
    assert '<article class="note">[[title]] Note</article>' in cards["notes"]
    assert re.search(r'data-source-count="notes">3<', body)
    assert re.search(r'data-source-count="photos">1<', body)
    assert 'id="type-drafts"' not in body


def test_the_product_page_has_the_card_of_each_of_its_sources(test_client, in_memory):
    from splent_framework.search.search_registry import get_search_sources

    body = test_client.get("/explore").get_data(as_text=True)
    expected = {
        source["key"]
        for source in get_search_sources()
        if source["public"] and source["card"]
    }

    assert expected
    for key in expected:
        assert f'<script id="card-{key}" type="x-tmpl-mustache">' in body
    assert "explore.bundle.js" in body


def test_the_page_opens_on_the_search_its_address_asks(test_client, notes_hub):
    # UXA-19: a search reloaded, gone back to or shared is the same search.
    body = test_client.get(
        "/explore?q=pizza&topic=food&reviewed=true&pages_min=2"
        "&written=2024&sorting=oldest&type=notes"
    ).get_data(as_text=True)

    assert re.search(r'<input id="search-query" name="q"[^>]*value="pizza"', body)
    assert re.search(r'name="topic" value="food" checked', body)
    assert not re.search(r'name="topic" value="systems" checked', body)
    assert re.search(r'name="reviewed" value="true" checked', body)
    assert re.search(r'name="written" value="2024" checked', body)
    assert re.search(r'name="pages_min"[^>]*\n?\s*value="2"', body)
    assert '<option value="oldest" selected>' in body
    assert re.search(r'id="type-notes" value="notes" checked', body)
    assert 'action="/explore" method="get"' in body


def test_a_choice_the_words_leave_out_can_still_be_undone(test_client, notes_hub):
    """The words find no food note, yet the chosen value is still drawn,
    checked, so the reader can take it back."""
    body = test_client.get("/explore?q=kernel&topic=food").get_data(as_text=True)

    assert re.search(r'name="topic" value="food" checked', body)


def test_every_control_of_the_search_has_its_label(test_client, notes_hub):
    # UXA-18: a label for each field, and the field's name as the API's.
    body = test_client.get("/explore").get_data(as_text=True)
    start = body.index('id="explore-form"')
    form = body[start : body.index("</form>", start)]
    fields = re.findall(r'<(?:input|select)\b[^>]*\bid="([^"]+)"[^>]*>', form)

    assert "search-query" in fields and "facet-pages-min" in fields
    for field in fields:
        assert f'for="{field}"' in form, field
    for tag in re.findall(r"<(?:input|select)\b[^>]*>", form):
        assert ' name="' in tag, tag


def test_the_page_offers_the_registered_orders_best_match_first(test_client, notes_hub):
    body = test_client.get("/explore").get_data(as_text=True)
    start = body.index('id="filter-sorting"')
    select = body[start : body.index("</select>", start)]
    offered = re.findall(r'<option value="(\w+)"', select)

    assert offered == ["relevance", "newest", "oldest", "longest"]
    # Without words every result scores the same: the newest first.
    assert '<option value="newest" selected>' in select


def test_a_search_out_of_the_schema_still_opens_the_page(test_client, notes_hub):
    response = test_client.get("/explore?size=500&pages_min=x")

    assert response.status_code == 200
    assert 'id="explore-form"' in response.get_data(as_text=True)


def test_explore_answers_get_only(test_client):
    assert test_client.post("/explore").status_code == 405


@pytest.fixture
def no_search_feature(test_app, monkeypatch):
    """The product without the search feature's service."""
    services = dict(getattr(test_app, "splent_services", {}))
    services.pop("SearchService", None)
    monkeypatch.setattr(test_app, "splent_services", services)


def test_without_a_search_feature_the_page_still_draws(
    test_client, notes_hub, no_search_feature, make_user, login
):
    with test_client.application.app_context():
        make_user(role="admin")
    login()

    assert test_client.get("/explore").status_code == 200
    box = test_client.get("/search?q=pizza")
    assert box.status_code == 500
    assert box.get_json() == {"error": "This product has no search feature."}
    assert test_client.post("/explore/admin/reindex").status_code == 404


# ── The header box's /search ────────────────────────────────────────────────


def test_the_header_box_gets_the_first_results_and_their_total(test_client, notes_hub):
    """{results, total}, the shape DC-1 names, the best match first, each
    result as its source presents it, with its type and id."""
    answer = test_client.get("/search?q=pizza").get_json()

    assert set(answer) == {"results", "total"}
    assert answer["total"] == 3
    assert [(r["type"], r["id"]) for r in answer["results"]][:1] == [
        ("notes", "note-1")
    ]
    assert {r["type"] for r in answer["results"]} == {"notes", "photos"}
    notes = [r for r in answer["results"] if r["type"] == "notes"]
    assert all(r["shown_by"] == "notes" for r in notes)


def test_the_header_box_reports_a_failure(test_client):
    with patch.object(ExploreService, "suggestions", side_effect=RuntimeError("down")):
        response = test_client.get("/search?q=pizza")

    assert response.status_code == 500
    assert response.get_json() == {"error": "down"}


# ── /api/v1/search ──────────────────────────────────────────────────────────


def test_the_api_answers_schema_version_1_with_every_facets_counts(
    test_client, notes_hub
):
    answer = test_client.get("/api/v1/search?q=pizza").get_json()

    assert set(answer) == {
        "schema_version",
        "results",
        "total",
        "page",
        "size",
        "facets",
        "next",
    }
    assert (answer["schema_version"], answer["total"]) == (1, 3)
    assert (answer["page"], answer["size"], answer["next"]) == (1, 10, None)
    facets = answer["facets"]
    # How many results each source has, then each facet by its key.
    assert facets["type"] == {"notes": 2, "photos": 1}
    assert facets["topic"] == [{"value": "food", "label": "Food", "count": 2}]
    assert facets["pages"] == {"min": 3, "max": 7}
    assert facets["reviewed"] == [{"value": True, "label": True, "count": 2}]
    assert [item["value"] for item in facets["written"]] == ["2024", "2022"]
    for result in answer["results"]:
        assert result["type"] in ("notes", "photos") and result["id"]


def test_the_api_narrows_by_each_kind_of_facet(test_client, notes_hub):
    def ids(query):
        answer = test_client.get(f"/api/v1/search?{query}").get_json()
        return sorted(result["id"] for result in answer["results"])

    assert ids("topic=food") == ["note-1", "note-3"]
    assert ids("topic=food,systems") == ["note-1", "note-2", "note-3"]
    assert ids("pages_min=5") == ["note-2", "note-3"]
    assert ids("pages_min=5&pages_max=10") == ["note-3"]
    assert ids("views=1k") == ["note-1"]
    assert ids("reviewed=false") == ["note-2"]
    assert ids("written=2024") == ["note-1", "photo-1"]
    assert ids("written_from=2023-01-01&written_to=2024-03-31") == [
        "note-1",
        "note-2",
    ]
    assert ids("type=photos") == ["photo-1"]


def test_a_source_counts_what_the_choices_leave_of_it(test_client, notes_hub):
    """The counts of each source follow the facets chosen, whichever source
    is looked in, so the reader sees where the other results are."""
    answer = test_client.get("/api/v1/search?written=2024&type=photos").get_json()

    assert [result["id"] for result in answer["results"]] == ["photo-1"]
    assert answer["facets"]["type"] == {"notes": 1, "photos": 1}


def test_the_api_orders_as_asked(test_client, notes_hub):
    def order(query):
        answer = test_client.get(f"/api/v1/search?{query}").get_json()
        return [result["id"] for result in answer["results"]]

    assert order("") == ["photo-1", "note-1", "note-2", "note-3"]
    assert order("sorting=oldest") == ["note-3", "note-2", "note-1", "photo-1"]
    # A document without the field goes last.
    assert order("sorting=longest") == ["note-2", "note-3", "note-1", "photo-1"]


def test_the_api_pages_and_follows_next(test_client, notes_hub):
    first = test_client.get("/api/v1/search?size=3").get_json()
    second = test_client.get(
        f"/api/v1/search?size=3&search_after={first['next']}"
    ).get_json()
    by_page = test_client.get("/api/v1/search?size=3&page=2").get_json()

    assert [r["id"] for r in first["results"]] == ["photo-1", "note-1", "note-2"]
    assert [r["id"] for r in second["results"]] == ["note-3"]
    assert second["next"] is None and first["total"] == second["total"] == 4
    assert by_page["results"] == second["results"] and by_page["page"] == 2


def test_the_api_refuses_a_request_out_of_its_schema(test_client, notes_hub):
    """DC-3: a 400 in JSON that names each parameter, and the search is never
    asked."""
    with patch.object(ExploreService, "browse") as browse:
        response = test_client.get(
            "/api/v1/search?size=500&pages_max=x&written_to=soon&type=drafts"
        )

    assert response.status_code == 400
    body = response.get_json()
    assert body["error"] == "invalid_request"
    assert set(body["fields"]) == {"size", "pages_max", "written_to", "type"}
    browse.assert_not_called()


def test_the_api_answers_get_only(test_client):
    assert test_client.post("/api/v1/search").status_code == 405


def test_the_products_sources_answer_with_the_parameters_of_before(
    test_client, in_memory, make_user, make_dataset
):
    """The hub's datasets, found by their words: the drafts are no source's,
    and API v1's year and only_with_authors still narrow them."""
    with test_client.application.app_context():
        user = make_user()
        found = make_dataset(user, title="Pizza models", authors=["Ada Lovelace"])
        make_dataset(user, doi="10.1234/other", title="Pizza without authors")
        make_dataset(user, doi=None, title="Pizza draft")
        found_id = found.id
    year = datetime.now().year

    def titles(query):
        answer = test_client.get(f"/api/v1/search?{query}").get_json()
        return sorted(result["title"] for result in answer["results"])

    assert titles("q=pizza") == ["Pizza models", "Pizza without authors"]
    assert titles(f"q=pizza&year={year}&only_with_authors=true") == ["Pizza models"]
    assert titles("q=pizza&year=2017") == []
    (result,) = test_client.get("/search?q=pizza+models").get_json()["results"][:1]
    assert (result["type"], result["id"]) == ("dataset", found_id)
    assert result["url"].startswith("http")


# ── The header search box and the home page ──────────────────────────────────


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


def test_explore_serves_its_own_stylesheet(test_client):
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

    body = home.get("/").get_data(as_text=True)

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

    body = spanish.get("/").get_data(as_text=True)

    assert EXPLORE_MORE in body
    assert "Explorar más datasets" in body


# ── The search on the admin panel (UXA-25) ──────────────────────────────────


def _card(test_client, user):
    from flask_login import login_user

    from splent_io.splent_feature_explore.hooks import search_index_card

    with test_client.application.test_request_context("/admin"):
        login_user(user)
        return str(search_index_card())


def test_the_panel_card_says_what_the_search_holds_of_each_source(
    test_client, notes_hub, make_user
):
    from splent_io.splent_feature_explore.hooks import search_index_card

    with test_client.application.app_context():
        card = _card(test_client, make_user(role="admin"))

    assert search_index_card in get_template_hooks("admin.dashboard.cards")
    assert re.search(r"Notes <strong>3</strong>", card)
    assert re.search(r"Photos <strong>1</strong>", card)
    assert "Drafts" not in card
    assert "There is no search engine, so the search reads the hub itself." in card
    assert 'action="/explore/admin/reindex"' in card


def test_the_panel_card_says_when_the_search_does_not_answer(
    test_client, notes_hub, make_user
):
    with (
        test_client.application.app_context(),
        patch.object(ExploreService, "index_counts", side_effect=RuntimeError),
    ):
        card = _card(test_client, make_user(role="admin"))

    assert "The search does not answer." in card
    assert 'action="/explore/admin/reindex"' in card


def test_only_an_administrator_sees_the_card_or_reindexes(
    test_client, notes_hub, make_user, login
):
    with test_client.application.app_context():
        card = _card(test_client, make_user())
    login()

    assert card == ""
    assert test_client.post("/explore/admin/reindex").status_code == 403


def test_an_administrator_builds_the_search_again(
    test_client, notes_hub, make_user, login
):
    with test_client.application.app_context():
        make_user(role="admin")
    login()

    response = test_client.post("/explore/admin/reindex")

    # Back to the panel, or to the search in a product without one.
    home = "/admin" if has_endpoint("admin.dashboard") else "/explore"
    assert response.status_code == 302
    assert home in response.headers["Location"]
    with test_client.session_transaction() as session:
        flashes = session.get("_flashes", [])
    assert ["success", "The search holds 4 documents again."] in map(list, flashes)
