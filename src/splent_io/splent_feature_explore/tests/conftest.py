from types import SimpleNamespace

import pytest

from splent_framework.fixtures.fixtures import *  # noqa: F401,F403

PASSWORD = "secret-123456"


@pytest.fixture
def make_user():
    from splent_io.splent_feature_auth.repositories import UserRepository

    def _make(email="ada@example.com", role=None):
        from splent_framework.db import db

        user = UserRepository().create(email=email, password=PASSWORD, active=True)
        if role:
            user.role = role
            db.session.commit()
        return user

    return _make


@pytest.fixture
def make_dataset():
    """A published dataset of the hub (a DOI makes it one), with its authors:
    what the product's own sources put in the search. Explore's tests name
    no dataset code but here, where the data is made."""
    from splent_framework.db import db
    from splent_io.splent_feature_dataset.models import (
        Author,
        DataSet,
        DSMetaData,
        PublicationType,
    )

    def _make(
        user,
        doi="10.1234/test1",
        title="Test dataset",
        description="d",
        tags=None,
        authors=(),
    ):
        meta = DSMetaData(
            title=title,
            description=description,
            publication_type=PublicationType.BOOK,
            dataset_doi=doi,
            tags=tags,
        )
        db.session.add(meta)
        db.session.flush()
        for name in authors:
            db.session.add(
                Author(name=name, affiliation="Lab", ds_meta_data_id=meta.id)
            )
        dataset = DataSet(user_id=user.id, ds_meta_data_id=meta.id)
        db.session.add(dataset)
        db.session.commit()
        return dataset

    return _make


@pytest.fixture
def login(test_client):
    def _login(email="ada@example.com"):
        test_client.post("/login", data={"email": email, "password": PASSWORD})

    return _login


# ── The search ───────────────────────────────────────────────────────────────


@pytest.fixture
def in_memory(test_app, monkeypatch):
    """The search feature browses the sources in memory, whether the product
    runs a search node or not: what a light hub does, and the same answers
    an engine gives. What memory kept of another test is forgotten."""
    from splent_io.splent_feature_search import memory
    from splent_io.splent_feature_search.services import SearchService

    monkeypatch.setattr(SearchService, "engine", lambda self: None)
    memory.forget()
    yield
    memory.forget()


@pytest.fixture
def isolated_search(monkeypatch):
    """A search registry of the test's own: no source, field, facet or order
    of the product's features, and what the test registers goes with it."""
    from splent_framework.search import schema, search_registry

    monkeypatch.setattr(search_registry, "_sources", {})
    monkeypatch.setattr(search_registry, "_contributions", {})
    monkeypatch.setattr(schema, "_facets", {})
    monkeypatch.setattr(schema, "_sorts", {})
    return search_registry


#: The cards of the hub of notes, as a feature would ship them.
CARDS = {
    "tests/note_card.html": '<article class="note">[[title]] {{ _("Note") }}</article>',
}


@pytest.fixture
def notes_hub(test_app, monkeypatch, isolated_search, in_memory):
    """A hub that is no hub of datasets: notes and photos, each a public
    source, a facet of every kind and three orders. Explore must search it
    as it searches the datasets, knowing nothing of either. ``notes`` and
    ``photos`` are the items each source has, which a test may change."""
    from jinja2 import ChoiceLoader, DictLoader
    from splent_framework.search import (
        BOOLEAN_FACET,
        DATE_FACET,
        LOG_RANGE,
        RANGE,
        TERMS,
        boolean,
        date,
        integer,
        keyword,
        register_search_facet,
        register_search_sort,
        register_search_source,
        text,
    )

    monkeypatch.setattr(
        test_app.jinja_env,
        "loader",
        ChoiceLoader([DictLoader(CARDS), test_app.jinja_env.loader]),
    )
    hub = SimpleNamespace(
        notes=[
            {
                "id": "note-1",
                "title": "Pizza dough",
                "topic": "food",
                "pages": 3,
                "views": 1500,
                "reviewed": True,
                "written": "2024-03-01",
            },
            {
                "id": "note-2",
                "title": "Linux kernel",
                "topic": "systems",
                "pages": 40,
                "views": 20,
                "reviewed": False,
                "written": "2023-05-01",
            },
            {
                "id": "note-3",
                "title": "Pizza oven",
                "topic": "food",
                "pages": 7,
                "views": 300,
                "reviewed": True,
                "written": "2022-01-10",
            },
        ],
        photos=[
            {"id": "photo-1", "title": "Pizza at night", "written": "2024-06-01"},
        ],
    )
    register_search_source(
        "notes",
        "Notes",
        fetch=None,
        resolve=lambda doc_id, user: None,
        items=lambda: hub.notes,
        document=dict,
        fields={
            "title": text(suggest=True),
            "topic": keyword(),
            "pages": integer(),
            "views": integer(),
            "reviewed": boolean(),
            "written": date(),
        },
        public=True,
        # What a page shows of a note: the source decides, explore asks.
        present=lambda found: {**found, "shown_by": "notes"},
        card="tests/note_card.html",
        order=10,
    )
    register_search_source(
        "photos",
        "Photos",
        fetch=None,
        resolve=lambda doc_id, user: None,
        items=lambda: hub.photos,
        document=dict,
        fields={"title": text(suggest=True), "written": date()},
        public=True,
        order=20,
    )
    # A source of the catalog's search, not public: explore never looks in it.
    register_search_source(
        "drafts",
        "Drafts",
        fetch=lambda: [{"id": "d-1", "title": "Pizza draft"}],
        resolve=lambda doc_id, user: None,
    )
    register_search_facet(
        "written", "Written", field="written", kind=DATE_FACET, order=5
    )
    register_search_facet(
        "topic",
        "Topic",
        field="topic",
        kind=TERMS,
        sources=("notes",),
        group="About the notes",
        order=10,
        labels={"food": "Food", "systems": "Systems"},
    )
    register_search_facet(
        "pages",
        "Pages",
        field="pages",
        kind=RANGE,
        sources=("notes",),
        group="About the notes",
        order=20,
    )
    register_search_facet(
        "views",
        "Views",
        field="views",
        kind=LOG_RANGE,
        sources=("notes",),
        group="Reach",
        order=30,
    )
    register_search_facet(
        "reviewed",
        "Only reviewed notes",
        field="reviewed",
        kind=BOOLEAN_FACET,
        sources=("notes",),
        group="About the notes",
        order=40,
    )
    register_search_sort("newest", "Newest first", ("written", "desc"), order=10)
    register_search_sort("oldest", "Oldest first", ("written", "asc"), order=20)
    register_search_sort("longest", "Longest first", ("pages", "desc"), order=30)
    return hub
