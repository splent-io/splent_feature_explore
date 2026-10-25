import os
from contextlib import contextmanager

import pytest

from splent_framework.fixtures.fixtures import *  # noqa: F401,F403

PASSWORD = "secret-123456"


@pytest.fixture
def storage(tmp_path, monkeypatch):
    """Point the hub's storage (PROTECTED_UPLOADS_DIR) and the temp folders
    (UPLOADS_DIR) at tmp_path."""
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.setenv("PROTECTED_UPLOADS_DIR", str(tmp_path / "protected"))
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path / "uploads"))
    return tmp_path


@pytest.fixture
def make_user():
    from splent_io.splent_feature_auth.repositories import UserRepository

    def _make(email="ada@example.com"):
        return UserRepository().create(email=email, password=PASSWORD, active=True)

    return _make


@pytest.fixture
def make_dataset():
    from splent_io.splent_feature_dataset.models import (
        DataSet,
        DSMetaData,
        PublicationType,
    )
    from splent_framework.db import db

    def _make(user, doi="10.1234/test1", title="Test dataset"):
        meta = DSMetaData(
            title=title,
            description="d",
            publication_type=PublicationType.BOOK,
            dataset_doi=doi,
        )
        db.session.add(meta)
        db.session.flush()
        dataset = DataSet(user_id=user.id, ds_meta_data_id=meta.id)
        db.session.add(dataset)
        db.session.commit()
        return dataset

    return _make


@pytest.fixture
def make_hubfile(storage):
    """Write a UVL file into the dataset's storage and register it."""
    from splent_framework.db import db

    from splent_io.splent_feature_hubfile.services import HubfileService

    def _make(dataset, name="model.uvl", content="features\n    Root\n", directory=""):
        from splent_io.splent_feature_hubfile.storage import dataset_dir

        folder = os.path.join(
            dataset_dir(dataset.user_id, dataset.id),
            "uvl",
            *([directory] if directory else []),
        )
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, "w") as f:
            f.write(content)
        hubfile = HubfileService().create_from_file(
            dataset.id, path, directory_path=directory
        )
        db.session.commit()
        return hubfile

    return _make


@pytest.fixture
def login(test_client):
    def _login(email="ada@example.com"):
        test_client.post("/login", data={"email": email, "password": PASSWORD})

    return _login


class FakeIndices:
    def __init__(self, engine):
        self.engine = engine

    def exists(self, index):
        return index in self.engine.indices

    def create(self, index, **body):
        self.engine.indices[index] = body

    def put_mapping(self, index, properties):
        self.engine.indices.setdefault(index, {}).setdefault("mappings", {})
        self.engine.mappings_put.append(properties)


class FakeClient:
    """The few calls explore makes on the client itself: the index's
    settings and mapping, and the search with its aggregations."""

    def __init__(self, engine):
        self.engine = engine
        self.indices = FakeIndices(engine)

    def search(self, index, body, ignore_unavailable=False):
        engine = self.engine
        engine.queries.append(body)
        if engine.missing_index:
            # What Elasticsearch answers for an index nothing has created:
            # a 404, or no hit and no aggregation when it may ignore it.
            if not ignore_unavailable:
                raise RuntimeError(f"index_not_found_exception: {index}")
            return {"hits": {"hits": [], "total": {"value": 0, "relation": "eq"}}}
        hits = [
            {"_source": dict(h), "sort": [h.get("doc_key", f"doc-{i}")]}
            for i, h in enumerate(engine.hits)
        ]
        return {
            "hits": {"hits": hits, "total": {"value": engine.total, "relation": "eq"}},
            "aggregations": engine.aggregations,
        }


class FakeEngine:
    """Stands in for splent_feature_elasticsearch's service: records what is
    indexed and searched, answers searches with canned hits."""

    def __init__(self, hits=None, total=None, aggregations=None, missing_index=False):
        self.missing_index = missing_index
        self.documents = {}
        self.queries = []
        self.deleted = []
        self.deleted_by_query = []
        self.indices = {}
        self.mappings_put = []
        self.hits = hits or []
        self.total = len(self.hits) if total is None else total
        self.aggregations = aggregations or {}

    def index_name(self, name):
        return f"test_{name}"

    def _client(self):
        return FakeClient(self)

    @contextmanager
    def _translated_errors(self):
        yield

    def index_document(self, index, id, body):
        self.documents[id] = body

    def bulk_index(self, index, documents, batch_size=500):
        indexed = 0
        for document in documents:
            self.documents[document["id"]] = document["body"]
            indexed += 1
        return {"indexed": indexed, "failed": 0, "errors": []}

    def delete_by_query(self, index, query, refresh=True):
        """Drops what a bool of term/terms clauses on dataset_id and
        lineage_id matches, as Elasticsearch would."""
        self.deleted_by_query.append(query)
        clauses = query.get("bool", {}).get("should", [query])
        gone = [
            key
            for key, body in self.documents.items()
            if any(_matches(clause, body) for clause in clauses)
        ]
        for key in gone:
            del self.documents[key]
        return len(gone)

    def delete_document(self, index, id):
        self.deleted.append(id)

    def delete_index(self, name):
        self.indices.pop(self.index_name(name), None)
        return True

    def refresh_index(self, name):
        return True


def _matches(clause, body):
    for kind, condition in clause.items():
        ((field, wanted),) = condition.items()
        values = wanted if kind == "terms" else [wanted]
        if body.get(field) in values:
            return True
    return False


@pytest.fixture
def fake_engine():
    return FakeEngine()


@pytest.fixture
def with_index(monkeypatch, fake_engine):
    """The product's Elasticsearch, whether the app has the feature or not:
    the fake engine stands in for it wherever the search asks for it."""
    monkeypatch.setattr(
        "splent_io.splent_feature_explore.services.search_engine",
        lambda: fake_engine,
    )
    return fake_engine


@pytest.fixture
def without_index(monkeypatch):
    """A product with no Elasticsearch, or with ELASTICSEARCH_ENABLED =
    false, whatever the app has: the search asks the database."""
    monkeypatch.setattr(
        "splent_io.splent_feature_explore.services.search_engine", lambda: None
    )


@pytest.fixture
def isolated_facets(monkeypatch):
    """A facet registry of the test's own: the facets and the orders the
    product's features registered (uvl, factlabel, rating) are left out,
    explore's own orders stay, and what the test registers goes with it."""
    from splent_io.splent_feature_explore import facets

    monkeypatch.setattr(facets, "_facets", {})
    monkeypatch.setattr(
        facets,
        "_sorts",
        {key: sort for key, sort in facets._sorts.items() if key in OWN_SORTS},
    )
    return facets


#: explore's own orders.
OWN_SORTS = ("relevance", "newest", "oldest")


@pytest.fixture
def publish_version():
    """A new version of a published dataset, published: what dataset's
    lineage does once the version draft is published, without its provider."""
    from splent_framework.db import db
    from splent_io.splent_feature_dataset.models import DataSet, DSMetaData

    def _publish(dataset, doi, title=None):
        meta = DSMetaData(
            title=title or dataset.ds_meta_data.title,
            description=dataset.ds_meta_data.description,
            publication_type=dataset.ds_meta_data.publication_type,
            dataset_doi=doi,
        )
        db.session.add(meta)
        db.session.flush()
        version = DataSet(
            user_id=dataset.user_id,
            ds_meta_data_id=meta.id,
            dataset_origin_id=dataset.id,
            dataset_version=(dataset.dataset_version or 1) + 1,
        )
        db.session.add(version)
        db.session.commit()
        return version

    return _publish
