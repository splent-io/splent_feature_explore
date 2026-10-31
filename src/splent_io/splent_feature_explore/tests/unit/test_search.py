"""The query uvlhub sends to Elasticsearch (ported from its elasticsearch
tests, on a fake engine instead of a mocked client), and what the search
answers."""

from datetime import date

from splent_io.splent_feature_explore.schema import SearchRequest, decode_cursor
from splent_io.splent_feature_explore.services import SearchService

TIEBREAK = {"doc_key": {"order": "asc", "unmapped_type": "keyword"}}


def _query(fake_engine, **kwargs):
    SearchService(engine=fake_engine).search(SearchRequest(**kwargs))
    return fake_engine.queries[-1]


def _filters(body):
    return body["query"]["bool"]["filter"]


def test_human_readable_size_formats_bytes():
    assert SearchService._human_readable_size(0) == "0 bytes"
    assert SearchService._human_readable_size(1024) == "1 KB"
    assert SearchService._human_readable_size(None) == ""


def test_date_range_filter_builds_bounds():
    assert SearchService._date_range_filter("2024-01-01", "2024-12-31") == [
        {
            "range": {
                "created_at": {
                    "gte": "2024-01-01T00:00:00Z",
                    "lte": "2024-12-31T23:59:59Z",
                }
            }
        }
    ]
    assert SearchService._date_range_filter(None, None) == []
    assert SearchService._date_range_filter("not-a-date", None) == []


def test_format_hit_humanises_date_and_size():
    hit = {
        "_source": {
            "created_at": "2024-05-01T10:30:00",
            "total_size_in_bytes": 2048,
            "doc_key": "dataset-1",
        }
    }
    source = SearchService._format_hit(hit)
    assert source["created_at"] == "01 May 2024, 10:30"
    assert source["total_size_in_human_format"] == "2 KB"
    assert "doc_key" not in source


def test_format_hit_builds_the_addresses_at_the_host_asked(test_app):
    """The index holds the landing's path; the absolute addresses are the
    request's, whatever host the document was indexed at."""
    dataset = {
        "type": "dataset",
        "landing_path": "/records/01JBX0K3Q8ZV5N6W2D4H7T9R1C/",
        "url": "http://localhost/records/01JBX0K3Q8ZV5N6W2D4H7T9R1C/",
        "doi": None,
        "dataset_doi": None,
    }
    hubfile = {"type": "hubfile", "landing_path": "/doi/10.1234/x/", "doi": "10.1234/x"}
    local_file = {"type": "hubfile", "landing_path": "/records/01J/", "doi": None}

    with test_app.test_request_context("/", base_url="https://hub.example.org:5879"):
        dataset = SearchService._format_hit({"_source": dataset})
        hubfile = SearchService._format_hit({"_source": hubfile})
        local_file = SearchService._format_hit({"_source": local_file})

    assert dataset["url"] == (
        "https://hub.example.org:5879/records/01JBX0K3Q8ZV5N6W2D4H7T9R1C/"
    )
    # What the pages call it: a document indexed before it held the label
    # names a DOI under dataset_doi.
    assert dataset["identifier_label"] == "ID"
    assert hubfile["dataset_doi"] == "https://hub.example.org:5879/doi/10.1234/x/"
    assert local_file["dataset_doi"] is None


def test_the_service_keeps_its_name_of_0_5():
    from splent_io.splent_feature_explore.services import UvlhubSearchService

    assert UvlhubSearchService is SearchService


def test_an_empty_query_matches_everything_newest_first(fake_engine):
    body = _query(fake_engine)
    assert body["query"]["bool"]["must"] == [{"match_all": {}}]
    assert body["sort"] == [{"created_at": {"order": "desc"}}, TIEBREAK]
    assert body["from"] == 0 and body["size"] == 10


def test_a_text_query_weights_title_and_filename(fake_engine):
    must = _query(fake_engine, query="pizza")["query"]["bool"]["must"][0]["multi_match"]
    assert must["query"] == "pizza"
    assert "title^3" in must["fields"] and "filename^2" in must["fields"]


def test_the_best_match_comes_first(fake_engine):
    """DC-5: with words, the order is Elasticsearch's score, then the
    newest, then the document's key."""
    body = _query(fake_engine, query="pizza", sorting="relevance")
    assert body["sort"] == ["_score", {"created_at": {"order": "desc"}}, TIEBREAK]


