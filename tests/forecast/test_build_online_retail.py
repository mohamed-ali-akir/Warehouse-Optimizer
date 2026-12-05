"""Tests of scripts/build_online_retail.py without network nor openpyxl (both are faked)."""

import hashlib
import importlib.util
import io
import sys
import urllib.request
import zipfile
from http.client import HTTPMessage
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


def _zip_bytes(member: str, content: bytes) -> bytes:
    """Zip archive built in memory, with a fixed date so that its hash is stable."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr(zipfile.ZipInfo(member, date_time=(2019, 9, 21, 0, 0, 0)), content)
    return buffer.getvalue()


ARCHIVE = _zip_bytes(build.WORKBOOK_NAME, WORKBOOK)
ARCHIVE_SHA256 = hashlib.sha256(ARCHIVE).hexdigest()


def fake_downloader(url: str, dest: Path) -> None:
    assert url.startswith("https://archive.ics.uci.edu/")
    dest.write_bytes(ARCHIVE)


@pytest.fixture(autouse=True)
def small_expected_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(build, "EXPECTED_ROWS", 3)


@pytest.fixture(autouse=True)
def pinned_archive_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(build, "EXPECTED_SHA256", ARCHIVE_SHA256)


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


# --- Integrity of the download: pinned SHA-256 ---------------------------------------------


def test_hash_mismatch_is_refused_before_reading(tmp_path: Path) -> None:
    def tampered(url: str, dest: Path) -> None:
        dest.write_bytes(_zip_bytes(build.WORKBOOK_NAME, b"tampered workbook"))

    def must_not_read(data: io.BytesIO) -> pd.DataFrame:
        raise AssertionError("the workbook must not be read")

    with pytest.raises(build.BuildError, match="SHA-256"):
        build.build(None, tmp_path / "d.csv", downloader=tampered, reader=must_not_read)
    assert not (tmp_path / "d.csv").exists()


def test_empty_pinned_hash_stops_the_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(build, "EXPECTED_SHA256", "")
    code = build.main(["--output", str(tmp_path / "d.csv")], downloader=fake_downloader)
    assert code == 1
    err = capsys.readouterr().err
    assert "renseigne EXPECTED_SHA256 après un premier téléchargement vérifié" in err
    assert ARCHIVE_SHA256 in err


def test_hash_comparison_ignores_case(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(build, "EXPECTED_SHA256", ARCHIVE_SHA256.upper())
    daily = build.build(None, tmp_path / "d.csv", downloader=fake_downloader, reader=fake_reader)
    assert len(daily) == 4


# --- Size limits ---------------------------------------------------------------------------


class FakeResponse:
    """Stand-in for an HTTP response: a body and optional headers."""

    def __init__(self, body: bytes, headers: dict[str, str] | None = None) -> None:
        self._body = io.BytesIO(body)
        self._headers = headers or {}

    def read(self, amt: int, /) -> bytes:
        return self._body.read(amt)

    def getheader(self, name: str, /) -> str | None:
        return self._headers.get(name)

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *_: object) -> None:
        return None


class FakeOpener:
    """Stand-in for ``urllib.request.OpenerDirector``: always returns the same response."""

    def __init__(self, response: FakeResponse) -> None:
        self.response = response
        self.urls: list[str] = []

    def open(self, fullurl: str, *, timeout: float) -> FakeResponse:
        self.urls.append(fullurl)
        return self.response


def test_download_writes_the_body(tmp_path: Path) -> None:
    opener = FakeOpener(FakeResponse(b"abc" * 1000, {"Content-Length": "3000"}))
    build.download_file(build.SOURCE_URL, tmp_path / "a.zip", opener=opener)
    assert (tmp_path / "a.zip").read_bytes() == b"abc" * 1000
    assert opener.urls == [build.SOURCE_URL]


def test_download_refused_when_declared_size_is_too_big(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(build, "MAX_DOWNLOAD_BYTES", 100)
    opener = FakeOpener(FakeResponse(b"", {"Content-Length": "101"}))
    with pytest.raises(build.BuildError, match="trop volumineux"):
        build.download_file(build.SOURCE_URL, tmp_path / "a.zip", opener=opener)


def test_download_stopped_when_body_exceeds_the_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # No (or a lying) Content-Length: the limit is enforced while reading.
    monkeypatch.setattr(build, "MAX_DOWNLOAD_BYTES", 100)
    opener = FakeOpener(FakeResponse(b"x" * 101, {"Content-Length": "10"}))
    with pytest.raises(build.BuildError, match="trop volumineux"):
        build.download_file(build.SOURCE_URL, tmp_path / "a.zip", opener=opener)


def test_zip_member_too_big_is_not_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(build, "MAX_WORKBOOK_BYTES", len(WORKBOOK) - 1)
    archive = tmp_path / "archive.zip"
    archive.write_bytes(ARCHIVE)
    with pytest.raises(build.BuildError, match="trop volumineux"):
        build.workbook_bytes(archive)


def test_local_xlsx_too_big_is_not_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(build, "MAX_WORKBOOK_BYTES", len(WORKBOOK) - 1)
    workbook = tmp_path / "online_retail_II.xlsx"
    workbook.write_bytes(WORKBOOK)
    with pytest.raises(build.BuildError, match="trop volumineux"):
        build.workbook_bytes(workbook)


# --- Redirects must stay on HTTPS ----------------------------------------------------------


def _redirect(newurl: str) -> urllib.request.Request | None:
    handler = build.HttpsOnlyRedirectHandler()
    request = urllib.request.Request(build.SOURCE_URL)
    new_request: urllib.request.Request | None = handler.redirect_request(
        request, io.BytesIO(), 302, "Found", HTTPMessage(), newurl
    )
    return new_request


def test_https_redirect_is_followed() -> None:
    target = "https://cdn.example.org/online+retail+ii.zip"
    new_request = _redirect(target)
    assert new_request is not None
    assert new_request.full_url == target


@pytest.mark.parametrize(
    "target", ["http://archive.ics.uci.edu/x.zip", "ftp://example.org/x.zip", "file:///etc/passwd"]
)
def test_non_https_redirect_is_refused(target: str) -> None:
    with pytest.raises(build.BuildError, match="Redirection refusée"):
        _redirect(target)


def test_default_opener_uses_the_https_only_redirect_handler(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[object] = []

    def fake_build_opener(*handlers: object) -> FakeOpener:
        captured.extend(handlers)
        return FakeOpener(FakeResponse(b"ok"))

    monkeypatch.setattr(urllib.request, "build_opener", fake_build_opener)
    build.download_file(build.SOURCE_URL, tmp_path / "a.zip")
    assert any(isinstance(h, build.HttpsOnlyRedirectHandler) for h in captured)
