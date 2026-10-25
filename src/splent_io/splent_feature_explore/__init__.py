from flask_babel import lazy_gettext as _l
from splent_framework.blueprints.base_blueprint import create_blueprint
from splent_framework.nav.menu_registry import register_menu_item
from splent_framework.services.service_locator import register_service

from splent_io.splent_feature_explore.services import SearchService

explore_bp = create_blueprint(__name__)


def init_feature(app):
    from splent_io.splent_feature_explore import search_source

    register_service(app, "SearchService", SearchService)
    # Its name up to 0.5.0, which uvl's seeder asks for: it goes in the next
    # minor.
    register_service(app, "UvlhubSearchService", SearchService)
    register_menus()
    # The datasets, for the catalog's search when the product installs it
    # (DC-1). The registry is the framework's, so nothing here needs search.
    search_source.register()


def register_menus():
    """Explore's entry in the application shell's sidebar.

    First in the site section, which visitors and accounts see alike. It
    replaces the layout.sidebar.top hook that drew the link in the markup
    of uvlhub's previous shell: only uvlhub composes explore, so there is
    no minor that keeps both.
    """
    register_menu_item(
        "explore",
        _l("Explore"),
        endpoint="explore.index",
        icon="search",
        section="site",
        order=10,
    )


def inject_context_vars(app):
    return {}
