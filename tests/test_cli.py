from pathlib import Path

import pytest
from typer.testing import CliRunner

from warehouse_optimizer.cli import app
from warehouse_optimizer.paths import PROJECT_ROOT, resolve

runner = CliRunner()


def test_simulate_prints_stats_and_writes_csv(tmp_path: Path) -> None:
    out = tmp_path / "orders.csv"
    result = runner.invoke(app, ["simulate", "--orders", "20", "--out", str(out)])
    assert result.exit_code == 0, result.output
    assert "Effet Pareto" in result.output
    assert out.read_text(encoding="utf-8").startswith("order_id,line,sku,location_id,quantity")


def test_simulate_rejects_zero_orders() -> None:
    result = runner.invoke(app, ["simulate", "--orders", "0"])
    assert result.exit_code == 2


def test_plot_writes_image(tmp_path: Path) -> None:
    out = tmp_path / "plan.svg"
    result = runner.invoke(app, ["plot", "--out", str(out), "--order-index", "2"])
    assert result.exit_code == 0, result.output
    assert out.exists()


def test_plot_rejects_unknown_format(tmp_path: Path) -> None:
    result = runner.invoke(app, ["plot", "--out", str(tmp_path / "plan.jpg")])
    assert result.exit_code == 2


def test_bad_config_gives_clean_error(tmp_path: Path) -> None:
    result = runner.invoke(app, ["simulate", "--config", str(tmp_path)])
    assert result.exit_code == 2
    assert "Impossible de lire" in result.output


def test_resolve_falls_back_to_project_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert resolve("configs/warehouse.yaml") == PROJECT_ROOT / "configs" / "warehouse.yaml"
    assert resolve("nope.yaml") == Path("nope.yaml")
