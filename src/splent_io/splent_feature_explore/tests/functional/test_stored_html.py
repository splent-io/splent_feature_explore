"""What a dataset's stored values can put on the explore page and in the
header search.

Any registered user writes a dataset's title, description, tags and authors,
and the search index hands them back to every visitor. The explore page
draws its results with Mustache, which escapes what it draws, and the
description, the one field that is markup, reaches the page only as the
search API cleaned it with the framework's sanitize_html. The header search
builds its rows from elements and text.

The page scripts run in node here, on the page's own templates or against a
stand-in for the page, since the suite has no browser.
"""

import json
import os
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

import pytest

from splent_io.splent_feature_explore.schema import SearchRequest
from splent_io.splent_feature_explore.services import SearchService

PACKAGE = Path(__file__).resolve().parents[2]
ASSETS = PACKAGE / "assets"
# The Mustache the page bundles, as npm installed it from frontend/'s lock.
NODE_MODULES = PACKAGE.parents[2] / "frontend" / "node_modules"
MUSTACHE = NODE_MODULES / "mustache" / "mustache.mjs"
HEADER_SEARCH_JS = ASSETS / "js" / "header_search.js"

DESCRIPTION = (
    "<p>Plain <strong>bold</strong> and <em>italic</em> text with "
    '<a href="https://example.org/docs">a link</a>.</p><ul><li>One item</li></ul>'
    '<script>document.title = "desc-script"</script>'
    '<img src="/static/photo.png" alt="A photo" onerror="alert(\'desc-onerror\')">'
    "<a href=\"javascript:alert('desc-js-link')\">A bad link</a>"
)
KEPT = (
    "<strong>bold</strong>",
    "<em>italic</em>",
    'href="https://example.org/docs"',
    "<li>One item</li>",
    "A bad link",
)
TITLE = "Title <script>zzts()</script><img src=x onerror=zzto()><a href=javascript:zztj()>t</a>"
TAG = "<script>zzgs()</script><img src=x onerror=zzgo()><a href=javascript:zzgj()>g</a>"
AUTHOR = "Ada <script>zzas()</script><img src=x onerror=zzao()><a href=javascript:zzaj()>a</a>"

# The code each hostile script would run, were it a script on the page.
HOSTILE_SCRIPTS = {'document.title = "desc-script"', "zzts()", "zzgs()", "zzas()"}
# What an event handler or a javascript: address would carry.
MARKERS = (
    "desc-onerror",
    "desc-js-link",
    "zzto",
    "zztj",
    "zzgo",
    "zzgj",
    "zzao",
    "zzaj",
)

# A search hit as the index holds it, every stored field hostile.
DATASET_HIT = {
    "type": "dataset",
    "id": 7,
    "dataset_id": 7,
    "title": TITLE,
    "description": DESCRIPTION,
    "tags": [TAG, "models"],
    "authors": [{"name": AUTHOR, "affiliation": "Lab", "orcid": None}],
    "authors_is_anonymous": False,
    "dataset_doi": "10.1234/stored",
    "doi": "10.1234/stored",
    "pid": "10.1234/stored",
    "pid_scheme": "doi",
    "identifier_label": "DOI",
    "landing_path": "/doi/10.1234/stored/",
    "url": "http://localhost/doi/10.1234/stored/",
    "publication_type_label": "Book",
    "created_at": "2026-10-21T10:00:00",
    "total_size_in_bytes": 1024,
    "likes": 0,
    "dislikes": 0,
}
HUBFILE_HIT = {
    "type": "hubfile",
    "id": 9,
    "filename": "model.uvl",
    "dataset_id": 7,
    "dataset_doi": "http://localhost/doi/10.1234/stored/",
    "doi": "10.1234/stored",
    "landing_path": "/doi/10.1234/stored/",
    "dataset_title": TITLE,
    "url": "/doi/10.1234/stored/files/model.uvl",
    "size_in_human_format": "1 KB",
}


