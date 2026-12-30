"""Analyses locales des présences, sans envoi de données vers un service externe."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from database import DEFAULT_DB_PATH


def _statistics(db_path: str | Path) -> dict[str, int | float]:
    connection = sqlite3.connect(db_path)
    try:
        students = int(connection.execute("SELECT COUNT(*) FROM etudiants").fetchone()[0])
        sessions = int(connection.execute("SELECT COUNT(*) FROM seances").fetchone()[0])
        attendance = int(
            connection.execute(
                "SELECT COUNT(*) FROM presences WHERE statut IN ('present','late')"
            ).fetchone()[0]
        )
        total = students * sessions
        return {
            "students": students,
            "sessions": sessions,
            "attendance": attendance,
            "rate": round(attendance / total * 100, 1) if total else 0.0,
        }
    finally:
        connection.close()


def local_summary(db_path: str | Path = DEFAULT_DB_PATH) -> str:
    stats = _statistics(db_path)
    return (
        f"La base contient {stats['students']} étudiant(s), {stats['sessions']} séance(s) "
        f"et {stats['attendance']} présence(s) ou retard(s) enregistrés. "
        f"Le taux global calculé est de {stats['rate']} %."
    )


def external_summary(db_path: str | Path = DEFAULT_DB_PATH) -> tuple[str, str]:
    return local_summary(db_path), "Analyse locale (aucun service externe configuré)"


def answer_question(
    question: str, db_path: str | Path = DEFAULT_DB_PATH
) -> tuple[str, str]:
    if not question.strip():
        raise ValueError("Saisissez une question.")
    return local_summary(db_path), "Statistiques SQLite locales"
