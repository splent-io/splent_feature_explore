"""Template hooks for splent_feature_explore.

- layout.sidebar.top: uvlhub's "Explore" link, first in the sidebar,
- layout.header.menu: the header search box,
- layout.scripts: its script, which asks /search as the reader types,
- dataset.home.actions: the "Explore more datasets" link under the top
  datasets of the home page, a slot dataset opens for the features above it.
"""

from flask import render_template, request, url_for

from splent_framework.hooks.template_hooks import register_template_hook


def explore_sidebar_link():
    active = "active" if request.endpoint == "explore.index" else ""
    return f"""
    <div class="menu-item">
        <a class="menu-link {active}" href="{url_for("explore.index")}">
            <span class="menu-icon">
                <i class="ki-duotone ki-magnifier fs-2">
                    <span class="path1"></span>
                    <span class="path2"></span>
                </i>
            </span>
            <span class="menu-title">Explore</span>
        </a>
    </div>
    """


def header_search():
    return render_template("hooks/header_search.html")


def explore_more_datasets():
    return render_template("hooks/home_explore_more.html")


def header_search_script():
    src = url_for("explore.assets", subfolder="js", filename="header_search.js")
    return f'<script src="{src}"></script>'


register_template_hook("layout.sidebar.top", explore_sidebar_link, order=10)
register_template_hook("layout.header.menu", header_search)
register_template_hook("layout.scripts", header_search_script)
register_template_hook("dataset.home.actions", explore_more_datasets)
