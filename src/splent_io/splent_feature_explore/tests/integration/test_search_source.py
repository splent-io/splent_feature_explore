"""The datasets as a source of the framework's search registry (DC-1): what
the catalog's search indexes, and how a hit is resolved against the
database when a reader searches."""

from splent_framework.db import db
from splent_framework.search.search_registry import get_search_source

from splent_io.splent_feature_explore import search_source


def test_explore_registers_the_datasets_as_a_source(test_app):
    source = get_search_source("datasets")

    assert source is not None
    assert source["resolve"] is search_source.resolve
    assert source["find"] is search_source.find


def test_a_lineage_is_one_document_at_its_newest_public_version(
    clean_database, make_user, make_dataset, publish_version
):
    user = make_user()
    first = make_dataset(user, doi="10.1234/v1", title="Pizza v1")
    publish_version(first, "10.1234/v2", title="Pizza v2")
    make_dataset(user, doi=None, title="A draft")

    documents = list(search_source.fetch())

    assert [(d["id"], d["title"]) for d in documents] == [(str(first.id), "Pizza v2")]
    assert documents[0]["url"].rstrip("/") == "/doi/10.1234/v2"


def test_a_hit_is_resolved_against_the_database(
    clean_database, make_user, make_dataset
):
    """The index only proposes: a lineage nobody may read any more is
    dropped, whatever the index held."""
    from splent_io.splent_feature_dataset.services import DataSetService

    dataset = make_dataset(make_user(), title="Pizza")
    dataset.ds_meta_data.description = "<p>Feature <b>models</b> of pizzas</p>"
    db.session.commit()

    result = search_source.resolve(str(dataset.id), None)
    assert result["title"] == "Pizza"
    assert result["snippet"] == "Feature models of pizzas"
    if hasattr(dataset.ds_meta_data, "description_format"):
        # A Markdown description is snipped as its words (D21).
        dataset.ds_meta_data.description = "Feature **models**\n\n- of pizzas"
        dataset.ds_meta_data.description_format = "markdown"
        db.session.commit()
        markdown = search_source.resolve(str(dataset.id), None)
        assert markdown["snippet"] == "Feature models of pizzas"

    DataSetService().withdraw(dataset, "Requested by its authors")
    assert search_source.resolve(str(dataset.id), None) is None
    assert search_source.resolve("not-an-id", None) is None


def test_find_searches_the_titles_and_tags_without_an_index(
    clean_database, make_user, make_dataset, publish_version
):
    user = make_user()
    first = make_dataset(user, doi="10.1234/v1", title="Pizza v1")
    publish_version(first, "10.1234/v2", title="Pizza v2")
    tagged = make_dataset(user, doi="10.1234/t", title="Other")
    tagged.ds_meta_data.tags = "pizza, cars"
    make_dataset(user, doi=None, title="Pizza draft")
    db.session.commit()

    found = search_source.find("pizza", None)

    # One result per lineage, at the version it shows, and no draft.
    assert sorted(result["title"] for result in found) == ["Other", "Pizza v2"]
    assert search_source.find("100%", None) == []
