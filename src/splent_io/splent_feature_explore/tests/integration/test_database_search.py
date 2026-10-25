"""The search of a hub without an index, on a real database
(database_search.py): what it finds, how it narrows and orders it, and that
it answers as the index does."""

from datetime import date, datetime
from unittest.mock import patch

import pytest
from splent_framework.db import db

from splent_io.splent_feature_explore.schema import (
    InvalidSearch,
    SearchRequest,
    decode_cursor,
    encode_cursor,
)
from splent_io.splent_feature_explore.services import SearchService


@pytest.fixture
def search(test_app, without_index):
    """What the hub answers for a SearchRequest made of ``kwargs``, in a
    request, whose host the addresses are at."""

    def _search(**kwargs):
        with test_app.test_request_context("/"):
            return SearchService().answer(SearchRequest(**kwargs))

    return _search


def _titles(answer):
    return [r.get("title") or r.get("filename") for r in answer["results"]]


def _describe(dataset, description=None, tags=None, authors=(), anonymous=False):
    from splent_io.splent_feature_dataset.models import Author, DatasetVisibility

    meta = dataset.ds_meta_data
    if description is not None:
        meta.description = description
    meta.tags = tags
    for name, affiliation in authors:
        meta.authors.append(Author(name=name, affiliation=affiliation))
    if anonymous:
        dataset.visibility = DatasetVisibility.ANONYMOUS.value
    db.session.commit()


def _dated(dataset, year, month=1, day=1):
    dataset.created_at = datetime(year, month, day, 12)
    db.session.commit()


# ── What it finds ────────────────────────────────────────────────────────────


def test_a_dataset_is_found_by_its_title_description_tags_and_authors(
    clean_database, make_user, make_dataset, search
):
    user = make_user()
    make_dataset(user, doi="10.1234/a", title="Rainfall in Seville")
    described = make_dataset(user, doi="10.1234/b", title="B")
    tagged = make_dataset(user, doi="10.1234/c", title="C")
    authored = make_dataset(user, doi="10.1234/d", title="D")
    _describe(described, description="<p>Hourly <strong>rainfall</strong></p>")
    _describe(tagged, tags="weather, rainfall")
    _describe(authored, authors=[("Lovelace, Ada", "Rainfall Institute")])

    assert sorted(_titles(search(query="rainfall"))) == [
        "B",
        "C",
        "D",
        "Rainfall in Seville",
    ]
    assert _titles(search(query="lovelace")) == ["D"]
    # Every word, each in one of them.
    assert _titles(search(query="seville RAINFALL")) == ["Rainfall in Seville"]
    assert _titles(search(query="rainfall nowhere")) == []
    assert search(query="50%")["total"] == 0


def test_an_anonymous_dataset_is_not_found_by_its_authors(
    clean_database, make_user, make_dataset, search
):
    dataset = make_dataset(make_user(), title="Hidden")
    _describe(dataset, authors=[("Lovelace, Ada", None)], anonymous=True)

    assert search(query="lovelace")["total"] == 0
    assert _titles(search(query="hidden")) == ["Hidden"]


def test_a_lineage_is_one_result_at_its_newest_public_version(
    clean_database, make_user, make_dataset, publish_version, search
):
    first = make_dataset(make_user(), doi="10.1234/v1", title="Pizza v1")
    second = publish_version(first, "10.1234/v2", title="Pizza v2")
    make_dataset(make_user("bob@example.com"), doi=None, title="Pizza draft")

    answer = search(query="pizza")

    (result,) = answer["results"]
    assert (result["id"], result["title"], result["versions_count"]) == (
        second.id,
        "Pizza v2",
        2,
    )
    # Words only the version it replaced holds find nothing.
    assert search(query="v1")["total"] == 0


def test_a_file_is_found_by_its_name_and_comes_after_the_datasets(
    clean_database, storage, make_user, make_dataset, make_hubfile, search
):
    dataset = make_dataset(make_user(), title="Models of pizza")
    with patch("splent_io.splent_feature_hubfile.tasks.run_task"):
        make_hubfile(dataset, name="pizza.uvl")
        make_hubfile(dataset, name="other.uvl")

    answer = search(query="pizza")

    assert _titles(answer) == ["Models of pizza", "pizza.uvl"]
    assert [r["type"] for r in answer["results"]] == ["dataset", "hubfile"]
    assert answer["facets"] == {"type": {"dataset": 1, "hubfile": 1}}
    # The type narrows the results, not the counts.
    files = search(query="pizza", type="hubfile")
    assert _titles(files) == ["pizza.uvl"] and files["total"] == 1
    assert files["facets"] == answer["facets"]


