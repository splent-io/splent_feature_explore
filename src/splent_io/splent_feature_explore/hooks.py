"""Template hooks for splent_feature_explore.

- layout.head.css: explore's stylesheet, for the header search and the
  filters of the explore page,
- layout.header.menu: the header search box,
- layout.scripts: its script, which asks /search as the reader types,
- dataset.home.actions: the "Explore more datasets" link under the top
  datasets of the home page, a slot dataset opens for the features above it,
- admin.dashboard.cards: how many public datasets the search index holds,
  for an administrator, with a button that reindexes them (UXA-25).

The box and its script go with EXPLORE_HEADER_SEARCH = false, for a product
whose header has the catalog's search, which finds the datasets too (DC-1).

The "Explore" entry of the sidebar is no hook: init_feature registers it in
the framework's menu registry, and the shell draws it.
"""

from flask import render_template, url_for
from markupsafe import Markup
from splent_framework.hooks.template_hooks import register_template_hook
from splent_framework.managers.security_headers_manager import csp_nonce
from splent_framework.params import param


def explore_stylesheet():
    href = url_for("explore.assets", subfolder="css", filename="explore.css")
    return Markup('<link rel="stylesheet" href="{}">').format(href)


def _header_search_on() -> bool:
    return bool(param("explore", "EXPLORE_HEADER_SEARCH"))


def header_search():
    if not _header_search_on():
        return ""
    return render_template("hooks/header_search.html")


def explore_more_datasets():
    return render_template("hooks/home_explore_more.html")


def header_search_script():
    if not _header_search_on():
        return ""
    src = url_for("explore.assets", subfolder="js", filename="header_search.js")
    return Markup('<script src="{}" nonce="{}"></script>').format(src, csp_nonce())


register_template_hook("layout.head.css", explore_stylesheet)
register_template_hook("layout.header.menu", header_search)
register_template_hook("layout.scripts", header_search_script)
register_template_hook("dataset.home.actions", explore_more_datasets)


def search_index_card():
    """What the search holds of each public source, for an administrator,
    and a button that builds it again. Nothing when there is no search."""
    from flask_login import current_user

    from splent_io.splent_feature_explore.services import (
        ExploreService,
        SearchUnavailable,
    )

    if getattr(current_user, "role", None) != "admin":
        return ""
    service = ExploreService()
    try:
        search = service.search()
    except SearchUnavailable:
        return ""
    try:
        held = service.index_counts()
    except Exception:  # noqa: BLE001 - a node down must not break the panel
        held = None
    return render_template(
        "hooks/admin_index_card.html",
        held=held,
        sources=service.sources(),
        engine=search.available(),
    )


register_template_hook("admin.dashboard.cards", search_index_card)
