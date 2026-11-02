"""The tag cloud of Explore: each tag as large as how much the hub holds."""

from flask import render_template
from werkzeug.datastructures import MultiDict


def _cloud(test_app, found, **args):
    with test_app.test_request_context("/explore"):
        return render_template(
            "explore/_tag_cloud.html",
            counts={"tags": found},
            args=MultiDict(args),
        )


def test_each_tag_weighs_what_it_holds_and_filters(test_app):
    html = _cloud(
        test_app,
        [
            {"value": "big", "label": "big", "count": 8},
            {"value": "small", "label": "small", "count": 1},
        ],
    )

    assert "explore-tag-weight-4" in html
    assert "explore-tag-weight-1" in html
    assert "/explore?tags=big" in html
    assert html.index(">big<") < html.index(">small<")


def test_the_chosen_tag_is_marked(test_app):
    html = _cloud(
        test_app,
        [
            {"value": "a", "label": "a", "count": 2},
            {"value": "b", "label": "b", "count": 1},
        ],
        tags="b",
    )

    assert html.count('aria-current="true"') == 1


def test_one_tag_makes_no_cloud(test_app):
    assert "explore-tag-cloud" not in _cloud(
        test_app, [{"value": "a", "label": "a", "count": 2}]
    )
    assert "explore-tag-cloud" not in _cloud(test_app, [])
