"""Télécharge le jeu public M5 (Kaggle, compétition « m5-forecasting-accuracy »).

Usage :
    uv sync --extra m5
    uv run --extra m5 python scripts/download_m5.py [--dest data/raw/m5] [--force]

Identifiants Kaggle (jamais dans le dépôt), dans cet ordre :
1. variables d'environnement KAGGLE_USERNAME et KAGGLE_KEY ;
2. fichier ~/.kaggle/kaggle.json (ou $KAGGLE_CONFIG_DIR/kaggle.json).
Ils se créent sur https://www.kaggle.com/settings (« Create New Token »).
Il faut aussi accepter une fois les règles de la compétition sur
https://www.kaggle.com/competitions/m5-forecasting-accuracy/rules.

Seuls les fichiers utiles au projet sont extraits (calendar.csv et les ventes
journalières) ; l'archive est supprimée ensuite. Le dossier data/ est ignoré par git.
"""

import argparse
import json
import os
import sys
import zipfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Protocol

COMPETITION = "m5-forecasting-accuracy"
DEFAULT_DEST = Path(__file__).resolve().parents[1] / "data" / "raw" / "m5"
CALENDAR_FILE = "calendar.csv"
SALES_FILES = ("sales_train_evaluation.csv", "sales_train_validation.csv")
FILES_TO_EXTRACT = (CALENDAR_FILE, *SALES_FILES)
RULES_URL = f"https://www.kaggle.com/competitions/{COMPETITION}/rules"
HTTP_UNAUTHORIZED = 401
HTTP_FORBIDDEN = 403


class KaggleClient(Protocol):
    """Subset of ``kaggle.api.kaggle_api_extended.KaggleApi`` used here."""

    def authenticate(self) -> None: ...

    def competition_download_files(
        self, competition: str, path: str | None = None, force: bool = False, quiet: bool = True
    ) -> None: ...


class DownloadError(Exception):
    """Error with a message meant for the user (in French)."""


