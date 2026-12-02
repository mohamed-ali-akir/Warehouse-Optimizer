"""Interface en ligne de commande (`warehouse-optimizer --help`)."""

import typer

from warehouse_optimizer import __version__

app = typer.Typer(
    help="Warehouse Optimizer : simulation, routage et prévision.", no_args_is_help=True
)


@app.callback()
def main() -> None:
    """Warehouse Optimizer : simulation, routage et prévision."""


@app.command()
def version() -> None:
    """Affiche la version."""
    typer.echo(__version__)
