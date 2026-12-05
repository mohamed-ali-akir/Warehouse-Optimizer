"""CLI command ``warehouse-optimizer forecast-eval`` (registered in ``warehouse_optimizer.cli``).

Kept outside the ``forecast`` package: the business core does not depend on the CLI.
"""

import json
from enum import StrEnum
from functools import partial
from pathlib import Path
from typing import Annotated

import typer

from warehouse_optimizer.forecast.config import default_config, load_config
from warehouse_optimizer.forecast.data import load_dataset
from warehouse_optimizer.forecast.models import MODEL_NAMES, make_model
from warehouse_optimizer.forecast.report import build_report, format_table, plot_backtest
from warehouse_optimizer.forecast.validation import backtest
from warehouse_optimizer.paths import DOCS_IMG_DIR, RESULTS_DIR, resolve


class SourceOption(StrEnum):
    """Data source choices."""

    online_retail = "online_retail"
    synthetic = "synthetic"
    m5 = "m5"


def forecast_eval(
    *,
    source: Annotated[
        SourceOption | None,
        typer.Option(help="Source des données (par défaut : celle du fichier de configuration)."),
    ] = None,
    horizon: Annotated[
        int | None, typer.Option(min=1, max=90, help="Horizon de prévision en jours.")
    ] = None,
    folds: Annotated[
        int | None, typer.Option(min=1, help="Nombre de coupures de la validation temporelle.")
    ] = None,
    config: Annotated[
        Path | None,
        typer.Option(help="Fichier de configuration YAML (défaut : configs/forecast.yaml)."),
    ] = None,
    output: Annotated[Path, typer.Option(help="Fichier JSON des métriques.")] = RESULTS_DIR
    / "forecast_metrics.json",
    plot: Annotated[
        Path, typer.Option(help="Graphique PNG (réel vs prévisions, MAE par modèle).")
    ] = DOCS_IMG_DIR / "forecast_backtest.png",
) -> None:
    """Évalue les 3 modèles de prévision par validation temporelle (origine glissante)."""
    try:
        cfg = default_config() if config is None else load_config(resolve(config))
    except FileNotFoundError as exc:
        typer.secho(f"Configuration introuvable : {config}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except ValueError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    src = source.value if source is not None else cfg.source
    bt = cfg.backtest
    h = horizon or bt.horizon_days
    n_folds = folds or bt.folds

    typer.echo(f"Chargement des données ({src})…")
    try:
        dataset = load_dataset(
            src,
            seed=cfg.synthetic.seed,
            start=cfg.synthetic.start,
            days=cfg.synthetic.days,
            m5_dir=cfg.m5.raw_dir,
            m5_level=cfg.m5.level,
            cache_dir=cfg.m5.cache_dir,
        )
    except FileNotFoundError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc

    factories = {
        name: partial(
            make_model,
            name,
            horizon=h,
            seasonal_mean_weeks=cfg.models.seasonal_mean_weeks,
            lightgbm_params=cfg.models.lightgbm,
        )
        for name in MODEL_NAMES
    }
    typer.echo(
        f"Validation temporelle : {len(dataset.series_ids)} séries, horizon {h} jours, "
        f"{n_folds} coupures…"
    )
    try:
        result = backtest(
            dataset.history,
            factories,
            h,
            n_folds,
            step=bt.step_days,
            min_train_days=bt.min_train_days,
        )
    except ValueError as exc:
        typer.secho(f"Validation impossible : {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc

    report = build_report(result, dataset.history, cfg, src)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    plot_backtest(result, dataset.history, plot)

    typer.echo("")
    typer.echo(format_table(report))
    typer.echo("")
    typer.echo(f"Meilleur modèle (MAE) : {report['best_model']}")
    typer.echo(f"Métriques écrites dans {output}")
    typer.echo(f"Graphique écrit dans {plot}")