def find_credentials(env: Mapping[str, str], home: Path) -> str | None:
    """Return where the Kaggle credentials come from, or ``None`` if there are none.

    The secret itself is never returned nor printed.
    """
    if env.get("KAGGLE_USERNAME", "").strip() and env.get("KAGGLE_KEY", "").strip():
        return "variables d'environnement KAGGLE_USERNAME / KAGGLE_KEY"
    config_dir = (
        Path(env["KAGGLE_CONFIG_DIR"]) if env.get("KAGGLE_CONFIG_DIR") else home / ".kaggle"
    )
    config_file = config_dir / "kaggle.json"
    if not config_file.is_file():
        return None
    try:
        content = json.loads(config_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DownloadError(f"{config_file} est illisible ou n'est pas un JSON valide.") from exc
    if not (isinstance(content, dict) and content.get("username") and content.get("key")):
        raise DownloadError(f"{config_file} doit contenir les clés « username » et « key ».")
    return str(config_file)


def missing_credentials_message() -> str:
    """Help text shown when no credentials are found."""
    return (
        "Identifiants Kaggle introuvables.\n"
        "  1. Créez un jeton sur https://www.kaggle.com/settings (« Create New Token »).\n"
        "  2. Soit exportez KAGGLE_USERNAME et KAGGLE_KEY (dans .env, jamais commité),\n"
        "     soit placez le fichier téléchargé dans ~/.kaggle/kaggle.json (chmod 600).\n"
        "Sans M5, le projet fonctionne avec les données synthétiques (--source synthetic)."
    )


def _http_status(exc: BaseException) -> int | None:
    """Best-effort HTTP status of an exception raised by the Kaggle client."""
    for attr in ("status", "status_code"):
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            return value
    response = getattr(exc, "response", None)
    value = getattr(response, "status_code", None)
    if isinstance(value, int):
        return value
    text = str(exc)
    for code in (HTTP_UNAUTHORIZED, HTTP_FORBIDDEN):
        if str(code) in text:
            return code
    return None


def present_files(dest: Path) -> bool:
    """True if the calendar and at least one sales file are already there."""
    return (dest / CALENDAR_FILE).is_file() and any((dest / f).is_file() for f in SALES_FILES)


def extract_archive(archive: Path, dest: Path) -> list[Path]:
    """Extract the useful files of the competition archive, then delete it.

    The archive is kept when the expected files are missing, so that it can be inspected
    without downloading ~450 MB again.
    """
    extracted: list[Path] = []
    with zipfile.ZipFile(archive) as zf:
        names = set(zf.namelist())
        for name in FILES_TO_EXTRACT:
            if name in names:
                zf.extract(name, dest)
                extracted.append(dest / name)
    if not present_files(dest):
        raise DownloadError(
            f"L'archive {archive.name} ne contient pas les fichiers M5 attendus "
            f"(archive conservée dans {archive.parent})."
        )
    archive.unlink()
    return extracted


def default_client_factory() -> KaggleClient:
    """Create the real Kaggle client (imported lazily: optional ``m5`` extra)."""
    try:
        from kaggle.api.kaggle_api_extended import KaggleApi  # noqa: PLC0415
    except ImportError as exc:
        raise DownloadError(
            "Le paquet kaggle n'est pas installé : lancez `uv sync --extra m5` puis "
            "`uv run --extra m5 python scripts/download_m5.py`."
        ) from exc
    client: KaggleClient = KaggleApi()
    return client


def download(
    dest: Path,
    client_factory: Callable[[], KaggleClient] = default_client_factory,
    force: bool = False,
) -> list[Path]:
    """Download and extract M5 into ``dest``; returns the extracted files."""
    if present_files(dest) and not force:
        return []
    dest.mkdir(parents=True, exist_ok=True)
    client = client_factory()
    try:
        client.authenticate()
        client.competition_download_files(COMPETITION, path=str(dest), force=force, quiet=False)
    except DownloadError:
        raise
    except Exception as exc:
        status = _http_status(exc)
        if status == HTTP_FORBIDDEN:
            raise DownloadError(
                "Accès refusé (403) : acceptez d'abord les règles de la compétition sur\n"
                f"  {RULES_URL}\npuis relancez ce script."
            ) from exc
        if status == HTTP_UNAUTHORIZED:
            raise DownloadError(
                "Identifiants Kaggle refusés (401) : vérifiez KAGGLE_USERNAME / KAGGLE_KEY "
                "ou ~/.kaggle/kaggle.json (jeton peut-être expiré)."
            ) from exc
        raise DownloadError(f"Échec du téléchargement depuis Kaggle : {exc}") from exc
    archive = dest / f"{COMPETITION}.zip"
    if not archive.is_file():
        if present_files(dest):
            return [dest / f for f in FILES_TO_EXTRACT if (dest / f).is_file()]
        raise DownloadError(f"Archive {archive} introuvable après le téléchargement.")
    return extract_archive(archive, dest)


def main(
    argv: Sequence[str] | None = None,
    env: Mapping[str, str] | None = None,
    home: Path | None = None,
    client_factory: Callable[[], KaggleClient] = default_client_factory,
) -> int:
    """Entry point; returns the process exit code."""
    parser = argparse.ArgumentParser(description="Télécharge le jeu M5 depuis Kaggle.")
    parser.add_argument("--dest", type=Path, default=DEFAULT_DEST, help="dossier de destination")
    parser.add_argument("--force", action="store_true", help="retélécharge même si présent")
    args = parser.parse_args(argv)
    dest: Path = args.dest

    if present_files(dest) and not args.force:
        print(f"M5 déjà présent dans {dest} (utilisez --force pour retélécharger).")
        return 0
    try:
        origin = find_credentials(os.environ if env is None else env, home or Path.home())
        if origin is None:
            print(missing_credentials_message(), file=sys.stderr)
            return 1
        print(f"Identifiants Kaggle trouvés ({origin}). Téléchargement de {COMPETITION}…")
        files = download(dest, client_factory, force=args.force)
    except DownloadError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"Fichiers prêts dans {dest} : {', '.join(f.name for f in files)}")
    print("Évaluation sur M5 : uv run warehouse-optimizer forecast-eval --source m5")
    return 0


if __name__ == "__main__":
    sys.exit(main())
