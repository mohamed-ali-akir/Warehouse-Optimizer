"""Interface en ligne de commande (`warehouse-optimizer --help`)."""

from __future__ import annotations

import csv
import json
import statistics
from pathlib import Path
from typing import Annotated

import typer

from warehouse_optimizer import __version__
from warehouse_optimizer.cli_forecast import forecast_eval
from warehouse_optimizer.paths import (
    DEFAULT_WAREHOUSE_CONFIG,
    DOCS_IMG_DIR,
    RESULTS_DIR,
    resolve,
)
from warehouse_optimizer.routing import METHOD_LABELS, METHODS, RoutingProblem
from warehouse_optimizer.routing.benchmark import BenchmarkParams, run_benchmark
from warehouse_optimizer.routing.naive import solve_naive
from warehouse_optimizer.routing.ortools_tsp import solve_ortools
from warehouse_optimizer.routing.report import METHOD_COLORS, write_charts
from warehouse_optimizer.routing.sshape import solve_sshape
from warehouse_optimizer.warehouse.layout import Warehouse, WarehouseConfigError
from warehouse_optimizer.warehouse.orders import OrderGenerator, observed_top_share
from warehouse_optimizer.warehouse.visualize import RouteDrawing, plot_comparison, plot_plan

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


@app.command()
def route(
    order_index: Annotated[
        int, typer.Option(min=1, help="Numéro de la commande (1 = première)")
    ] = 1,
    seed: Annotated[int, typer.Option(help="Graine des commandes")] = 42,
    time_limit_ms: Annotated[int, typer.Option(min=1, help="Temps alloué à OR-Tools")] = 200,
    out: Annotated[Path, typer.Option(help="Image comparative (.png ou .svg)")] = DOCS_IMG_DIR
    / "route_comparison.png",
    config: ConfigOpt = DEFAULT_CONFIG,
) -> None:
    """Compare les 3 méthodes sur une commande et dessine les trajets côte à côte."""
    if out.suffix.lower() not in {".png", ".svg"}:
        typer.secho("Format non supporté : utilisez .png ou .svg", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)
    wh = _load(config)
    order = OrderGenerator(wh, seed=seed).generate(order_index)[-1]
    picks = order.locations(wh)
    problem = RoutingProblem(wh, picks)
    routes = {
        "naive": solve_naive(problem),
        "sshape": solve_sshape(problem),
        "ortools": solve_ortools(problem, time_limit_ms),
    }
    naive = routes["naive"].distance_m
    for m, r in routes.items():
        gain = 100 * (1 - r.distance_m / naive) if naive else 0.0
        typer.echo(
            f"{METHOD_LABELS[m]:<30} {r.distance_m:8.1f} m  gain {gain:5.1f} %  "
            f"{r.compute_time_ms:8.2f} ms"
        )
    drawings = [
        RouteDrawing(f"{METHOD_LABELS[m]} — {r.distance_m:.0f} m", r.path, METHOD_COLORS[m])
        for m, r in routes.items()
    ]
    title = f"{order.id} : {len(order.lines)} lignes, {len({p.aisle for p in picks})} allées"
    typer.echo(f"Écrit : {plot_comparison(wh, out, picks, drawings, title)}")


@app.command()
def benchmark(
    orders: Annotated[int, typer.Option(min=1, help="Nombre de commandes simulées")] = 1000,
    seed: Annotated[int, typer.Option(help="Graine des commandes")] = 42,
    time_limit_ms: Annotated[int, typer.Option(min=1, help="Temps OR-Tools par tournée")] = 100,
    batch_size: Annotated[int, typer.Option(min=1, help="Commandes par tournée groupée")] = 4,
    workers: Annotated[
        int, typer.Option(min=1, help="Processus parallèles")
    ] = BenchmarkParams().workers,
    out_dir: Annotated[Path, typer.Option(help="Dossier des résultats JSON/CSV")] = RESULTS_DIR,
    charts_dir: Annotated[Path, typer.Option(help="Dossier des graphiques")] = DOCS_IMG_DIR,
    config: ConfigOpt = DEFAULT_CONFIG,
) -> None:
    """Compare naïf, S-shape et OR-Tools sur N commandes ; sauvegarde résultats et graphiques."""
    wh = _load(config)
    params = BenchmarkParams(orders, seed, time_limit_ms, batch_size=batch_size, workers=workers)
    typer.echo(f"Benchmark : {orders} commandes, OR-Tools {time_limit_ms} ms, {workers} processus…")
    summary, results = run_benchmark(wh, params)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "benchmark.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    with (out_dir / "benchmark_orders.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            [
                "order_id",
                "lines",
                "aisles",
                *(f"{m}_m" for m in METHODS),
                "exact_m",
                *(f"{m}_ms" for m in METHODS),
            ]
        )
        for r in results:
            writer.writerow(
                [
                    r.order_id,
                    r.n_lines,
                    r.n_aisles,
                    *(round(r.distance_m[m], 2) for m in METHODS),
                    "" if r.exact_m is None else round(r.exact_m, 2),
                    *(round(r.time_ms[m], 3) for m in METHODS),
                ]
            )
    charts = write_charts(summary, charts_dir)
    for m in METHODS:
        s = summary["methods"][m]
        typer.echo(
            f"{s['label']:<30} {s['mean_distance_m']:8.1f} m/commande  {s['mean_time_ms']:8.2f} ms"
        )
    g = summary["gains_pct"]
    typer.echo(
        f"Gain OR-Tools : {g['ortools_vs_naive']} % vs naïf, {g['ortools_vs_sshape']} % vs S-shape"
    )
    gap = summary["optimality_gap"]
    if gap["orders_checked"]:
        typer.echo(
            f"Écart à l'optimum (Held-Karp, {gap['orders_checked']} petites commandes) : "
            f"OR-Tools {gap['ortools_mean_gap_pct']} %, S-shape {gap['sshape_mean_gap_pct']} %"
        )
    b = summary["batching"]
    typer.echo(
        f"Batching par {b['batch_size']} : {b['seed']['gain_vs_single_pct']} % "
        f"(similarité d'allées), {b['fcfs']['gain_vs_single_pct']} % (FCFS)"
    )
    typer.echo(f"Écrit : {out_dir / 'benchmark.json'}, {', '.join(str(c) for c in charts)}")


# --- J4 : prévision de la demande ---
app.command("forecast-eval")(forecast_eval)
