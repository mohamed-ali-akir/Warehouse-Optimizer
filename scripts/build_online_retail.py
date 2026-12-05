"""Reconstruit l'agrégat journalier du jeu public Online Retail II (UCI, CC BY 4.0).

L'agrégat (environ 40 ko) est déjà dans le dépôt :
src/warehouse_optimizer/forecast/datasets/online_retail_ii_daily.csv. Ce script sert
à le régénérer depuis la source officielle, pour vérifier qu'il n'a pas été retouché.

Usage :
    uv run --extra retail python scripts/build_online_retail.py [--archive FICHIER] [--output CSV]

Sans --archive, l'archive officielle (environ 44 Mo) est téléchargée depuis le
UCI Machine Learning Repository dans un dossier temporaire, puis supprimée.
Garde-fous du téléchargement : HTTPS seul (redirections comprises), taille plafonnée
et somme SHA-256 épinglée (EXPECTED_SHA256), vérifiée avant toute lecture.
--archive accepte l'archive .zip ou le classeur online_retail_II.xlsx déjà téléchargés ;
un fichier local fourni par l'utilisateur n'est pas comparé à la somme épinglée.

Source : Chen, D. (2019). Online Retail II. UCI Machine Learning Repository.
https://doi.org/10.24432/C5CG6D — licence CC BY 4.0.
"""

import argparse
import hashlib
import io
import sys
import tempfile
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from http.client import HTTPMessage
from pathlib import Path
from typing import IO, Protocol

import pandas as pd

from warehouse_optimizer.forecast.data import ONLINE_RETAIL_FILE, aggregate_online_retail

SOURCE_URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
WORKBOOK_NAME = "online_retail_II.xlsx"
# Documented size of the dataset (two sheets: 2009-2010 and 2010-2011).
EXPECTED_ROWS = 1_067_371
DOWNLOAD_TIMEOUT_S = 120
# SHA-256 of the official archive at SOURCE_URL. Empty until a first download has been
# checked by hand (the aggregate it produces must leave the committed CSV unchanged).
EXPECTED_SHA256 = ""
# The archive weighs about 44 MB and the workbook inside about 46 MB: anything well
# beyond is not the published dataset and is refused before being read.
MAX_DOWNLOAD_BYTES = 60 * 1024 * 1024
MAX_WORKBOOK_BYTES = 60 * 1024 * 1024
CHUNK_BYTES = 1 << 20

type Downloader = Callable[[str, Path], None]
type WorkbookReader = Callable[[io.BytesIO], pd.DataFrame]


class BuildError(Exception):
    """Error with a message meant for the user (in French)."""


class Response(Protocol):
    """The part of an HTTP response used by :func:`download_file`."""

    def read(self, amt: int, /) -> bytes: ...

    def getheader(self, name: str, /) -> str | None: ...


class Opener(Protocol):
    """The part of ``urllib.request.OpenerDirector`` used by :func:`download_file`."""

    def open(self, fullurl: str, *, timeout: float) -> AbstractContextManager[Response]: ...


class HttpsOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Follow redirects only when the target is still an HTTPS URL."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        if urllib.parse.urlsplit(newurl).scheme.lower() != "https":
            raise BuildError(f"Redirection refusée (HTTPS uniquement) : {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _too_big(what: str, size: int, limit: int) -> BuildError:
    return BuildError(
        f"{what} trop volumineux ({size} octets, plafond {limit}) : "
        "ce n'est pas l'archive publiée d'Online Retail II."
    )


def download_file(url: str, dest: Path, opener: Opener | None = None) -> None:
    """Download ``url`` into ``dest`` (called with :data:`SOURCE_URL`).

    HTTPS only, redirects included, and at most :data:`MAX_DOWNLOAD_BYTES`: the
    declared ``Content-Length`` is checked first, then the bytes actually received.
    """
    if not url.startswith("https://"):
        raise BuildError(f"URL refusée (HTTPS uniquement) : {url}")
    if opener is None:
        opener = urllib.request.build_opener(HttpsOnlyRedirectHandler())
    with opener.open(url, timeout=DOWNLOAD_TIMEOUT_S) as response, dest.open("wb") as out:
        declared = response.getheader("Content-Length")
        if declared is not None and declared.isdigit() and int(declared) > MAX_DOWNLOAD_BYTES:
            raise _too_big("Téléchargement", int(declared), MAX_DOWNLOAD_BYTES)
        received = 0
        while chunk := response.read(CHUNK_BYTES):
            received += len(chunk)
            if received > MAX_DOWNLOAD_BYTES:
                raise _too_big("Téléchargement", received, MAX_DOWNLOAD_BYTES)
            out.write(chunk)


def sha256_of(path: Path) -> str:
    """Hexadecimal SHA-256 of a file, read by chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def check_sha256(path: Path) -> None:
    """Refuse ``path`` unless its SHA-256 is :data:`EXPECTED_SHA256`."""
    actual = sha256_of(path)
    if not EXPECTED_SHA256:
        raise BuildError(
            "Somme de contrôle non épinglée : renseigne EXPECTED_SHA256 après un premier "
            f"téléchargement vérifié (SHA-256 de l'archive reçue : {actual})."
        )
    if actual != EXPECTED_SHA256.lower():
        raise BuildError(
            f"SHA-256 inattendu pour l'archive téléchargée : {actual}, "
            f"{EXPECTED_SHA256.lower()} attendu. Archive refusée."
        )


def read_workbook(data: io.BytesIO) -> pd.DataFrame:
    """Read both sheets of the workbook (needs the optional ``retail`` extra: openpyxl)."""
    try:
        sheets = pd.read_excel(data, sheet_name=None, dtype={"Invoice": str, "StockCode": str})
    except ImportError as exc:
        raise BuildError(
            "openpyxl n'est pas installé : lancez "
            "`uv run --extra retail python scripts/build_online_retail.py`."
        ) from exc
    return pd.concat(sheets.values(), ignore_index=True)


def workbook_bytes(archive: Path) -> io.BytesIO:
    """Bytes of the workbook, from the official .zip or from the .xlsx itself.

    Only the member named :data:`WORKBOOK_NAME` is read, in memory: nothing is
    extracted to disk. Its declared size is checked against :data:`MAX_WORKBOOK_BYTES`
    before reading (``zipfile`` then stops at that declared size).
    """
    if archive.suffix.lower() == ".xlsx":
        size = archive.stat().st_size
        if size > MAX_WORKBOOK_BYTES:
            raise _too_big(archive.name, size, MAX_WORKBOOK_BYTES)
        return io.BytesIO(archive.read_bytes())
    try:
        with zipfile.ZipFile(archive) as zf:
            try:
                info = zf.getinfo(WORKBOOK_NAME)
            except KeyError:
                raise BuildError(f"{archive.name} ne contient pas {WORKBOOK_NAME}.") from None
            if info.file_size > MAX_WORKBOOK_BYTES:
                raise _too_big(WORKBOOK_NAME, info.file_size, MAX_WORKBOOK_BYTES)
            return io.BytesIO(zf.read(info))
    except zipfile.BadZipFile as exc:
        raise BuildError(f"{archive} n'est ni une archive .zip ni un classeur .xlsx.") from exc


def build(
    archive: Path | None,
    output: Path,
    downloader: Downloader = download_file,
    reader: WorkbookReader = read_workbook,
) -> pd.DataFrame:
    """Read the raw data (downloading it if needed), aggregate it and write ``output``."""
    with tempfile.TemporaryDirectory() as tmp:
        if archive is None:
            archive = Path(tmp) / "online_retail_ii.zip"
            print(f"Téléchargement de {SOURCE_URL}…")
            try:
                downloader(SOURCE_URL, archive)
            except OSError as exc:
                raise BuildError(f"Échec du téléchargement : {exc}") from exc
            check_sha256(archive)
        elif not archive.is_file():
            raise BuildError(f"Fichier introuvable : {archive}")
        transactions = reader(workbook_bytes(archive))
    if len(transactions) != EXPECTED_ROWS:
        raise BuildError(
            f"{len(transactions)} lignes lues, {EXPECTED_ROWS} attendues : "
            "ce n'est pas la version publiée du jeu Online Retail II."
        )
    daily = aggregate_online_retail(transactions)
    output.parent.mkdir(parents=True, exist_ok=True)
    daily.to_csv(output, index=False, lineterminator="\n")
    return daily


def main(
    argv: Sequence[str] | None = None,
    downloader: Downloader = download_file,
    reader: WorkbookReader = read_workbook,
) -> int:
    """Entry point; returns the process exit code."""
    parser = argparse.ArgumentParser(
        description="Reconstruit l'agrégat journalier Online Retail II (UCI)."
    )
    parser.add_argument("--archive", type=Path, help="archive .zip ou classeur .xlsx local")
    parser.add_argument("--output", type=Path, default=ONLINE_RETAIL_FILE, help="CSV produit")
    args = parser.parse_args(argv)
    try:
        daily = build(args.archive, args.output, downloader, reader)
    except BuildError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(
        f"{len(daily)} lignes écrites dans {args.output} "
        f"({daily['date'].min()} → {daily['date'].max()}, "
        f"{daily['series_id'].nunique()} séries)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
