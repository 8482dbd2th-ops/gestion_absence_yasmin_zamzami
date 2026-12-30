"""Prévisualisation contrôlée et import de listes d'étudiants Excel ou CSV."""

from __future__ import annotations

import io
import re
import sqlite3
import unicodedata
from pathlib import Path

import pandas as pd

from database import DEFAULT_DB_PATH, DuplicateRecordError, add_student

_COLUMNS = ("identifiant", "nom", "prenom", "classe")
_DEFAULT_CLASS = "Génie Biotechnologie S3"
_ALIASES = {
    "identifiant": {"identifiant", "matricule", "numero", "numetudiant", "studentid", "id"},
    "nom": {"nom", "lastname", "surname"},
    "prenom": {"prenom", "firstname", "givenname"},
    "classe": {"classe", "groupe", "class", "program", "programme"},
}


def _normalize(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _read_table(
    filename: str, content: bytes, worksheet: str | None = None, *, header: int | None = 0
) -> pd.DataFrame:
    if not content:
        raise ValueError("Le fichier est vide.")
    suffix = Path(filename).suffix.lower()
    try:
        if suffix == ".csv":
            return pd.read_csv(io.BytesIO(content), dtype=str, header=header).fillna("")
        if suffix in {".xlsx", ".xls"}:
            return pd.read_excel(
                io.BytesIO(content), sheet_name=worksheet or 0, dtype=str, header=header
            ).fillna("")
    except (ImportError, OSError, ValueError) as error:
        raise ValueError(f"Impossible de lire le fichier : {error}") from error
    raise ValueError("Format non pris en charge. Utilisez un fichier CSV, XLSX ou XLS.")


def list_excel_sheets(filename: str, content: bytes) -> list[str]:
    suffix = Path(filename).suffix.lower()
    if suffix == ".csv":
        return ["CSV"]
    if suffix not in {".xlsx", ".xls"}:
        raise ValueError("Format non pris en charge.")
    try:
        return list(pd.ExcelFile(io.BytesIO(content)).sheet_names)
    except (ImportError, OSError, ValueError) as error:
        raise ValueError(f"Impossible de lire les feuilles Excel : {error}") from error


def read_preview(
    filename: str, content: bytes, worksheet: str | None = None
) -> tuple[pd.DataFrame, list[str], list[str], list[str]]:
    suffix = Path(filename).suffix.lower()
    if suffix in {".xlsx", ".xls"}:
        raw_sheet = _read_table(filename, content, worksheet, header=None)
        header_row = None
        for row_index in range(min(len(raw_sheet), 40)):
            labels = {_normalize(value) for value in raw_sheet.iloc[row_index].tolist()}
            if labels.intersection(_ALIASES["nom"]) and labels.intersection(_ALIASES["prenom"]):
                header_row = row_index
                break
        if header_row is None:
            raw = _read_table(filename, content, worksheet, header=0)
        else:
            raw = raw_sheet.iloc[header_row + 1 :].copy()
            raw.columns = raw_sheet.iloc[header_row].tolist()
    else:
        raw = _read_table(filename, content, worksheet)

    matches: dict[str, object] = {}
    for column in raw.columns:
        normalized = _normalize(column)
        for target, aliases in _ALIASES.items():
            if normalized in aliases and target not in matches:
                matches[target] = column
    missing = [column for column in ("nom", "prenom") if column not in matches]
    preview = pd.DataFrame(index=raw.index)
    preview["nom"] = raw[matches["nom"]].astype(str).str.strip() if "nom" in matches else ""
    preview["prenom"] = (
        raw[matches["prenom"]].astype(str).str.strip() if "prenom" in matches else ""
    )
    valid_name_rows = preview["nom"].ne("") & preview["prenom"].ne("")
    preview = preview.loc[valid_name_rows].copy().reset_index(drop=True)
    preview["identifiant"] = [f"BIO-S3-{index:03d}" for index in range(1, len(preview) + 1)]
    preview["classe"] = _DEFAULT_CLASS
    preview = preview.loc[:, list(_COLUMNS)]
    duplicates = sorted(
        set(preview.loc[preview["identifiant"].duplicated(keep=False), "identifiant"])
        - {""}
    )
    warnings = [
        f"{len(preview)} étudiant(s) détecté(s). Seuls Nom et Prénom seront utilisés; "
        "les notes et autres colonnes sont ignorées. Les identifiants sont générés."
    ] if len(preview) else ["Aucun nom complet trouvé dans le fichier."]
    return preview, missing, duplicates, warnings


def confirm_import(
    db_path: str | Path,
    filename: str,
    worksheet: str,
    preview: pd.DataFrame,
) -> dict[str, int]:
    imported = rejected = 0
    seen: set[str] = set()
    for record in preview.loc[:, list(_COLUMNS)].to_dict(orient="records"):
        identifier = str(record["identifiant"]).strip()
        if not all(str(record[column]).strip() for column in _COLUMNS) or identifier in seen:
            rejected += 1
            continue
        seen.add(identifier)
        try:
            add_student(
                identifier,
                str(record["nom"]),
                str(record["prenom"]),
                str(record["classe"]),
                db_path,
            )
            imported += 1
        except (DuplicateRecordError, ValueError):
            rejected += 1
    connection = sqlite3.connect(db_path)
    try:
        connection.execute(
            "INSERT INTO import_logs (filename,worksheet,imported_count,rejected_count) "
            "VALUES (?,?,?,?)",
            (Path(filename).name, worksheet, imported, rejected),
        )
        connection.commit()
    finally:
        connection.close()
    return {"imported": imported, "rejected": rejected}
