"""Signal handlers for splent_feature_explore: keep the index in step.

uvlhub's dataset routes and rating service called the indexer directly;
here the features announce their changes and the index follows. Best effort:
a search outage must never fail the change that triggered it.

Each change goes to the lineage of the dataset it names (D15): a version
published, edited or withdrawn can change which version the lineage shows,
so the lineage is indexed again, with its files. A vote changes only the
counts its document carries.
"""

import logging

from splent_framework.signals.signal_utils import connect_signal

logger = logging.getLogger(__name__)


def _service():
    from splent_io.splent_feature_explore.services import UvlhubSearchService

    return UvlhubSearchService()


def _quietly(action, what):
    try:
        action()
    except Exception as exc:
        logger.warning("Search index not updated for %s: %s", what, exc)


@connect_signal("dataset-rated", "splent_feature_explore")
def on_dataset_rated(sender, dataset, **kwargs):
    # rating announces a vote once per version of the lineage, and the
    # lineage has one document: it is indexed once, for its first version.
    if dataset.version_root().id != dataset.id:
        return
    _quietly(lambda: _service().index_dataset(dataset), f"dataset {dataset.id}")


@connect_signal("dataset-published", "splent_feature_explore")
def on_dataset_published(sender, dataset, **kwargs):
    _quietly(lambda: _service().index_lineage(dataset), f"dataset {dataset.id}")


@connect_signal("dataset-updated", "splent_feature_explore")
def on_dataset_updated(sender, dataset, **kwargs):
    # The files too: an edit can be the one that publishes a draft.
    _quietly(lambda: _service().index_lineage(dataset), f"dataset {dataset.id}")


@connect_signal("dataset-deleted", "splent_feature_explore")
def on_dataset_deleted(sender, dataset_id, **kwargs):
    _quietly(
        lambda: _service().delete_by_dataset_id(dataset_id), f"dataset {dataset_id}"
    )


@connect_signal("dataset-withdrawn", "splent_feature_explore")
def on_dataset_withdrawn(sender, dataset, **kwargs):
    # Its DOI answers with a tombstone now, so the search finds it no more,
    # nor its files (DL-2): its lineage shows the version before it, if
    # anyone may read one, or leaves the index.
    _quietly(lambda: _service().index_lineage(dataset), f"dataset {dataset.id}")
