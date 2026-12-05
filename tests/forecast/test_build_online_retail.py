"""Tests of scripts/build_online_retail.py without network nor openpyxl (both are faked)."""

import importlib.util
import io
import sys
import zipfile
from pathlib import Path
from types import ModuleType

import pandas as pd
import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "build_online_retail.py"


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build_online_retail", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["build_online_retail"] = module
    spec.loader.exec_module(module)
    return module


build = _load_script()

WORKBOOK = b"fake xlsx content"


def _transactions() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Invoice": ["489434", "489435", "489436"],
            "StockCode": ["85048", "22350", "21232"],
            "Quantity": [12, 4, 1],
            "InvoiceDate": pd.to_datetime(
                ["2009-12-01 07:45", "2009-12-02 09:00", "2009-12-03 10:00"]
            ),
            "Price": [6.95, 2.1, 1.25],
            "Country": ["United Kingdom", "France", "United Kingdom"],
        }
    )


def fake_reader(data: io.BytesIO) -> pd.DataFrame:
    assert data.read() == WORKBOOK
    return _transactions()


def fake_downloader(url: str, dest: Path) -> None:
    assert url.startswith("https://archive.ics.uci.edu/")
    with zipfile.ZipFile(dest, "w") as zf:
        zf.writestr(build.WORKBOOK_NAME, WORKBOOK)


@pytest.fixture(autouse=True)
def small_expected_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(build, "EXPECTED_ROWS", 3)


def test_download_then_aggregate(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "out" / "daily.csv"
    code = build.main(["--output", str(out)], downloader=fake_downloader, reader=fake_reader)
    assert code == 0
    assert out.read_text(encoding="utf-8").splitlines() == [
        "date,series_id,y",
        "2009-12-01,international,0",
        "2009-12-02,international,1",
        "2009-12-01,united_kingdom,1",
        "2009-12-02,united_kingdom,0",
    ]
    assert "4 lignes écrites" in capsys.readouterr().out


def test_local_xlsx_is_read_without_download(tmp_path: Path) -> None:
    workbook = tmp_path / "online_retail_II.xlsx"
    workbook.write_bytes(WORKBOOK)

    def no_download(url: str, dest: Path) -> None:
        raise AssertionError("no download expected")

    daily = build.build(workbook, tmp_path / "d.csv", downloader=no_download, reader=fake_reader)
    assert len(daily) == 4


def test_unexpected_row_count_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(build, "EXPECTED_ROWS", 1_067_371)
    out = tmp_path / "d.csv"
    code = build.main(["--output", str(out)], downloader=fake_downloader, reader=fake_reader)
    assert code == 1
    assert "1067371 attendues" in capsys.readouterr().err
    assert not out.exists()


@pytest.mark.parametrize(
    ("content", "message"),
    [(b"not a zip", "ni une archive"), (None, "ne contient pas")],
)
def test_bad_archives(tmp_path: Path, content: bytes | None, message: str) -> None:
    archive = tmp_path / "archive.zip"
    if content is None:
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("other.csv", "a,b\n")
    else:
        archive.write_bytes(content)
    with pytest.raises(build.BuildError, match=message):
        build.build(archive, tmp_path / "d.csv", reader=fake_reader)


def test_missing_archive(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = build.main(["--archive", str(tmp_path / "absent.zip")], reader=fake_reader)
    assert code == 1
    assert "introuvable" in capsys.readouterr().err


def test_download_failure(tmp_path: Path) -> None:
    def offline(url: str, dest: Path) -> None:
        raise OSError("réseau indisponible")

    with pytest.raises(build.BuildError, match="réseau indisponible"):
        build.build(None, tmp_path / "d.csv", downloader=offline, reader=fake_reader)


def test_missing_openpyxl_gives_a_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_openpyxl(*_: object, **__: object) -> None:
        raise ImportError("Missing optional dependency 'openpyxl'")

    monkeypatch.setattr(pd, "read_excel", no_openpyxl)
    with pytest.raises(build.BuildError, match="--extra retail"):
        build.read_workbook(io.BytesIO(WORKBOOK))


def test_only_https_is_downloaded(tmp_path: Path) -> None:
    with pytest.raises(build.BuildError, match="HTTPS"):
        build.download_file("file:///etc/passwd", tmp_path / "x")
