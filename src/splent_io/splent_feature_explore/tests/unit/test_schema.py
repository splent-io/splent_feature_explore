"""What /api/v1/search takes (DC-3): each parameter's type and limits, and
the 400 that names the ones a request breaks."""

from datetime import date

import pytest
from werkzeug.datastructures import MultiDict

from splent_io.splent_feature_explore.schema import (
    InvalidSearch,
    decode_cursor,
    encode_cursor,
    parse_search,
)


def _parse(**args):
    return parse_search(MultiDict(args))


def _errors(**args):
    with pytest.raises(InvalidSearch) as invalid:
        _parse(**args)
    return invalid.value.fields


def test_nothing_asked_is_the_newest_first_page():
    request = _parse()

    assert (request.query, request.page, request.size) == ("", 1, 10)
    assert request.sorting == "newest"


def test_empty_parameters_count_as_not_sent():
    """The explore page sends its untouched filters empty."""
    request = _parse(q="", publication_type="", tags="", year="", features_min="")

    assert request.publication_type is None and request.tags == []
    assert request.year is None and request.ranges == {}


def test_words_are_ordered_by_the_best_match_unless_asked_otherwise():
    assert _parse(q="pizza").sorting == "relevance"
    assert _parse(q="pizza", sorting="oldest").sorting == "oldest"
    # Without words every document scores the same.
    assert _parse(sorting="relevance").sorting == "newest"


def test_each_parameter_is_read_typed(isolated_facets):
    isolated_facets.register_facet("features", "Features", field="number_of_features")

    request = _parse(
        q="pizza",
        page="2",
        size="50",
        type="hubfile",
        publication_type="book",
        tags="a, b,,",
        date_from="2024-01-01",
        date_to="2024-12-31",
        year="2024",
        only_with_authors="true",
        features_min="3",
    )

    assert (request.page, request.size, request.type) == (2, 50, "hubfile")
    assert request.tags == ["a", "b"]
    assert (request.date_from, request.date_to) == (
        date(2024, 1, 1),
        date(2024, 12, 31),
    )
    assert (request.year, request.only_with_authors) == (2024, True)
    assert request.ranges == {"features": (3, None)}


def test_a_request_that_breaks_the_schema_names_every_parameter(isolated_facets):
    isolated_facets.register_facet("features", "Features", field="number_of_features")

    errors = _errors(
        q="x" * 201,
        size="51",
        sorting="best",
        type="file",
        publication_type="novel",
        date_from="01/01/2024",
        year="soon",
        only_with_authors="maybe",
        features_max="x",
    )

    assert set(errors) == {
        "q",
        "size",
        "sorting",
        "type",
        "publication_type",
        "date_from",
        "year",
        "only_with_authors",
        "features_max",
    }


def test_limits():
    assert "page" in _errors(page="0")
    assert "size" in _errors(size="0")
    assert "tags" in _errors(tags=",".join("t" * 11))
    assert "tags" in _errors(tags="t" * 51)
    assert "date_to" in _errors(date_from="2024-02-01", date_to="2024-01-01")
    # Pages reach the first 10000 results; past them a client follows next.
    assert "page" in _errors(page="201", size="50")


def test_a_range_upside_down_is_refused(isolated_facets):
    isolated_facets.register_facet("models", "Models", field="number_of_models")

    assert "models_max" in _errors(models_min="5", models_max="2")


def test_a_facet_nobody_registered_is_ignored(isolated_facets):
    assert _parse(stars_min="x").ranges == {}


def test_search_after_takes_the_next_of_a_page_alone():
    cursor = encode_cursor(["2024-01-01T00:00:00", "dataset-3"])

    assert _parse(search_after=cursor).search_after == [
        "2024-01-01T00:00:00",
        "dataset-3",
    ]
    assert decode_cursor(cursor) == ["2024-01-01T00:00:00", "dataset-3"]
    assert "search_after" in _errors(search_after="not a cursor")
    assert "search_after" in _errors(search_after=cursor, page="2")


def test_the_400_is_json_with_the_fields():
    invalid = InvalidSearch({"size": "Must be a whole number from 1 to 50."})

    assert invalid.to_dict() == {
        "error": "invalid_request",
        "message": "The search request is not valid.",
        "fields": {"size": "Must be a whole number from 1 to 50."},
    }
