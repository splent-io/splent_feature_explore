"""What the hub puts in its index, built from a real database (fake engine)."""

from unittest.mock import patch

import pytest
from splent_framework.db import db

from splent_io.splent_feature_explore.services import SearchService


def test_index_dataset_document(
    clean_database, storage, make_user, make_dataset, make_hubfile, fake_engine
):
    user = make_user()
    dataset = make_dataset(user)
    with patch("splent_io.splent_feature_hubfile.tasks.run_task"):
        make_hubfile(dataset, name="a.uvl")

    SearchService(engine=fake_engine).index_dataset(dataset)

    doc = fake_engine.documents[f"dataset-{dataset.id}"]
    assert doc["type"] == "dataset"
    assert doc["title"] == "Test dataset"
    assert doc["dataset_doi"] == doc["doi"] == doc["pid"] == "10.1234/test1"
    assert (doc["pid_scheme"], doc["identifier_label"]) == ("doi", "DOI")
    assert doc["files_count"] == 1
    assert doc["landing_path"].rstrip("/") == "/doi/10.1234/test1"
    # Its absolute address is the answer's, at the host it is asked at.
    assert "url" not in doc
    assert doc["size_bytes"] == doc["total_size_in_bytes"] > 0
    assert doc["published_at"]
    assert (doc["lineage_id"], doc["version"], doc["versions_count"]) == (
        dataset.id,
        1,
        1,
    )


def test_a_description_is_indexed_as_its_words_and_drawn_as_its_markup(
    clean_database, make_user, make_dataset, fake_engine
):
    """The search matches the words of a description, Markdown or the HTML
    inherited from uvlhub 2.12, and the page draws the markup dataset
    renders (D21)."""
    dataset = make_dataset(make_user())
    meta = dataset.ds_meta_data
    if not hasattr(meta, "description_format"):
        pytest.skip("this dataset (0.12.0 or older) stores HTML only")
    meta.description = "Feature **models** of _pizzas_\n\n- one"
    meta.description_format = "markdown"
    db.session.commit()

    SearchService(engine=fake_engine).index_dataset(dataset)

    doc = fake_engine.documents[f"dataset-{dataset.id}"]
    assert "Feature models of pizzas one" in doc["content"]
    assert "**" not in doc["content"]
    assert doc["description"].startswith(
        "<p>Feature <strong>models</strong> of <em>pizzas</em></p>"
    )

    meta.description = "<p>Inherited <b>HTML</b></p><p>words</p>"
    meta.description_format = "html_legacy"
    db.session.commit()
    SearchService(engine=fake_engine).index_dataset(dataset)

    doc = fake_engine.documents[f"dataset-{dataset.id}"]
    assert "Inherited HTML words" in doc["content"]
    assert doc["description"] == "<p>Inherited <b>HTML</b></p><p>words</p>"


def test_the_facets_add_their_values_to_each_document(
    clean_database,
    storage,
    make_user,
    make_dataset,
    make_hubfile,
    fake_engine,
    isolated_facets,
):
    """What the features that know the files register (facets.py): a value
    on the document of a dataset, of a file or of both, and its field in the
    index."""
    isolated_facets.register_facet(
        "files",
        "Number of files",
        field="number_of_files",
        dataset_value=lambda dataset: len(dataset.files()),
    )
    isolated_facets.register_facet(
        "size", None, field="bytes", hubfile_value=lambda hubfile: hubfile.size
    )
    dataset = make_dataset(make_user())
    with patch("splent_io.splent_feature_hubfile.tasks.run_task"):
        hubfile = make_hubfile(dataset, name="a.uvl")
    service = SearchService(engine=fake_engine)

    service.index_dataset(dataset)
    service.index_hubfile(hubfile)

    dataset_doc = fake_engine.documents[f"dataset-{dataset.id}"]
    hubfile_doc = fake_engine.documents[f"hubfile-{hubfile.id}"]
    assert dataset_doc["number_of_files"] == 1 and "bytes" not in dataset_doc
    assert hubfile_doc["bytes"] == hubfile.size and "number_of_files" not in hubfile_doc
    from splent_io.splent_feature_explore.services import index_body

    properties = index_body()["mappings"]["properties"]
    assert properties["number_of_files"] == properties["bytes"] == {"type": "integer"}


def test_without_rating_a_document_carries_no_votes(
    clean_database, make_user, make_dataset, fake_engine, isolated_facets
):
    """explore names no votes: they are the facets rating registers."""
    dataset = make_dataset(make_user())

    SearchService(engine=fake_engine).index_dataset(dataset)

    doc = fake_engine.documents[f"dataset-{dataset.id}"]
    assert not {"likes", "dislikes", "net_likes"} & set(doc)


def test_an_unpublished_dataset_and_its_files_are_not_indexed(
    clean_database, storage, make_user, make_dataset, make_hubfile, fake_engine
):
    dataset = make_dataset(make_user(), doi=None)
    with patch("splent_io.splent_feature_hubfile.tasks.run_task"):
        hubfile = make_hubfile(dataset)
    service = SearchService(engine=fake_engine)

    service.index_dataset(dataset)
    service.index_hubfile(hubfile)

    assert fake_engine.documents == {}


