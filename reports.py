"""Préparation des rapports de présence et des exports CSV."""

from __future__ import annotations

from datetime import date
from io import BytesIO
from pathlib import Path

import pandas as pd

from database import DEFAULT_DB_PATH, connect


REPORT_COLUMNS = [
    "identifiant",
    "nom",
    "prenom",
    "classe",
    "code_seance",
    "cours",
    "date_seance",
    "statut",
    "heure_presence",
]
WARNING_MIN_SESSIONS = 3
WARNING_THRESHOLDS = {
    "Vigilance": 10.0,
    "Avertissement niveau 1": 20.0,
    "Avertissement niveau 2": 30.0,
}


def attendance_report(
    student_id: int | None = None,
    course: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> pd.DataFrame:
    """Construit les lignes présent/absent sans insérer de ligne pour une absence."""
    query = """
        SELECT e.id AS etudiant_id, e.identifiant, e.nom, e.prenom, e.classe,
               s.id AS seance_id, s.code AS code_seance, s.cours, s.date_seance,
               CASE
                 WHEN p.id IS NULL THEN 'Absent'
                 WHEN p.statut='absent' THEN 'Absent'
                 WHEN p.statut='late' THEN 'Retard'
                 WHEN p.statut='excused' THEN 'Excusé'
                 ELSE 'Présent'
               END AS statut,
               p.heure AS heure_presence
        FROM etudiants e
        CROSS JOIN seances s
        LEFT JOIN presences p
          ON p.etudiant_id = e.id AND p.seance_id = s.id
        WHERE 1=1
    """
    parameters: list[object] = []
    if student_id is not None:
        query += " AND e.id = ?"
        parameters.append(student_id)
    if course:
        query += " AND s.cours = ?"
        parameters.append(course)
    if start_date:
        query += " AND s.date_seance >= ?"
        parameters.append(start_date)
    if end_date:
        query += " AND s.date_seance <= ?"
        parameters.append(end_date)
    query += " ORDER BY s.date_seance DESC, s.code, e.nom, e.prenom"

    connection = connect(db_path)
    try:
        frame = pd.read_sql_query(query, connection, params=parameters)
    finally:
        connection.close()
    return frame


def student_rates(db_path: str | Path = DEFAULT_DB_PATH) -> pd.DataFrame:
    connection = connect(db_path)
    try:
        frame = pd.read_sql_query(
            """
            SELECT e.id AS etudiant_id, e.identifiant, e.nom, e.prenom, e.classe,
                   COUNT(DISTINCT s.id) AS seances_total,
                   COUNT(DISTINCT CASE WHEN p.statut IN ('present','excused') THEN p.seance_id END) AS presences,
                   COUNT(DISTINCT CASE WHEN p.statut='absent' THEN p.seance_id END) AS absences
            FROM etudiants e
            LEFT JOIN seances s ON 1=1
            LEFT JOIN presences p ON p.etudiant_id=e.id AND p.seance_id=s.id
            GROUP BY e.id
            ORDER BY e.nom, e.prenom
            """,
            connection,
        )
    finally:
        connection.close()
    frame["taux_presence"] = frame.apply(
        lambda row: row["presences"] / row["seances_total"] * 100
        if row["seances_total"]
        else 0.0,
        axis=1,
    )
    frame["taux_absence"] = 100 - frame["taux_presence"]
    return frame


def attendance_warnings(db_path: str | Path = DEFAULT_DB_PATH) -> pd.DataFrame:
    """Calcule des niveaux d'alerte d'exemple à partir des séances échues."""
    report = attendance_report(end_date=date.today().isoformat(), db_path=db_path)
    columns = [
        "etudiant_id",
        "identifiant",
        "nom",
        "prenom",
        "classe",
        "seances_analysees",
        "absences",
        "taux_absence",
        "type_avertissement",
    ]
    if report.empty:
        return pd.DataFrame(columns=columns)

    summary = (
        report.groupby(
            ["etudiant_id", "identifiant", "nom", "prenom", "classe"],
            as_index=False,
            dropna=False,
        )
        .agg(
            seances_analysees=("seance_id", "nunique"),
            absences=("statut", lambda statuses: int((statuses == "Absent").sum())),
        )
    )
    summary["taux_absence"] = (
        summary["absences"] / summary["seances_analysees"] * 100
    ).round(1)

    def warning_type(row: pd.Series) -> str:
        if row["seances_analysees"] < WARNING_MIN_SESSIONS:
            return "Données insuffisantes"
        rate = row["taux_absence"]
        if rate >= WARNING_THRESHOLDS["Avertissement niveau 2"]:
            return "Avertissement niveau 2"
        if rate >= WARNING_THRESHOLDS["Avertissement niveau 1"]:
            return "Avertissement niveau 1"
        if rate >= WARNING_THRESHOLDS["Vigilance"]:
            return "Vigilance"
        return "Aucun"

    summary["type_avertissement"] = summary.apply(warning_type, axis=1)
    return summary.loc[:, columns].sort_values(
        ["taux_absence", "nom", "prenom"], ascending=[False, True, True]
    ).reset_index(drop=True)


def csv_export(frame: pd.DataFrame) -> bytes:
    """Encode un CSV UTF-8 avec BOM pour une ouverture correcte dans Excel."""
    return frame.to_csv(index=False).encode("utf-8-sig")


def pdf_export(frame: pd.DataFrame, title: str = "Rapport SmartAttend") -> bytes:
    """Produit un PDF simple contenant les colonnes autorisées du rapport."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        rightMargin=28,
        leftMargin=28,
        topMargin=28,
        bottomMargin=28,
    )
    styles = getSampleStyleSheet()
    story = [Paragraph(title, styles["Title"]), Spacer(1, 10)]
    story.append(Paragraph("Rapport généré par SmartAttend", styles["Normal"]))
    story.append(Spacer(1, 12))
    if frame.empty:
        data = [["Aucune donnée"]]
    else:
        columns = list(frame.columns)[:8]
        data = [columns] + frame[columns].fillna("").astype(str).head(100).values.tolist()
    table = Table(data, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2866d6")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#d8e2ef")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(table)
    document.build(story)
    return buffer.getvalue()
