"""Explore names no kind of material.

Its contract requires the search feature and icons, not dataset nor
hubfile: a hub of anything explores the public sources its features
register. A Python module that imported one of them, or a template that
included one of theirs, would break the page of every hub without it (a
TemplateNotFound on /explore), and nothing in a hub that has them would
show it. This guard reads the feature itself, leaving out its tests, whose
fixtures make a hub's data.
"""

import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[2]
TEMPLATES = PACKAGE / "templates"

MATERIAL = re.compile(r"splent_feature_(?:dataset|hubfile)\b")
# A template named by a string: include, import, from and extends.
NAMED = re.compile(r"{%-?\s*(?:include|import|from|extends)\s+[\"']([^\"']+)[\"']")


def _own(suffix):
    return sorted(
        path
        for path in PACKAGE.rglob(f"*{suffix}")
        if "tests" not in path.relative_to(PACKAGE).parts
        and "__pycache__" not in path.parts
    )


def test_its_modules_import_no_feature_of_material():
    found = [
        f"{path.relative_to(PACKAGE)}:{text.count(chr(10), 0, match.start()) + 1}"
        for path in _own(".py")
        for text in [path.read_text(encoding="utf-8")]
        for match in MATERIAL.finditer(text)
    ]

    assert not found, "explore imports a feature of material:\n" + "\n".join(found)


def test_its_templates_name_only_its_own():
    """Each source's card comes from the registry ({% include source.card %}),
    never by a name written here."""
    own = {path.relative_to(TEMPLATES).as_posix() for path in TEMPLATES.rglob("*.html")}
    found = [
        f"{path.relative_to(PACKAGE)}: {name}"
        for path in _own(".html")
        for name in NAMED.findall(path.read_text(encoding="utf-8"))
        if name not in own
    ]

    assert "explore/index.html" in own
    assert not found, "explore names another feature's template:\n" + "\n".join(found)