def test_index_hubfile_document(
    clean_database, storage, make_user, make_dataset, make_hubfile, fake_engine
):
    dataset = make_dataset(make_user())
    with patch("splent_io.splent_feature_hubfile.tasks.run_task"):
        hubfile = make_hubfile(dataset, name="pizza.uvl")

    SearchService(engine=fake_engine).index_hubfile(hubfile)

    doc = fake_engine.documents[f"hubfile-{hubfile.id}"]
    assert doc["type"] == "hubfile"
    assert doc["filename"] == "pizza.uvl"
    # The badge of the hit names the file's type, as the hub's registry does.
    assert doc["type_label"]
    assert doc["dataset_title"] == "Test dataset"
    assert doc["url"] == "/doi/10.1234/test1/files/pizza.uvl"
    assert doc["lineage_id"] == dataset.id and doc["size_bytes"] == hubfile.size
    assert (doc["doi"], doc["pid_scheme"]) == ("10.1234/test1", "doi")


def test_an_identifier_of_the_hubs_own_is_no_doi(
    clean_database, storage, make_user, make_dataset, make_hubfile, fake_engine
):
    """A dataset published on the hub (local_publication's) holds its
    identifier under pid, and nothing under doi, which only a DOI fills."""
    from splent_io.splent_feature_dataset.models import DatasetStatus

    dataset = make_dataset(make_user(), doi=None)
    with patch("splent_io.splent_feature_hubfile.tasks.run_task"):
        hubfile = make_hubfile(dataset, name="readings.csv")
    dataset.pid, dataset.pid_scheme = dataset.public_id, "local"
    dataset.status = DatasetStatus.PUBLISHED.value
    db.session.commit()
    service = SearchService(engine=fake_engine)

    service.index_dataset(dataset)
    service.index_hubfile(hubfile)

    doc = fake_engine.documents[f"dataset-{dataset.id}"]
    file_doc = fake_engine.documents[f"hubfile-{hubfile.id}"]
    for document in (doc, file_doc):
        assert document["doi"] is None
        assert (document["pid"], document["pid_scheme"]) == (dataset.public_id, "local")
        assert document["identifier_label"] == "ID"
    assert doc["dataset_doi"] is None
    assert doc["versions"][0]["pid"] == dataset.public_id


# ── One document per lineage (D15) ───────────────────────────────────────────


def test_a_lineage_is_one_document_at_its_newest_public_version(
    clean_database, make_user, make_dataset, publish_version, fake_engine
):
    first = make_dataset(make_user(), doi="10.1234/v1", title="Pizza v1")
    second = publish_version(first, "10.1234/v2", title="Pizza v2")

    SearchService(engine=fake_engine).index_lineage(first)

    assert list(fake_engine.documents) == [f"dataset-{first.id}"]
    doc = fake_engine.documents[f"dataset-{first.id}"]
    assert (doc["id"], doc["title"], doc["doi"]) == (
        second.id,
        "Pizza v2",
        "10.1234/v2",
    )
    assert (doc["lineage_id"], doc["version"], doc["versions_count"]) == (
        first.id,
        2,
        2,
    )
    assert [(v["id"], v["doi"]) for v in doc["versions"]] == [
        (first.id, "10.1234/v1"),
        (second.id, "10.1234/v2"),
    ]


def test_the_files_indexed_are_those_of_the_version_shown(
    clean_database,
    storage,
    make_user,
    make_dataset,
    make_hubfile,
    publish_version,
    fake_engine,
):
    first = make_dataset(make_user(), doi="10.1234/v1")
    with patch("splent_io.splent_feature_hubfile.tasks.run_task"):
        old = make_hubfile(first, name="old.uvl")
        second = publish_version(first, "10.1234/v2")
        new = make_hubfile(second, name="new.uvl")
    service = SearchService(engine=fake_engine)
    # What the index held of the first version before it held lineages.
    fake_engine.documents[f"hubfile-{old.id}"] = {
        "type": "hubfile",
        "dataset_id": first.id,
    }

    service.index_lineage(second)

    assert f"hubfile-{new.id}" in fake_engine.documents
    assert f"hubfile-{old.id}" not in fake_engine.documents
    service.index_hubfile(old)
    assert f"hubfile-{old.id}" not in fake_engine.documents


def test_a_withdrawn_newest_version_shows_the_one_before(
    clean_database, make_user, make_dataset, publish_version, fake_engine
):
    """dataset-withdrawn indexes the lineage again: its DOI answers with a
    tombstone, and the version before it is what anyone may read (DL-2)."""
    from splent_io.splent_feature_dataset.services import DataSetService

    first = make_dataset(make_user(), doi="10.1234/v1")
    second = publish_version(first, "10.1234/v2")
    service = SearchService(engine=fake_engine)
    service.index_lineage(first)

    with patch(
        "splent_io.splent_feature_explore.signals._service", return_value=service
    ):
        DataSetService().withdraw(second, "Requested by its authors")

    doc = fake_engine.documents[f"dataset-{first.id}"]
    assert (doc["id"], doc["versions_count"]) == (first.id, 1)