def test_filters(fake_engine, isolated_facets):
    isolated_facets.register_facet(
        "features", "Number of features", field="number_of_features"
    )
    isolated_facets.register_facet(
        "models", "Number of models", field="number_of_models"
    )
    body = _query(
        fake_engine,
        publication_type="book",
        tags=["a", "b"],
        # A facet nobody registered narrows nothing.
        ranges={"features": (10, None), "models": (None, 3), "stars": (1, 2)},
        date_from=date(2024, 1, 1),
        year=2024,
        only_with_authors=True,
        page=3,
        size=5,
    )
    filters = _filters(body)
    assert {"term": {"publication_type.keyword": "book"}} in filters
    assert {"terms": {"tags.keyword": ["a", "b"]}} in filters
    assert {"range": {"number_of_features": {"gte": 10}}} in filters
    assert {"range": {"number_of_models": {"lte": 3}}} in filters
    assert {"range": {"created_at": {"gte": "2024-01-01T00:00:00Z"}}} in filters
    assert not any("stars" in str(f) for f in filters)
    assert {
        "range": {
            "created_at": {"gte": "2024-01-01T00:00:00Z", "lte": "2024-12-31T23:59:59Z"}
        }
    } in filters
    assert {"term": {"authors_is_anonymous": False}} in filters
    assert body["from"] == 10 and body["size"] == 5


def test_the_type_narrows_the_results_not_the_counts(fake_engine):
    body = _query(fake_engine, type="hubfile")

    assert body["post_filter"] == {"term": {"type": "hubfile"}}
    assert body["aggs"] == {"types": {"terms": {"field": "type"}}}


def test_sorting(fake_engine, isolated_facets):
    assert _query(fake_engine, sorting="oldest")["sort"] == [
        {"created_at": {"order": "asc"}},
        TIEBREAK,
    ]
    # An order a feature registers, rating's most liked first.
    isolated_facets.register_sort(
        "most_liked", "Most liked", {"net_likes": {"order": "desc", "missing": "_last"}}
    )
    assert _query(fake_engine, sorting="most_liked")["sort"] == [
        {"net_likes": {"order": "desc", "missing": "_last"}},
        {"created_at": {"order": "desc"}},
        TIEBREAK,
    ]


def test_search_after_follows_the_page_before(fake_engine):
    body = _query(fake_engine, search_after=["2024-01-01", "dataset-3"])

    assert body["search_after"] == ["2024-01-01", "dataset-3"]
    assert "from" not in body


def test_the_answer_says_where_the_next_page_starts():
    from conftest import FakeEngine  # noqa: E402 - the tests' own helper

    engine = FakeEngine(
        hits=[
            {"title": "A", "doc_key": "dataset-1"},
            {"title": "B", "doc_key": "dataset-2"},
        ],
        total=7,
        aggregations={
            "types": {
                "buckets": [
                    {"key": "dataset", "doc_count": 5},
                    {"key": "hubfile", "doc_count": 2},
                ]
            }
        },
    )
    answer = SearchService(engine=engine).answer(SearchRequest(size=2))

    assert answer["schema_version"] == 1
    assert answer["total"] == 7 and [r["title"] for r in answer["results"]] == [
        "A",
        "B",
    ]
    assert answer["facets"] == {"type": {"dataset": 5, "hubfile": 2}}
    assert decode_cursor(answer["next"]) == ["dataset-2"]
    # A page shorter than its size is the last one.
    assert SearchService(engine=engine).answer(SearchRequest(size=3))["next"] is None


def test_search_returns_formatted_hits_and_total():
    from conftest import FakeEngine  # noqa: E402 - the tests' own helper

    engine = FakeEngine(hits=[{"title": "A", "total_size_in_bytes": 0}], total=7)
    results, total = SearchService(engine=engine).search(SearchRequest())
    assert total == 7
    assert results == [
        {
            "title": "A",
            "total_size_in_bytes": 0,
            "total_size_in_human_format": "0 bytes",
        }
    ]


def test_an_index_nothing_created_yet_answers_no_result():
    """/api/v1/search answered a 500 until something was indexed: the index
    is asked to ignore itself while it is not there."""
    from conftest import FakeEngine  # noqa: E402 - the tests' own helper

    engine = FakeEngine(missing_index=True)
    answer = SearchService(engine=engine).answer(SearchRequest())

    assert (answer["results"], answer["total"], answer["next"]) == ([], 0, None)
    assert answer["facets"] == {"type": {"dataset": 0, "hubfile": 0}}
