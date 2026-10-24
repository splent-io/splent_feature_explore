"""What uvlhub puts in its index, built from a real database (fake engine)."""

from unittest.mock import patch

from splent_framework.db import db

from splent_io.splent_feature_explore.services import UvlhubSearchService
from splent_io.splent_feature_rating.services import RatingService


def test_index_dataset_document(
    clean_database, storage, make_user, make_dataset, make_hubfile, fake_engine
):
    user = make_user()
    dataset = make_dataset(user)
    with patch("splent_io.splent_feature_hubfile.tasks.run_task"):
        make_hubfile(dataset, name="a.uvl")
    RatingService().set_vote(dataset, user, "like")

    UvlhubSearchService(engine=fake_engine).index_dataset(dataset)

    doc = fake_engine.documents[f"dataset-{dataset.id}"]
    assert doc["type"] == "dataset"
    assert doc["title"] == "Test dataset"
    assert doc["dataset_doi"] == "10.1234/test1"
    assert doc["files_count"] == 1
    assert (doc["likes"], doc["net_likes"]) == (1, 1)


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
    service = UvlhubSearchService(engine=fake_engine)

    service.index_dataset(dataset)
    service.index_hubfile(hubfile)

    dataset_doc = fake_engine.documents[f"dataset-{dataset.id}"]
    hubfile_doc = fake_engine.documents[f"hubfile-{hubfile.id}"]
    assert dataset_doc["number_of_files"] == 1 and "bytes" not in dataset_doc
    assert hubfile_doc["bytes"] == hubfile.size and "number_of_files" not in hubfile_doc
    from splent_io.splent_feature_explore.services import index_body

    properties = index_body()["mappings"]["properties"]
    assert properties["number_of_files"] == properties["bytes"] == {"type": "integer"}


def test_an_unpublished_dataset_and_its_files_are_not_indexed(
    clean_database, storage, make_user, make_dataset, make_hubfile, fake_engine
):
    dataset = make_dataset(make_user(), doi=None)
    with patch("splent_io.splent_feature_hubfile.tasks.run_task"):
        hubfile = make_hubfile(dataset)
    service = UvlhubSearchService(engine=fake_engine)

    service.index_dataset(dataset)
    service.index_hubfile(hubfile)

    assert fake_engine.documents == {}


def test_index_hubfile_document(
    clean_database, storage, make_user, make_dataset, make_hubfile, fake_engine
):
    dataset = make_dataset(make_user())
    with patch("splent_io.splent_feature_hubfile.tasks.run_task"):
        hubfile = make_hubfile(dataset, name="pizza.uvl")

    UvlhubSearchService(engine=fake_engine).index_hubfile(hubfile)

    doc = fake_engine.documents[f"hubfile-{hubfile.id}"]
    assert doc["type"] == "hubfile"
    assert doc["filename"] == "pizza.uvl"
    # The badge of the hit names the file's type, as the hub's registry does.
    assert doc["type_label"]
    assert doc["dataset_title"] == "Test dataset"
    assert doc["url"] == "/doi/10.1234/test1/files/pizza.uvl"


def test_a_vote_reindexes_the_dataset(
    clean_database, make_user, make_dataset, fake_engine
):
    user = make_user()
    dataset = make_dataset(user)

    with patch(
        "splent_io.splent_feature_explore.signals._service",
        return_value=UvlhubSearchService(engine=fake_engine),
    ):
        RatingService().set_vote(dataset, user, "like")

    assert fake_engine.documents[f"dataset-{dataset.id}"]["likes"] == 1


def test_a_search_outage_does_not_fail_the_vote(
    clean_database, make_user, make_dataset
):
    user = make_user()
    dataset = make_dataset(user)
    broken = UvlhubSearchService(engine=None)
    broken.engine = None  # any use raises

    with patch(
        "splent_io.splent_feature_explore.signals._service", return_value=broken
    ):
        state = RatingService().set_vote(dataset, user, "like")

    assert state["likes"] == 1
    db.session.rollback()


def test_a_withdrawn_dataset_leaves_the_index(
    clean_database, make_user, make_dataset, fake_engine
):
    """dataset-withdrawn drops it and its files, and indexing it again adds
    nothing: the index holds what anyone may read (DS-2, DL-2)."""
    from splent_io.splent_feature_dataset.services import DataSetService

    dataset = make_dataset(make_user())
    service = UvlhubSearchService(engine=fake_engine)
    with (
        patch(
            "splent_io.splent_feature_explore.signals._service", return_value=service
        ),
        patch.object(UvlhubSearchService, "delete_by_dataset_id") as dropped,
    ):
        DataSetService().withdraw(dataset, "Requested by its authors")

    dropped.assert_called_once_with(dataset.id)
    service.index_dataset(dataset)
    assert fake_engine.documents == {}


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

    UvlhubSearchService(engine=fake_engine).index_dataset(dataset)

    doc = fake_engine.documents[f"dataset-{dataset.id}"]
    assert doc["authors"] == []
    assert doc["authors_is_anonymous"] is True
    assert "Ada" not in doc["content"]
