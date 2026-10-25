"""explore without Elasticsearch: elasticsearch is a feature it works with,
not one it needs. It asks for its service by name (search_engine), so no
module of it imports the feature, and a product without it searches its
database (database_search.py)."""

import re
import subprocess
import sys
import tomllib
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[2]

IMPORTED = re.compile(r"(?:from|import)\s+splent_io\.splent_feature_elasticsearch")


def _contract() -> dict:
    for folder in PACKAGE.parents:
        pyproject = folder / "pyproject.toml"
        if pyproject.is_file():
            data = tomllib.loads(pyproject.read_text())
            if data.get("project", {}).get("name") == "splent_feature_explore":
                return data["tool"]["splent"]["contract"]
    raise AssertionError("no pyproject.toml of splent_feature_explore above it")


def test_the_contract_works_with_elasticsearch_and_does_not_require_it():
    requires = _contract()["requires"]

    assert not any(entry.startswith("elasticsearch") for entry in requires["features"])
    assert "elasticsearch" in requires["features_optional"]


def test_no_module_imports_elasticsearch():
    named = [
        str(path.relative_to(PACKAGE))
        for path in sorted(PACKAGE.rglob("*.py"))
        if "tests" not in path.relative_to(PACKAGE).parts
        and IMPORTED.search(path.read_text())
    ]

    assert named == []


def test_the_feature_imports_without_elasticsearch():
    """None in sys.modules makes every import of elasticsearch fail, as in a
    product without it: every module still imports, and outside an app
    there is no engine to ask."""
    code = (
        "import sys\n"
        "sys.modules['splent_io.splent_feature_elasticsearch'] = None\n"
        "import splent_io.splent_feature_explore\n"
        "from splent_io.splent_feature_explore import (\n"
        "    commands, database_search, facets, hooks, routes, schema,\n"
        "    search_source, seeders, services, signals,\n"
        ")\n"
        "print(services.search_engine())\n"
    )

    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=300
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.split()[-1] == "None"


def test_the_engine_is_the_products_elasticsearch_while_it_is_on(test_app, monkeypatch):
    from splent_io.splent_feature_explore.services import search_engine

    class On:
        enabled = True

    class Off:
        enabled = False

    with test_app.app_context():
        monkeypatch.setitem(test_app.splent_services, "ElasticsearchService", On)
        assert isinstance(search_engine(), On)
        # ELASTICSEARCH_ENABLED = false
        monkeypatch.setitem(test_app.splent_services, "ElasticsearchService", Off)
        assert search_engine() is None
        # No splent_feature_elasticsearch in the product.
        monkeypatch.delitem(test_app.splent_services, "ElasticsearchService")
        assert search_engine() is None
