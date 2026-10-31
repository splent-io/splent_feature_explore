from flask_babel import lazy_gettext as _l
from splent_framework.blueprints.base_blueprint import create_blueprint
from splent_framework.nav.menu_registry import register_menu_item
from splent_framework.services.service_locator import register_service

from splent_io.splent_feature_explore.services import ExploreService

explore_bp = create_blueprint(__name__)


def init_feature(app):
    register_service(app, "ExploreService", ExploreService)
    # Its name up to 0.5.0, which uvl's seeder asks for to reindex.
    register_service(app, "UvlhubSearchService", ExploreService)
    register_menus()


def register_menus():
    """Explore's entry in the application shell's sidebar, first in the site
    section, which visitors and accounts see alike."""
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
