import logging

from splent_framework.seeders.BaseSeeder import BaseSeeder

from splent_io.splent_feature_explore.services import UvlhubSearchService

logger = logging.getLogger(__name__)


class SearchIndexSeeder(BaseSeeder):
    """Index the seeded datasets, so /explore finds them (uvlhub's seeding
    went through the worker and its reindex)."""

    def run(self):
        try:
            UvlhubSearchService().reindex_all()
        except Exception as exc:  # no Elasticsearch: the rest of the seed stands
            logger.warning("Search index not seeded: %s", exc)
