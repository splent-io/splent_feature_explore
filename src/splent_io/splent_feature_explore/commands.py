"""CLI commands contributed by splent_feature_explore (uvlhub's rosemary
elasticsearch:reset and elasticsearch:reindex).

Exposed under the ``feature:explore`` group::

    splent feature:explore reindex
    splent feature:explore reset
"""

import click

from splent_io.splent_feature_explore.services import SearchService


@click.command("reindex")
def reindex():
    """Reindexes all datasets and hubfiles into the search index."""
    datasets, hubfiles = SearchService().reindex_all()
    click.echo(
        click.style(
            f"✅ Reindexed {datasets} datasets and {hubfiles} hubfiles.", fg="green"
        )
    )


@click.command("reset")
def reset():
    """Deletes and recreates the search index, then reindexes all documents."""
    service = SearchService()
    service.reset_index()
    datasets, hubfiles = service.reindex_all()
    click.echo(
        click.style(
            f"✅ Index recreated: {datasets} datasets and {hubfiles} hubfiles.",
            fg="green",
        )
    )


cli_commands = [reindex, reset]