def test_a_result_is_the_document_the_index_would_hold(
    clean_database, storage, make_user, make_dataset, make_hubfile, test_app, search
):
    """The same keys and values as a hit of the index: SearchService's own
    documents, formatted as hits, the description cleaned."""
    dataset = make_dataset(make_user(), title="Pizza")
    _describe(dataset, description='<p>Fine</p><script>alert("x")</script>')
    with patch("splent_io.splent_feature_hubfile.tasks.run_task"):
        hubfile = make_hubfile(dataset, name="pizza.uvl")
    service = SearchService(engine=object())

    with test_app.test_request_context("/"):
        expected = [
            service._format_hit({"_source": service.dataset_document(dataset)}),
            service._format_hit({"_source": service.hubfile_document(hubfile)}),
        ]

    answer = search(query="pizza")

    assert answer["results"] == expected
    assert "<script>" not in answer["results"][0]["description"]
    assert answer["schema_version"] == 1
    assert set(answer) == {
        "schema_version",
        "results",
        "total",
        "page",
        "size",
        "facets",
        "next",
    }


# ── How it narrows them ─────────────────────────────────────────────────────


def test_the_filters_of_the_index_narrow_the_datasets_and_leave_the_files_out(
    clean_database, storage, make_user, make_dataset, make_hubfile, search
):
    from splent_io.splent_feature_dataset.models import PublicationType

    user = make_user()
    book = make_dataset(user, doi="10.1234/a", title="A book")
    paper = make_dataset(user, doi="10.1234/b", title="A paper")
    paper.ds_meta_data.publication_type = PublicationType.JOURNAL_ARTICLE
    _describe(book, tags="weather, rain", authors=[("Ada", None)])
    _describe(paper, tags="rainfall", anonymous=True)
    _dated(book, 2024, 3, 1)
    _dated(paper, 2025, 6, 1)
    with patch("splent_io.splent_feature_hubfile.tasks.run_task"):
        make_hubfile(book, name="a.uvl")

    assert search()["facets"]["type"] == {"dataset": 2, "hubfile": 1}
    assert _titles(search(publication_type="book")) == ["A book"]
    # A tag as a whole, not part of one.
    assert _titles(search(tags=["rain"])) == ["A book"]
    assert _titles(search(tags=["rainfall", "weather"])) == ["A paper", "A book"]
    assert _titles(search(date_from=date(2025, 1, 1))) == ["A paper"]
    assert _titles(search(date_to=date(2024, 3, 1))) == ["A book"]
    assert _titles(search(year=2024)) == ["A book"]
    assert _titles(search(only_with_authors=True)) == ["A book"]
    assert search(year=2024)["facets"]["type"] == {"dataset": 1, "hubfile": 0}


def test_the_orders_are_explores_own(clean_database, make_user, make_dataset, search):
    user = make_user()
    old = make_dataset(user, doi="10.1234/a", title="Old pizza")
    new = make_dataset(user, doi="10.1234/b", title="New")
    _describe(new, description="About pizza")
    _dated(old, 2020)
    _dated(new, 2025)

    assert _titles(search()) == ["New", "Old pizza"]
    assert _titles(search(sorting="oldest")) == ["Old pizza", "New"]
    # The best match: the title that holds the words, then the newest.
    assert _titles(search(query="pizza", sorting="relevance")) == ["Old pizza", "New"]
    assert _titles(search(query="pizza", sorting="newest")) == ["New", "Old pizza"]


def test_what_the_database_cannot_do_is_refused(
    clean_database, search, isolated_facets
):
    """A facet's range, an order a feature registers, and a next of the
    index, each named."""
    isolated_facets.register_sort("most_liked", "Most liked", {"net_likes": "desc"})

    with pytest.raises(InvalidSearch) as refused:
        search(
            ranges={"models": (1, None)},
            sorting="most_liked",
            search_after=["2024-01-01", "dataset-3"],
        )

    assert set(refused.value.fields) == {"models_min", "sorting", "search_after"}


# ── Pages ────────────────────────────────────────────────────────────────────


def test_next_follows_the_pages(clean_database, make_user, make_dataset, search):
    user = make_user()
    for n in range(5):
        _dated(make_dataset(user, doi=f"10.1234/{n}", title=f"D{n}"), 2020 + n)

    first = search(size=2)
    second = search(size=2, search_after=decode_cursor(first["next"]))
    third = search(size=2, page=3)

    assert _titles(first) == ["D4", "D3"] and first["total"] == 5
    assert _titles(second) == ["D2", "D1"]
    assert _titles(third) == ["D0"] and third["next"] is None
    assert decode_cursor(first["next"]) == ["offset", 2]
    assert first["next"] == encode_cursor(["offset", 2])


def test_without_an_index_nothing_is_indexed(
    clean_database, make_user, make_dataset, without_index
):
    """What the signals and the commands call does nothing, and says so."""
    dataset = make_dataset(make_user())
    service = SearchService()

    assert service.engine is None
    service.index_lineage(dataset)
    service.delete_by_dataset_id(dataset.id)
    assert service.reindex_all() == (0, 0)
    assert service.create_index_if_not_exists() is False


def test_the_commands_say_there_is_no_index(test_app, without_index):
    from splent_io.splent_feature_explore.commands import reindex, reset

    runner = test_app.test_cli_runner()
    for command in (reindex, reset):
        result = runner.invoke(command)
        assert result.exit_code == 0
        assert "No search index" in result.output
