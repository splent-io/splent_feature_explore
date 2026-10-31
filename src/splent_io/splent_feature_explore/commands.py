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


#: Said when there is no search engine, so a script that wanted the engine's
#: index built (a migration's) can tell it was not.
NO_ENGINE = "No search engine: the search reads the database, no index was built."


def _reindex(verb: str) -> None:
    service = ExploreService()
    try:
        engine = service.search().available()
        reports = service.reindex_all()
    except SearchUnavailable as error:
        raise click.ClickException(str(error)) from error
    for key, report in reports.items():
        indexed = report.get("indexed", 0) if isinstance(report, dict) else report
        click.echo(f"  {key:12} {indexed} documents")
    if not engine:
        click.echo(NO_ENGINE)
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