class _Page(HTMLParser):
    """The elements of some markup, the scripts it would run and its text."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.elements = []
        self.running_scripts = []
        self.text = []
        self._script = None

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, {name: value or "" for name, value in attrs}))
        if tag == "script":
            self._script = []

    def handle_endtag(self, tag):
        if tag == "script" and self._script is not None:
            self.running_scripts.append("".join(self._script))
            self._script = None

    def handle_data(self, data):
        (self._script if self._script is not None else self.text).append(data)


def _read(html):
    page = _Page()
    page.feed(html)
    page.close()
    return page


def _runs_script(url):
    return re.sub(r"[\x00-\x20]", "", url).lower().startswith("javascript:")


def assert_inert(html):
    page = _read(html)
    for script in page.running_scripts:
        assert script.strip() not in HOSTILE_SCRIPTS, f"it runs {script!r}"
    for tag, attributes in page.elements:
        for name, value in attributes.items():
            if any(marker in value for marker in MARKERS):
                assert not name.startswith("on"), f"<{tag} {name}> runs {value!r}"
                assert not _runs_script(value), f"<{tag} {name}> is {value!r}"


def _Engine(*hits):
    """Answers every search with the given hits, as the index holds them."""
    from conftest import FakeEngine  # noqa: E402 - the tests' own helper

    return FakeEngine(hits=list(hits))


def _node():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    return node


def _run_node(*args):
    result = subprocess.run(
        [_node(), *map(str, args)],
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "NODE_OPTIONS": ""},
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


# ── The search answers ──────────────────────────────────────────────────────


def test_a_search_answers_with_a_cleaned_description(test_app):
    service = SearchService(engine=_Engine(DATASET_HIT))

    # A search is answered in a request, whose host its addresses are at.
    with test_app.test_request_context("/"):
        (result,), _ = service.search(SearchRequest(query="models"))

    for kept in KEPT:
        assert kept in result["description"]
    assert "desc-script" not in result["description"]
    assert_inert(result["description"])
    # The plain text fields are data, which the page escapes as it draws them.
    assert result["title"] == TITLE


@pytest.mark.parametrize("endpoint", ["/api/v1/search?q=models", "/search?q=models"])
def test_the_search_endpoints_send_the_cleaned_description(test_client, endpoint):
    with patch(
        "splent_io.splent_feature_explore.services.search_engine",
        return_value=_Engine(DATASET_HIT),
    ):
        response = test_client.get(endpoint)

    assert response.status_code == 200
    # Both answer {results, total} (DC-1).
    (result,) = response.get_json()["results"]
    assert "<strong>bold</strong>" in result["description"]
    assert_inert(result["description"])


# ── The explore page ────────────────────────────────────────────────────────

# Renders a Mustache template of the explore page for one result, with the
# Mustache the page bundles and the tags it sets.
_MUSTACHE_HARNESS = r"""
import { readFileSync } from "fs";
import { pathToFileURL } from "url";
const [mustachePath, templatePath, resultPath] = process.argv.slice(2);
const { default: Mustache } = await import(pathToFileURL(mustachePath).href);
Mustache.tags = ["[[", "]]"];
const template = readFileSync(templatePath, "utf8");
const result = JSON.parse(readFileSync(resultPath, "utf8"));
process.stdout.write(Mustache.render(template, result));
"""


def _template(test_client, template_id):
    body = test_client.get("/explore").get_data(as_text=True)
    match = re.search(
        rf'<script id="{template_id}" type="x-tmpl-mustache">(.*?)</script>',
        body,
        re.S,
    )
    assert match, f"the page has no {template_id}"
    return match.group(1)


def _render(test_client, tmp_path, template_id, result):
    if not MUSTACHE.is_file():
        pytest.skip("frontend/node_modules is not installed (splent feature:compile)")
    harness = tmp_path / "harness.mjs"
    harness.write_text(_MUSTACHE_HARNESS)
    template = tmp_path / "template.html"
    template.write_text(_template(test_client, template_id))
    data = tmp_path / "result.json"
    data.write_text(json.dumps(result))
    return _run_node(harness, MUSTACHE, template, data)


def test_a_dataset_result_draws_every_stored_field_escaped(test_client, tmp_path):
    # The raw hit, as an index built before descriptions were cleaned holds
    # it: the card must not carry the description as markup either.
    html = _render(test_client, tmp_path, "result-template", DATASET_HIT)

    assert_inert(html)
    text = "".join(_read(html).text)
    for field in (TITLE, TAG, AUTHOR):
        assert field in text
    assert "desc-script" not in html
    # The slot the page fills with the description the API cleaned.
    assert re.search(r"<div [^>]*data-result-description[^>]*></div>", html)


def test_a_dataset_result_copies_its_doi_without_an_inline_handler(
    test_client, tmp_path
):
    html = _render(test_client, tmp_path, "result-template", DATASET_HIT)

    assert 'data-copy-target="dataset_doi_7"' in html
    assert not any(
        name.startswith("on")
        for _, attributes in _read(html).elements
        for name in attributes
    )


def test_a_dataset_result_names_its_identifier_as_the_document_does(
    test_client, tmp_path
):
    local = {**DATASET_HIT, "identifier_label": "ID", "dataset_doi": None}

    with_doi = _render(test_client, tmp_path, "result-template", DATASET_HIT)
    with_id = _render(test_client, tmp_path, "result-template", local)

    assert ">DOI</span>" in with_doi and 'title="Copy DOI"' in with_doi
    assert ">ID</span>" in with_id and 'title="Copy ID"' in with_id
    assert ">DOI</span>" not in with_id and "Copy DOI" not in with_id


def test_a_file_result_draws_its_dataset_title_escaped(test_client, tmp_path):
    html = _render(test_client, tmp_path, "hubfile-template", HUBFILE_HIT)

    assert_inert(html)
    assert TITLE in "".join(_read(html).text)


# ── The header search ───────────────────────────────────────────────────────

# Runs header_search.js against a stand-in for the page that records every
# string given to innerHTML, answers /search with the hits in argv[3], as
# {results, total} the way /search does (DC-1), and
# prints what the results list holds once the reader has typed and whether
# the page says nothing was found. feather is a stand-in too, whose icons
# are a marked SVG.
_HEADER_SEARCH_HARNESS = r"""
const fs = require("fs");
const vm = require("vm");
const markup = [];

