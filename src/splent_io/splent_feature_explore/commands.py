"""CLI commands contributed by splent_feature_explore (uvlhub's rosemary
elasticsearch:reset and elasticsearch:reindex).

Exposed under the ``feature:explore`` group::

    splent feature:explore reindex
    splent feature:explore reset

A product without Elasticsearch, or with ELASTICSEARCH_ENABLED = false, has
no index to fill: both say so, and the search asks the database.
"""

import click

from splent_io.splent_feature_explore.services import SearchService


def _indexed():
    """The search service, or None, said, when there is no index."""
    service = SearchService()
    if service.engine is None:
        click.echo(
            click.style(
                "ℹ️  No search index (no Elasticsearch, or ELASTICSEARCH_ENABLED "
                "is false): the search asks the database.",
                fg="yellow",
            )
        )
        return None
    return service


@click.command("reindex")
def reindex():
    """Reindexes all datasets and hubfiles into the search index."""
    service = _indexed()
    if service is None:
        return
    datasets, hubfiles = service.reindex_all()
    click.echo(
        click.style(
            f"✅ Reindexed {datasets} datasets and {hubfiles} hubfiles.", fg="green"
        )
    )


@click.command("reset")
def reset():
    """Deletes and recreates the search index, then reindexes all documents."""
    service = _indexed()
    if service is None:
        return
    service.reset_index()
    datasets, hubfiles = service.reindex_all()
    click.echo(
        click.style(
            f"✅ Index recreated: {datasets} datasets and {hubfiles} hubfiles.",
            fg="green",
        )
    )


cli_commands = [reindex, reset]
