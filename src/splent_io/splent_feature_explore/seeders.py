import logging

from splent_framework.seeders.BaseSeeder import BaseSeeder

from splent_io.splent_feature_explore.services import SearchService

logger = logging.getLogger(__name__)


class SearchIndexSeeder(BaseSeeder):
    """Index the seeded datasets, so /explore finds them (uvlhub's seeding
    went through the worker and its reindex). A product without an index
    has nothing to fill: its search asks the database."""

    def run(self):
        try:
            SearchService().reindex_all()
        except Exception as exc:  # a node down: the rest of the seed stands
            logger.warning("Search index not seeded: %s", exc)
