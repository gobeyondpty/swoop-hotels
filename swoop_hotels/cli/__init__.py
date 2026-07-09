"""swoop-hotels CLI — search Google Travel Hotels from the terminal."""

import click

from .. import __version__
from .commands import hotel_prices_cmd, hotel_reviews_cmd, hotels_cmd


@click.group(invoke_without_command=True)
@click.version_option(version=__version__, prog_name="swoop-hotels")
@click.pass_context
def main(ctx: click.Context) -> None:
    """swoop-hotels — search Google Travel Hotels from the terminal.

    A sibling to swoop-flights; reuses its RPC core and adds the hotels surface.
    """
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


main.add_command(hotels_cmd)      # "search"
main.add_command(hotel_prices_cmd)  # "prices"
main.add_command(hotel_reviews_cmd)  # "reviews"
