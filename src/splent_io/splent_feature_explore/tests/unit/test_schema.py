"""What /api/v1/search and the explore page take (DC-3): each parameter's
type and limits, the facets the features register read by their kind, the
parameters of before as the facets they meant, and the 400 that names the
ones a request breaks."""

import pytest
from werkzeug.datastructures import MultiDict

from splent_io.splent_feature_explore.schema import InvalidSearch, parse_search


@pytest.fixture
def facets(isolated_search):
    """A facet of every kind, and the orders a hub of datasets has, as the
    features would register them: the schema knows none of them itself."""
    from splent_framework.search import (
        BOOLEAN_FACET,
        DATE_FACET,
        LOG_RANGE,
        RANGE,
        TERMS,
        register_search_facet,
        register_search_sort,
        register_search_source,
    )

    for key in ("dataset", "hubfile"):
        register_search_source(key, key, fetch=None, resolve=None, public=True)
    register_search_source("pages", "Pages", fetch=None, resolve=None)
    register_search_facet("tags", "Tags", field="tags", kind=TERMS)
    register_search_facet("features", "Features", field="n", kind=RANGE)
    register_search_facet("configurations", "Conf.", field="c", kind=LOG_RANGE)
    register_search_facet("has_doi", "DOI", field="has_doi", kind=BOOLEAN_FACET)
    register_search_facet("named_authors", "Named", field="named", kind=BOOLEAN_FACET)
    register_search_facet("published", "Published", field="at", kind=DATE_FACET)
    register_search_sort("newest", "Newest", ("at", "desc"))
    register_search_sort("oldest", "Oldest", ("at", "asc"))


def _parse(*pairs, **args):
    return parse_search(MultiDict(list(pairs) + list(args.items())))


def _errors(*pairs, **args):
    with pytest.raises(InvalidSearch) as invalid:
        _parse(*pairs, **args)
    return invalid.value.fields


def test_nothing_asked_is_the_newest_first_page(facets):
    request = _parse()

    assert (request.query, request.page, request.size) == ("", 1, 10)
    assert request.sorting == "newest"
    assert (request.sources, request.choices, request.search_after) == ((), {}, None)


def test_without_a_newest_order_nothing_asked_has_no_order(isolated_search):
    """A hub whose features register no "newest" is not told to order by it."""
    assert _parse().sorting == ""


def test_empty_parameters_count_as_not_sent(facets):
    """The explore page sends its untouched filters empty."""
    request = _parse(
        q="",
        page="",
        tags="",
        features_min="",
        has_doi="",
        published="",
        published_from="",
        year="",
        only_with_authors="",
    )

    assert request.choices == {} and request.page == 1


def test_words_are_ordered_by_the_best_match_unless_asked_otherwise(facets):
    assert _parse(q="pizza").sorting == "relevance"
    assert _parse(q="pizza", sorting="oldest").sorting == "oldest"
    # Without words every document scores the same: the newest first.
    assert _parse(sorting="relevance").sorting == "newest"
    assert _parse(sorting="oldest").sorting == "oldest"


def test_each_facet_is_read_by_its_kind(facets):
    request = _parse(
        ("tags", "a, b,,"),
        ("tags", "c"),
        ("configurations", "1k,1M"),
        features_min="3",
        has_doi="false",
        named_authors="true",
        published="2023,2024",
    )

    assert request.choices == {
        "tags": ["a", "b", "c"],
        "configurations": ["1k", "1M"],
        "features": (3, None),
        "has_doi": False,
        "named_authors": True,
        "published": [2023, 2024],
    }


def test_a_date_is_years_or_from_one_day_to_another(facets):
    request = _parse(published_from="2024-01-01", published_to="2024-12-31")

    assert request.choices == {"published": ("2024-01-01", "2024-12-31")}
    assert _parse(published_to="2024-06-30").choices == {
        "published": (None, "2024-06-30")
    }


def test_the_rest_of_the_request_is_read_typed(facets):
    request = _parse(q="  pizza  ", page="2", size="50", type="hubfile")

    assert (request.query, request.page, request.size) == ("pizza", 2, 50)
    assert request.sources == ("hubfile",)


def test_a_type_is_one_of_the_public_sources(facets):
    """The catalog's own sources are not explore's to look in."""
    assert "type" in _errors(type="pages")
    assert "type" in _errors(type="file")


def test_the_parameters_of_before_keep_their_meaning(facets):
    """uvlhub 2.12's year, date_from, date_to and only_with_authors are the
    facets they meant, so an old link or client searches the same."""
    assert _parse(year="2024").choices == {"published": [2024]}
    assert _parse(date_from="2024-01-01", date_to="2024-12-31").choices == {
        "published": ("2024-01-01", "2024-12-31")
    }
    assert _parse(only_with_authors="true").choices == {"named_authors": True}
    # Leaving out the anonymous ones is the only thing it ever asked.
    assert _parse(only_with_authors="false").choices == {}


def test_a_facets_own_parameter_wins_over_the_one_of_before(facets):
    assert _parse(published="2023", year="2024").choices == {"published": [2023]}
    assert _parse(named_authors="false", only_with_authors="true").choices == {
        "named_authors": False
    }


def test_the_parameters_of_before_ask_nothing_of_a_hub_without_their_facet(
    isolated_search,
):
    assert _parse(year="2024", only_with_authors="true").choices == {}


def test_a_request_that_breaks_the_schema_names_every_parameter(facets):
    errors = _errors(
        q="x" * 201,
        size="51",
        sorting="best",
        type="file",
        has_doi="maybe",
        features_max="x",
        published="soon",
        published_from="01/01/2024",
        year="soon",
        date_to="tomorrow",
        only_with_authors="maybe",
    )

    assert set(errors) == {
        "q",
        "size",
        "sorting",
        "type",
        "has_doi",
        "features_max",
        "published",
        "published_from",
        "year",
        "date_to",
        "only_with_authors",
    }
    assert errors["sorting"] == "One of: relevance, newest, oldest"
    assert errors["type"] == "One of: dataset, hubfile"


def test_limits(facets):
    assert "page" in _errors(page="0")
    assert "page" in _errors(page="first")
    assert "size" in _errors(size="0")
    assert "tags" in _errors(tags=",".join("t" * 11))
    assert "tags" in _errors(tags="t" * 101)
    assert "features_min" in _errors(features_min="-1")
    assert "published_to" in _errors(
        published_from="2024-02-01", published_to="2024-01-01"
    )
    # Pages reach the first 10000 results; past them a client follows next.
    assert "page" in _errors(page="201", size="50")
    assert _parse(page="200", size="50").page == 200


def test_a_range_upside_down_is_refused(facets):
    assert "features_max" in _errors(features_min="5", features_max="2")


def test_a_facet_nobody_registered_is_ignored(facets):
    """A client written for a later release, or for another hub, still gets
    an answer."""
    assert _parse(stars_min="x", colour="red").choices == {}


def test_search_after_takes_the_next_of_a_page_alone(facets):
    from splent_io.splent_feature_search.faceted import encode_cursor

    cursor = encode_cursor(["2024-01-01T00:00:00", "dataset-3"])

    assert _parse(search_after=cursor).search_after == cursor
    assert "search_after" in _errors(search_after="not a cursor")
    assert "search_after" in _errors(search_after=cursor, page="2")


def test_the_400_is_json_with_the_fields():
    invalid = InvalidSearch({"size": "Must be a whole number from 1 to 50."})

    assert invalid.to_dict() == {
        "error": "invalid_request",
        "message": "The search request is not valid.",
        "fields": {"size": "Must be a whole number from 1 to 50."},
    }
