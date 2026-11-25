"""ExploreService, the reindex command and the seeder, over the search
feature's service: with a search engine it asks the engine to build each
public source again, without one it rebuilds what memory keeps of them,
and without a search feature it says so rather than fail."""

from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from splent_io.splent_feature_explore.commands import reindex, reset
from splent_io.splent_feature_explore.schema import ExploreRequest
from splent_io.splent_feature_explore.seeders import SearchIndexSeeder
from splent_io.splent_feature_explore.services import (
    ExploreService,
    SearchUnavailable,
)


@pytest.fixture
def services(test_app, monkeypatch):
    """The app's services, a copy of the test's own to change."""
    registry = dict(getattr(test_app, "splent_services", {}))
    monkeypatch.setattr(test_app, "splent_services", registry)
    return registry


@pytest.fixture
def engine(services):
    """A search feature with an engine that answers, which records what it
    is asked to build again."""
    asked = SimpleNamespace(reindexed=[])

    class EngineSearch:
        def available(self):
            return True

        def browse(self, request):
            raise AssertionError("reindexing browses nothing")

        def reindex(self, source_key=None):
            asked.reindexed.append(source_key)
            return {source_key: {"indexed": 2, "failed": 0, "errors": []}}

    services["SearchService"] = EngineSearch
    return asked


def test_explore_registers_its_service_under_its_one_name(test_app):
    assert test_app.splent_services["ExploreService"] is ExploreService
    # The name it had up to 0.5.0 went once its last caller moved.
    assert not [
        name
        for name, service in test_app.splent_services.items()
        if service is ExploreService and name != "ExploreService"
    ]


def test_the_search_is_the_search_features_service(test_app, services):
    with test_app.app_context():
        assert hasattr(ExploreService().search(), "browse")
        services.pop("SearchService")
        with pytest.raises(SearchUnavailable):
            ExploreService().search()


def test_with_an_engine_each_public_source_is_built_again(test_app, notes_hub, engine):
    with test_app.app_context():
        reports = ExploreService().reindex_all()

    assert engine.reindexed == ["notes", "photos"]
    assert reports == {
        "notes": {"indexed": 2, "failed": 0, "errors": []},
        "photos": {"indexed": 2, "failed": 0, "errors": []},
    }


def test_without_an_engine_memory_reads_every_public_source_again(test_app, notes_hub):
    with test_app.app_context():
        held = ExploreService().index_counts()
        notes_hub.notes.pop()
        # Memory keeps what it read until it is told to read again.
        assert ExploreService().index_counts() == held
        reports = ExploreService().reindex_all()
        after = ExploreService().index_counts()

    assert held == {"notes": 3, "photos": 1}
    assert {key: report["indexed"] for key, report in reports.items()} == {
        "notes": 2,
        "photos": 1,
    }
    assert after == {"notes": 2, "photos": 1}


def test_the_facets_go_under_their_groups_and_the_best_match_comes_first(
    test_app, notes_hub
):
    groups = [
        (group, [facet.key for facet in facets])
        for group, facets in ExploreService.facet_groups()
    ]

    assert groups == [
        (None, ["written"]),
        ("About the notes", ["topic", "pages", "reviewed"]),
        ("Reach", ["views"]),
    ]
    assert [sort.key for sort in ExploreService.sorts()] == [
        "relevance",
        "newest",
        "oldest",
        "longest",
    ]
    assert [source["key"] for source in ExploreService.sources()] == [
        "notes",
        "photos",
    ]


def test_each_result_is_shown_as_its_source_presents_it(test_app, notes_hub):
    """A source that presents its results (notes) is asked; one that does
    not (photos) shows what it stored. Each says its type and id."""
    with test_app.test_request_context("/"):
        answer = ExploreService().answer(ExploreRequest(query="pizza"))

    shown = {result["id"]: result for result in answer["results"]}
    assert set(shown) == {"note-1", "note-3", "photo-1"}
    assert shown["note-1"]["shown_by"] == "notes"
    assert shown["note-1"]["type"] == "notes"
    assert "shown_by" not in shown["photo-1"] and shown["photo-1"]["type"] == "photos"


def test_the_reindex_command_reports_each_source(test_app, notes_hub, engine):
    runner = CliRunner()
    with test_app.app_context():
        result = runner.invoke(reindex)
        again = runner.invoke(reset)

    assert result.exit_code == 0, result.output
    assert "notes" in result.output and "2 documents" in result.output
    assert "Reindexed the search of 2 sources." in result.output
    assert "Rebuilt the search of 2 sources." in again.output


def test_the_reindex_command_says_when_there_is_no_search(test_app, services):
    services.pop("SearchService")
    with test_app.app_context():
        result = CliRunner().invoke(reindex)

    assert result.exit_code != 0
    assert "This product has no search feature." in result.output


def test_the_seed_stands_without_a_search(test_app, services):
    services.pop("SearchService")
    with test_app.app_context():
        SearchIndexSeeder().run()