class FakeElement {
    constructor(tag) {
        this.tagName = String(tag).toUpperCase();
        this.childNodes = [];
        this.attributes = {};
        this.className = "";
        this.style = {};
        this.listeners = {};
        const classes = new Set();
        this.classList = {
            add: (...names) => names.forEach((name) => classes.add(name)),
            remove: (...names) => names.forEach((name) => classes.delete(name)),
            contains: (name) => classes.has(name),
        };
    }
    append(...nodes) {
        for (const node of nodes) this.childNodes.push(typeof node === "string" ? { text: node } : node);
    }
    appendChild(node) { this.childNodes.push(node); return node; }
    replaceChildren(...nodes) { this.childNodes = []; this.append(...nodes); }
    setAttribute(name, value) { this.attributes[name] = String(value); }
    getAttribute(name) { return name in this.attributes ? this.attributes[name] : null; }
    addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); }
    get textContent() {
        return this.childNodes.map((node) => (node.text !== undefined ? node.text : node.textContent)).join("");
    }
    set textContent(value) { this.childNodes = [{ text: String(value) }]; }
    get innerHTML() { return this.html || ""; }
    set innerHTML(value) { markup.push(String(value)); this.html = String(value); this.childNodes = []; }
    insertAdjacentHTML(position, value) { markup.push(String(value)); }
    toJSON() {
        return { tag: this.tagName.toLowerCase(), class: this.className, attributes: this.attributes, children: this.childNodes };
    }
}

