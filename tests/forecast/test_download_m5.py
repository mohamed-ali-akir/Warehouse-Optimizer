"""Tests of scripts/download_m5.py without network: the Kaggle client is mocked."""

import importlib.util
import json
import sys
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "download_m5.py"


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("download_m5", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["download_m5"] = module
    spec.loader.exec_module(module)
    return module


dl = _load_script()


class FakeClient:
    """Writes a fake competition archive instead of calling Kaggle."""

    def __init__(self, error: Exception | None = None, files: tuple[str, ...] | None = None):
        self.error = error
        self.files = files or ("calendar.csv", "sales_train_evaluation.csv", "sell_prices.csv")
        self.calls: list[tuple[str, str | None]] = []
        self.authenticated = False

    def authenticate(self) -> None:
        self.authenticated = True

    def competition_download_files(
        self, competition: str, path: str | None = None, force: bool = False, quiet: bool = True
    ) -> None:
        self.calls.append((competition, path))
        if self.error is not None:
            raise self.error
        assert path is not None
        with zipfile.ZipFile(Path(path) / f"{competition}.zip", "w") as zf:
            for name in self.files:
                zf.writestr(name, "d,value\n")


class HttpError(Exception):
    def __init__(self, status: int) -> None:
        super().__init__(f"HTTP {status}")
        self.status = status


def test_credentials_from_environment(tmp_path: Path) -> None:
    env = {"KAGGLE_USERNAME": "someone", "KAGGLE_KEY": "secret"}
    origin = dl.find_credentials(env, tmp_path)
    assert origin is not None
    assert "secret" not in origin
    assert dl.find_credentials({"KAGGLE_USERNAME": "someone", "KAGGLE_KEY": " "}, tmp_path) is None


def test_credentials_from_kaggle_json(tmp_path: Path) -> None:
    (tmp_path / ".kaggle").mkdir()
    config = tmp_path / ".kaggle" / "kaggle.json"
    config.write_text(json.dumps({"username": "u", "key": "k"}), encoding="utf-8")
    assert dl.find_credentials({}, tmp_path) == str(config)
    other = tmp_path / "custom"
    other.mkdir()
    (other / "kaggle.json").write_text(json.dumps({"username": "u", "key": "k"}), "utf-8")
    assert dl.find_credentials({"KAGGLE_CONFIG_DIR": str(other)}, tmp_path) == str(
        other / "kaggle.json"
    )


@pytest.mark.parametrize("content", ["not json", json.dumps({"username": "u"})])
def test_invalid_kaggle_json(tmp_path: Path, content: str) -> None:
    (tmp_path / ".kaggle").mkdir()
    (tmp_path / ".kaggle" / "kaggle.json").write_text(content, encoding="utf-8")
    with pytest.raises(dl.DownloadError):
        dl.find_credentials({}, tmp_path)


def test_no_credentials_exits_with_help(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    client = FakeClient()
    code = dl.main(
        ["--dest", str(tmp_path / "m5")], env={}, home=tmp_path, client_factory=lambda: client
    )
    assert code == 1
    assert "KAGGLE_USERNAME" in capsys.readouterr().err
    assert client.calls == []


def test_download_and_extract(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    dest = tmp_path / "m5"
    client = FakeClient()
    env = {"KAGGLE_USERNAME": "u", "KAGGLE_KEY": "k"}
    code = dl.main(["--dest", str(dest)], env=env, home=tmp_path, client_factory=lambda: client)
    assert code == 0
    assert client.authenticated
    assert client.calls == [("m5-forecasting-accuracy", str(dest))]
    assert (dest / "calendar.csv").is_file()
    assert (dest / "sales_train_evaluation.csv").is_file()
    assert not (dest / "sell_prices.csv").exists()  # not needed by the project
    assert not (dest / "m5-forecasting-accuracy.zip").exists()
    # Second run: nothing to do.
    code = dl.main(["--dest", str(dest)], env=env, home=tmp_path, client_factory=lambda: client)
    assert code == 0
    assert len(client.calls) == 1
    assert "déjà présent" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (HttpError(403), "règles de la compétition"),
        (RuntimeError("403 Client Error: Forbidden"), "règles de la compétition"),
        (HttpError(401), "Identifiants Kaggle refusés"),
        (RuntimeError("connection reset"), "Échec du téléchargement"),
    ],
)
def test_download_errors_are_explained(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], error: Exception, message: str
) -> None:
    env = {"KAGGLE_USERNAME": "u", "KAGGLE_KEY": "k"}
    code = dl.main(
        ["--dest", str(tmp_path / "m5")],
        env=env,
        home=tmp_path,
        client_factory=lambda: FakeClient(error=error),
    )
    assert code == 1
    assert message in capsys.readouterr().err


def test_status_from_response_attribute() -> None:
    class Response:
        status_code = 403

    exc = Exception("boom")
    exc.response = Response()  # type: ignore[attr-defined]  # mimics requests.HTTPError
    assert dl._http_status(exc) == 403
    assert dl._http_status(Exception("boom")) is None


def test_archive_without_expected_files(tmp_path: Path) -> None:
    client = FakeClient(files=("readme.txt",))
    with pytest.raises(dl.DownloadError, match="ne contient pas"):
        dl.download(tmp_path / "m5", lambda: client)
    assert list((tmp_path / "m5").glob("*.zip")), "archive kept for inspection"


def test_missing_archive(tmp_path: Path) -> None:
    class NoArchive(FakeClient):
        def competition_download_files(
            self, competition: str, path: str | None = None, force: bool = False, quiet: bool = True
        ) -> None:
            return None

    with pytest.raises(dl.DownloadError, match="introuvable"):
        dl.download(tmp_path / "m5", NoArchive)


def test_missing_kaggle_package(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "kaggle", None)
    monkeypatch.setitem(sys.modules, "kaggle.api", None)
    monkeypatch.setitem(sys.modules, "kaggle.api.kaggle_api_extended", None)
    with pytest.raises(dl.DownloadError, match="extra m5"):
        dl.default_client_factory()
