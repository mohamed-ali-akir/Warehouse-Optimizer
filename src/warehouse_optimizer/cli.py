"""Interface en ligne de commande (`warehouse-optimizer --help`)."""

from __future__ import annotations

import csv
import statistics
from pathlib import Path
from typing import Annotated

import typer

from warehouse_optimizer import __version__
from warehouse_optimizer.paths import DEFAULT_WAREHOUSE_CONFIG, DOCS_IMG_DIR, resolve
from warehouse_optimizer.warehouse.layout import Warehouse, WarehouseConfigError
from warehouse_optimizer.warehouse.orders import OrderGenerator, observed_top_share
from warehouse_optimizer.warehouse.visualize import plot_plan

app = typer.Typer(
    help="Warehouse Optimizer : simulation, routage et prévision.", no_args_is_help=True
)

ConfigOpt = Annotated[Path, typer.Option("--config", "-c", help="Fichier YAML de l'entrepôt")]
DEFAULT_CONFIG = DEFAULT_WAREHOUSE_CONFIG


@app.callback()
def main() -> None:
    """Warehouse Optimizer : simulation, routage et prévision."""


def _load(config: Path) -> Warehouse:
    try:
        return Warehouse.from_yaml(resolve(config))
    except WarehouseConfigError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc


@app.command()
def version() -> None:
    """Affiche la version."""
    typer.echo(__version__)


@app.command()
def simulate(
    orders: Annotated[int, typer.Option(min=1, help="Nombre de commandes à générer")] = 1000,
    seed: Annotated[int, typer.Option(help="Graine aléatoire")] = 42,
    out: Annotated[
        Path | None, typer.Option(help="CSV de sortie (une ligne par ligne de commande)")
    ] = None,
    config: ConfigOpt = DEFAULT_CONFIG,
) -> None:
    """Génère des commandes réalistes et affiche leurs statistiques."""
    wh = _load(config)
    generated = OrderGenerator(wh, seed=seed).generate(orders)
    sizes = [len(o.lines) for o in generated]
    typer.echo(
        f"Entrepôt : {wh.config.name} — {len(wh.locations)} emplacements, "
        f"{wh.config.products.count} références"
    )
    typer.echo(
        f"Commandes : {len(generated)} | lignes/commande : moyenne "
        f"{statistics.mean(sizes):.1f}, médiane {statistics.median(sizes):.0f}, "
        f"min {min(sizes)}, max {max(sizes)}"
    )
    share = observed_top_share(generated, wh.config.products.count)
    typer.echo(
        f"Effet Pareto : 20 % des références = {share:.0%} des lignes "
        f"(théorique {wh.top_share():.0%})"
    )
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(["order_id", "line", "sku", "location_id", "quantity"])
            for order in generated:
                for i, line in enumerate(order.lines, start=1):
                    writer.writerow([order.id, i, line.sku, line.location_id, line.quantity])
        typer.echo(f"Écrit : {out}")


@app.command()
def plot(
    out: Annotated[Path, typer.Option(help="Image de sortie (.png ou .svg)")] = DOCS_IMG_DIR
    / "plan.png",
    order_index: Annotated[int, typer.Option(min=0, help="Commande à afficher (0 = aucune)")] = 1,
    seed: Annotated[int, typer.Option(help="Graine des commandes")] = 42,
    config: ConfigOpt = DEFAULT_CONFIG,
) -> None:
    """Dessine le plan de l'entrepôt et les emplacements d'une commande."""
    if out.suffix.lower() not in {".png", ".svg"}:
        typer.secho("Format non supporté : utilisez .png ou .svg", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)
    wh = _load(config)
    picks = []
    title = wh.config.name
    if order_index > 0:
        order = OrderGenerator(wh, seed=seed).generate(order_index)[-1]
        picks = order.locations(wh)
        title = f"{wh.config.name} — {order.id} ({len(order.lines)} lignes)"
    path = plot_plan(wh, out, picks=picks, title=title)
    typer.echo(f"Écrit : {path}")
