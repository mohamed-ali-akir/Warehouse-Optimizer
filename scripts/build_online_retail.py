"""Reconstruit l'agrégat journalier du jeu public Online Retail II (UCI, CC BY 4.0).

L'agrégat (environ 40 ko) est déjà dans le dépôt :
src/warehouse_optimizer/forecast/datasets/online_retail_ii_daily.csv. Ce script sert
à le régénérer depuis la source officielle, pour vérifier qu'il n'a pas été retouché.

Usage :
    uv run --extra retail python scripts/build_online_retail.py [--archive FICHIER] [--output CSV]

Sans --archive, l'archive officielle (environ 44 Mo) est téléchargée depuis le
UCI Machine Learning Repository dans un dossier temporaire, puis supprimée.
--archive accepte l'archive .zip ou le classeur online_retail_II.xlsx déjà téléchargés.

Source : Chen, D. (2019). Online Retail II. UCI Machine Learning Repository.
https://doi.org/10.24432/C5CG6D — licence CC BY 4.0.
"""

import argparse
import io
import sys
import tempfile
import urllib.request
import zipfile
from collections.abc import Callable, Sequence
from pathlib import Path

import pandas as pd

from warehouse_optimizer.forecast.data import ONLINE_RETAIL_FILE, aggregate_online_retail

SOURCE_URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
WORKBOOK_NAME = "online_retail_II.xlsx"
# Documented size of the dataset (two sheets: 2009-2010 and 2010-2011).
EXPECTED_ROWS = 1_067_371
DOWNLOAD_TIMEOUT_S = 120

type Downloader = Callable[[str, Path], None]
type WorkbookReader = Callable[[io.BytesIO], pd.DataFrame]


class BuildError(Exception):
    """Error with a message meant for the user (in French)."""


def download_file(url: str, dest: Path) -> None:
    """Download ``url`` into ``dest`` (HTTPS only; called with :data:`SOURCE_URL`)."""
    if not url.startswith("https://"):
        raise BuildError(f"URL refusée (HTTPS uniquement) : {url}")
    with (
        urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT_S) as response,
        dest.open("wb") as out,
    ):
        while chunk := response.read(1 << 20):
            out.write(chunk)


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
    extracted to disk.
    """
    if archive.suffix.lower() == ".xlsx":
        return io.BytesIO(archive.read_bytes())
    try:
        with zipfile.ZipFile(archive) as zf:
            if WORKBOOK_NAME not in zf.namelist():
                raise BuildError(f"{archive.name} ne contient pas {WORKBOOK_NAME}.")
            return io.BytesIO(zf.read(WORKBOOK_NAME))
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