const input = new FakeElement("input");
input.value = "";
const parts = {
    "[data-search-input]": input,
    "[data-search-results]": new FakeElement("div"),
    "[data-search-list]": new FakeElement("div"),
    "[data-search-empty]": new FakeElement("div"),
    "[data-search-menu]": new FakeElement("div"),
};
const search = new FakeElement("div");
search.querySelector = (selector) => parts[selector] || null;
const listeners = {};
const document = {
    createElement: (tag) => new FakeElement(tag),
    addEventListener: (type, fn) => (listeners[type] = listeners[type] || []).push(fn),
    querySelector: (selector) => (selector === "[data-search]" ? search : null),
    getElementById: () => null,
};
const feather = { icons: {} };
for (const name of ["folder", "file"]) {
    feather.icons[name] = { toSvg: () => `<svg data-icon="${name}"></svg>` };
}
const hits = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const context = vm.createContext({
    document,
    window: { feather, location: { assign() {} }, addEventListener() {} },
    console: { log() {}, error() {} },
    fetch: async () => ({
        ok: true,
        json: async () => ({ results: hits, total: hits.length }),
    }),
    setTimeout: (fn) => { fn(); return 0; },
    clearTimeout() {},
    AbortController,
});
vm.runInContext(fs.readFileSync(process.argv[2], "utf8"), context);
(listeners.DOMContentLoaded || []).forEach((fn) => fn());
input.value = "models";
(input.listeners.input || []).forEach((fn) => fn({ target: input }));
setImmediate(() => setImmediate(() => setImmediate(() => {
    const list = parts["[data-search-list]"];
    const empty = !parts["[data-search-empty]"].classList.contains("d-none");
    process.stdout.write(JSON.stringify({ markup, rows: list.childNodes, empty }));
})));
"""


def _header_search(tmp_path, *hits):
    harness = tmp_path / "harness.js"
    harness.write_text(_HEADER_SEARCH_HARNESS)
    data = tmp_path / "hits.json"
    data.write_text(json.dumps(list(hits)))
    return json.loads(_run_node(harness, HEADER_SEARCH_JS, data))


def _walk(node):
    yield node
    for child in node.get("children", []):
        yield from _walk(child)


def _text(node):
    if "text" in node:
        return node["text"]
    return "".join(_text(child) for child in node.get("children", []))


def test_the_header_search_draws_stored_titles_as_text(tmp_path):
    drawn = _header_search(tmp_path, DATASET_HIT, HUBFILE_HIT)

    # No stored value went in as markup: the only markup is feather's icons.
    assert drawn["markup"] == [
        '<svg data-icon="folder"></svg>',
        '<svg data-icon="file"></svg>',
    ]
    dataset_row, file_row = drawn["rows"]
    # Each row is one link, a dropdown item the arrow keys reach, with the
    # title as its first line.
    links = [node for node in _walk(dataset_row) if node.get("tag") == "a"]
    assert links == [dataset_row]
    assert "dropdown-item" in dataset_row["class"].split()
    assert dataset_row["attributes"]["href"] == "/doi/10.1234/stored/"
    text = dataset_row["children"][1]
    assert _text(text["children"][0]) == TITLE
    assert "DOI 10.1234/stored" in _text(dataset_row)
    assert f"In {TITLE}" in _text(file_row)
    tags = {node.get("tag") for row in drawn["rows"] for node in _walk(row)}
    assert not tags & {"img", "script"}


def test_the_header_search_names_an_identifier_of_the_hubs_own_an_id(tmp_path):
    """A dataset published on the hub has no DOI: its row says ID and opens
    its landing, never /doi/ nor nowhere."""
    local = {
        **DATASET_HIT,
        "dataset_doi": None,
        "doi": None,
        "pid": "01JBX0K3Q8ZV5N6W2D4H7T9R1C",
        "pid_scheme": "local",
        "identifier_label": "ID",
        "landing_path": "/records/01JBX0K3Q8ZV5N6W2D4H7T9R1C/",
    }

    [row] = _header_search(tmp_path, local)["rows"]

    assert row["attributes"]["href"] == "/records/01JBX0K3Q8ZV5N6W2D4H7T9R1C/"
    assert "ID 01JBX0K3Q8ZV5N6W2D4H7T9R1C" in _text(row)
    assert "DOI" not in _text(row)


def test_the_header_search_says_when_nothing_was_found(tmp_path):
    # /search answers {results, total}: with no results the page says
    # nothing was found rather than show an empty list.
    drawn = _header_search(tmp_path)

    assert drawn["rows"] == []
    assert drawn["empty"] is True

    drawn = _header_search(tmp_path, DATASET_HIT)

    assert len(drawn["rows"]) == 1
    assert drawn["empty"] is False
