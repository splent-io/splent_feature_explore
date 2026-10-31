"""CLI commands contributed by splent_feature_explore (uvlhub's rosemary
elasticsearch:reset and elasticsearch:reindex).

Exposed under the ``feature:explore`` group::

    splent feature:explore reindex
    splent feature:explore reset

Both build again what the search holds of every public source, through the
search feature; reset is the same, kept for the scripts that call it.
"""

import click

from splent_io.splent_feature_explore.services import ExploreService, SearchUnavailable


def _reindex(verb: str) -> None:
    try:
        reports = ExploreService().reindex_all()
    except SearchUnavailable as error:
        raise click.ClickException(str(error)) from error
    for key, report in reports.items():
        indexed = report.get("indexed", 0) if isinstance(report, dict) else report
        click.echo(f"  {key:12} {indexed} documents")
    click.echo(click.style(f"{verb} the search of {len(reports)} sources.", fg="green"))


@click.command("reindex")
def reindex():
    """Builds again what the search holds of every public source."""
    _reindex("Reindexed")


@click.command("reset")
def reset():
    """The same as reindex: every source's index is dropped and built again."""
    _reindex("Rebuilt")


cli_commands = [reindex, reset]
