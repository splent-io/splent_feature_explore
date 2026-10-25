"""Mustache is an npm dependency the feature's bundle ships (SD-01), and
nothing of it is vendored.

It was a copy in assets/vendor, which the legacy webpack.config.js aliased.
Bootstrap and the feather icons are the shell's: a peer, and a capability.
"""

import json
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[2]
ROOT = PACKAGE.parents[2]
FRONTEND = json.loads((ROOT / "frontend" / "package.json").read_text())


def test_mustache_is_a_dependency_of_frontend():
    assert FRONTEND["dependencies"] == {"mustache": "4.2.0"}
    assert FRONTEND["splent"]["entries"] == {"explore": "./js/scripts.js"}
    assert not (PACKAGE / "assets" / "js" / "webpack.config.js").exists()
    vendored = {
        p.name for p in (PACKAGE / "assets" / "vendor").rglob("*") if p.is_file()
    }
    assert vendored == {"orcid-id.svg"}


def test_bootstrap_and_the_icons_are_the_shells():
    assert FRONTEND["peerDependencies"] == {"bootstrap": "^5.2.0"}
    assert FRONTEND["splent"]["shell"] == {
        "bootstrap-css": "^5.2.0",
        "icons": "feather",
    }
    scripts = (PACKAGE / "assets" / "js" / "scripts.js").read_text()
    assert "import { Tooltip } from 'bootstrap';" in scripts
    assert "bootstrap.Tooltip" not in scripts
