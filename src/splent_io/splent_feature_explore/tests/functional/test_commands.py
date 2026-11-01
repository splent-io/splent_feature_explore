"""feature:explore reset says when it built no index.

Without a search engine the search reads the database and reset goes
through, so a script that wanted the engine's index (the migration to 3.0)
read a success. It now says so in a line of its own.
"""

from splent_io.splent_feature_explore.commands import NO_ENGINE, reset
from splent_io.splent_feature_explore.services import ExploreService


def test_reset_without_an_engine_says_no_index_was_built(test_app, monkeypatch):
    runner = test_app.test_cli_runner()
    with test_app.app_context():
        # No engine, as in a product without Elasticsearch or with it off,
        # whatever the product running the tests has.
        search = ExploreService().search()
        monkeypatch.setattr(type(search), "available", lambda self: False)
        result = runner.invoke(reset)
    assert result.exit_code == 0, result.output
    assert NO_ENGINE in result.output