def test_a_withdrawn_dataset_leaves_the_index(
    clean_database, make_user, make_dataset, fake_engine
):
    """A lineage nobody may read any version of leaves the index, and
    indexing it again adds nothing: the index holds what anyone may read
    (DS-2, DL-2)."""
    from splent_io.splent_feature_dataset.services import DataSetService

    dataset = make_dataset(make_user())
    service = SearchService(engine=fake_engine)
    service.index_lineage(dataset)
    assert f"dataset-{dataset.id}" in fake_engine.documents

    with patch(
        "splent_io.splent_feature_explore.signals._service", return_value=service
    ):
        DataSetService().withdraw(dataset, "Requested by its authors")

    assert fake_engine.documents == {}
    service.index_dataset(dataset)
    assert fake_engine.documents == {}


def test_reindex_all_indexes_each_lineage_once_in_bulk(
    clean_database,
    storage,
    make_user,
    make_dataset,
    make_hubfile,
    publish_version,
    fake_engine,
):
    user = make_user()
    first = make_dataset(user, doi="10.1234/v1")
    publish_version(first, "10.1234/v2")
    other = make_dataset(user, doi="10.1234/other")
    make_dataset(user, doi=None)  # a draft
    with patch("splent_io.splent_feature_hubfile.tasks.run_task"):
        make_hubfile(other, name="a.uvl")

    lineages, files = SearchService(engine=fake_engine).reindex_all()

    assert (lineages, files) == (2, 1)
    assert {key for key in fake_engine.documents if key.startswith("dataset-")} == {
        f"dataset-{first.id}",
        f"dataset-{other.id}",
    }


def test_the_index_is_created_with_the_facets_mapping_and_extended_once(
    fake_engine, isolated_facets
):
    from splent_io.splent_feature_explore import services

    services._mapped.discard("test_search_index")
    service = SearchService(engine=fake_engine)

    assert service.create_index_if_not_exists() is True
    properties = fake_engine.indices["test_search_index"]["mappings"]["properties"]
    assert properties["doc_key"] == {"type": "keyword"}

    # An index that was there before: it gets the fields it lacks, once.
    services._mapped.discard("test_search_index")
    isolated_facets.register_facet("stars", "Stars", field="stars")
    assert service.create_index_if_not_exists() is False
    assert service.create_index_if_not_exists() is False
    assert len(fake_engine.mappings_put) == 1
    assert fake_engine.mappings_put[0]["stars"] == {"type": "integer"}


# ── Votes ────────────────────────────────────────────────────────────────────


def test_a_vote_reindexes_the_lineage_once(
    clean_database, make_user, make_dataset, publish_version, fake_engine
):
    """rating announces a vote for every version of the lineage: the
    lineage's document is indexed once, for its first version."""
    from splent_io.splent_feature_explore.signals import on_dataset_rated

    first = make_dataset(make_user(), doi="10.1234/v1")
    second = publish_version(first, "10.1234/v2")
    service = SearchService(engine=fake_engine)

    with (
        patch(
            "splent_io.splent_feature_explore.signals._service", return_value=service
        ),
        patch.object(service, "index_dataset", wraps=service.index_dataset) as indexed,
    ):
        on_dataset_rated(None, dataset=first)
        on_dataset_rated(None, dataset=second)

    indexed.assert_called_once_with(first)
    assert fake_engine.documents[f"dataset-{first.id}"]["id"] == second.id


def test_a_search_outage_does_not_fail_the_change(
    clean_database, make_user, make_dataset
):
    from splent_io.splent_feature_explore.signals import on_dataset_rated

    dataset = make_dataset(make_user())
    broken = SearchService(engine=None)
    broken.engine = None  # any use raises

    with patch(
        "splent_io.splent_feature_explore.signals._service", return_value=broken
    ):
        on_dataset_rated(None, dataset=dataset)

    db.session.rollback()


def test_an_anonymous_dataset_is_indexed_without_its_authors(
    clean_database, make_user, make_dataset, fake_engine
):
    from splent_io.splent_feature_dataset.models import Author

    dataset = make_dataset(make_user())
    # An author row an anonymous dataset kept before its authorship went
    # private: the index names it no more than any other output.
    db.session.add(Author(name="Ada Lovelace", ds_meta_data_id=dataset.ds_meta_data_id))
    dataset.ds_meta_data.dataset_anonymous = True
    dataset.visibility = "anonymous"
    db.session.commit()

    SearchService(engine=fake_engine).index_dataset(dataset)

    doc = fake_engine.documents[f"dataset-{dataset.id}"]
    assert doc["authors"] == []
    assert doc["authors_is_anonymous"] is True
    assert "Ada" not in doc["content"]
