import logging

from splent_framework.seeders.BaseSeeder import BaseSeeder

from splent_io.splent_feature_explore.services import ExploreService

logger = logging.getLogger(__name__)


class SearchIndexSeeder(BaseSeeder):
    """Build the search of the seeded material, so /explore finds it."""

    def run(self):
        try:
            ExploreService().reindex_all()
        except Exception as exc:  # no search, or a node down: the seed stands
            logger.warning("Search not seeded: %s", exc)
