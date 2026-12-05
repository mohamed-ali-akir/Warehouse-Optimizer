import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from warehouse_optimizer.cli import app

SMALL_CONFIG = """
source: synthetic
synthetic:
  days: 200
  start: 2024-01-01
backtest:
  horizon_days: 7
  folds: 2
  min_train_days: 120
models:
  lightgbm:
    n_estimators: 20
    num_leaves: 7
"""

runner = CliRunner()


@pytest.fixture
def small_config(tmp_path: Path) -> Path:
    path = tmp_path / "forecast.yaml"
    path.write_text(SMALL_CONFIG, encoding="utf-8")
    return path


def _args(tmp_path: Path, config: Path, *extra: str) -> list[str]:
    return [
        "forecast-eval",
        "--config",
        str(config),
        "--output",
        str(tmp_path / "out" / "metrics.json"),
        "--plot",
        str(tmp_path / "img" / "forecast.png"),
        *extra,
    ]


def test_forecast_eval_writes_json_and_png(tmp_path: Path, small_config: Path) -> None:
    result = runner.invoke(app, _args(tmp_path, small_config))
    assert result.exit_code == 0, result.output
    assert "LightGBM" in result.output
    assert "Meilleur modèle" in result.output
    report = json.loads((tmp_path / "out" / "metrics.json").read_text(encoding="utf-8"))
    assert report["source"] == "synthetic"
    assert report["params"]["horizon_days"] == 7
    assert report["params"]["folds"] == 2
    assert len(report["cutoffs"]) == 2
    assert set(report["models"]) == {"naive_last_week", "seasonal_mean", "lightgbm"}
    block = report["models"]["lightgbm"]
    assert set(block["overall"]) == {"mae", "rmse", "mape", "wape"}
    assert set(block["per_series"]) == set(report["data"]["series"])
    assert len(block["per_fold"]) == 2
    assert report["best_model"] in report["models"]
    assert report["mae_gain_vs_naive_pct"]["naive_last_week"] == 0
    assert report["data"]["n_days"] == 200
    png = tmp_path / "img" / "forecast.png"
    assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_forecast_eval_defaults_to_online_retail(tmp_path: Path) -> None:
    cfg = tmp_path / "forecast.yaml"
    cfg.write_text(
        "backtest:\n  horizon_days: 7\n  folds: 2\nmodels:\n  lightgbm:\n    n_estimators: 20\n",
        encoding="utf-8",
    )
    result = runner.invoke(app, _args(tmp_path, cfg))
    assert result.exit_code == 0, result.output
    assert "Chargement des données (online_retail)" in result.output
    report = json.loads((tmp_path / "out" / "metrics.json").read_text(encoding="utf-8"))
    assert report["source"] == "online_retail"
    assert report["data"]["series"] == ["international", "united_kingdom"]
    assert (report["data"]["start"], report["data"]["end"]) == ("2009-12-01", "2011-12-08")
    assert report["params"]["synthetic"] is None
    assert report["cutoffs"] == ["2011-11-25", "2011-12-02"]


def test_forecast_eval_cli_overrides(tmp_path: Path, small_config: Path) -> None:
    result = runner.invoke(
        app,
        _args(tmp_path, small_config, "--horizon", "3", "--folds", "1", "--source", "synthetic"),
    )
    assert result.exit_code == 0, result.output
    report = json.loads((tmp_path / "out" / "metrics.json").read_text(encoding="utf-8"))
    assert report["params"]["horizon_days"] == 3
    assert report["cutoffs"] == ["2024-07-16"]


def test_forecast_eval_m5_missing(tmp_path: Path, small_config: Path) -> None:
    cfg = small_config.read_text(encoding="utf-8") + (
        f"m5:\n  raw_dir: {tmp_path / 'raw'}\n  cache_dir: {tmp_path / 'cache'}\n"
    )
    small_config.write_text(cfg, encoding="utf-8")
    result = runner.invoke(app, _args(tmp_path, small_config, "--source", "m5"))
    assert result.exit_code == 1
    assert "download_m5" in result.output


def test_forecast_eval_too_many_folds(tmp_path: Path, small_config: Path) -> None:
    result = runner.invoke(app, _args(tmp_path, small_config, "--folds", "50"))
    assert result.exit_code == 2
    assert "Validation impossible" in result.output


def test_forecast_eval_invalid_config(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("backtest:\n  folds: 0\n", encoding="utf-8")
    result = runner.invoke(app, _args(tmp_path, bad))
    assert result.exit_code == 2
    assert "Configuration invalide" in result.output


def test_forecast_eval_missing_explicit_config(tmp_path: Path) -> None:
    result = runner.invoke(app, ["forecast-eval", "--config", str(tmp_path / "absent.yaml")])
    assert result.exit_code == 2
    assert "introuvable" in result.output
