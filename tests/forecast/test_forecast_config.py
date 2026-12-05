from pathlib import Path

import pytest

from warehouse_optimizer.forecast.config import ForecastConfig, load_config

REPO_CONFIG = Path(__file__).resolve().parents[2] / "configs" / "forecast.yaml"


def test_repository_config_is_valid() -> None:
    cfg = load_config(REPO_CONFIG)
    assert cfg.source == "online_retail"
    assert cfg.backtest.horizon_days == 14
    assert cfg.staffing.lines_per_hour == 120
    assert cfg.models.lightgbm.num_threads == 1


def test_repository_config_matches_code_defaults() -> None:
    # The YAML documents the defaults; keep both in sync.
    assert load_config(REPO_CONFIG) == ForecastConfig()


def test_empty_file_gives_defaults(tmp_path: Path) -> None:
    path = tmp_path / "f.yaml"
    path.write_text("", encoding="utf-8")
    assert load_config(path) == ForecastConfig()


def test_partial_override(tmp_path: Path) -> None:
    path = tmp_path / "f.yaml"
    path.write_text("backtest:\n  horizon_days: 7\nstaffing:\n  safety_margin: 0\n", "utf-8")
    cfg = load_config(path)
    assert cfg.backtest.horizon_days == 7
    assert cfg.staffing.safety_margin == 0
    assert cfg.backtest.folds == ForecastConfig().backtest.folds


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("backtest:\n  horizon_days: 0\n", "Configuration invalide"),
        ("unknown_key: 1\n", "Configuration invalide"),
        ("source: kaggle\n", "Configuration invalide"),
        ("- a\n- b\n", "dictionnaire"),
        ("backtest: [unclosed\n", "YAML invalide"),
    ],
)
def test_invalid_config_rejected(tmp_path: Path, content: str, message: str) -> None:
    path = tmp_path / "f.yaml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        load_config(path)


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_config(tmp_path / "absent.yaml")
