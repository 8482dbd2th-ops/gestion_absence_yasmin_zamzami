"""Crée une base de démonstration fictive sans jamais écraser une base existante."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from database import (
    add_session,
    add_student,
    connect,
    initialize_database,
    record_attendance,
)


DEMO_DB = Path(__file__).resolve().parent / "data" / "demo.db"


def seed_demo_database(db_path: str | Path = DEMO_DB) -> None:
    initialize_database(db_path)
    connection = connect(db_path)
    try:
        existing = connection.execute(
            "SELECT (SELECT COUNT(*) FROM etudiants) + (SELECT COUNT(*) FROM seances)"
        ).fetchone()[0]
    finally:
        connection.close()
    if existing:
        raise RuntimeError(
            f"La base {db_path} contient déjà des étudiants ou des séances; aucune donnée n'a été modifiée."
        )

    demo_students = [
        ("STU-2401", "El Amrani", "Salma", "ING-1"),
        ("STU-2402", "Benali", "Yassine", "ING-1"),
        ("STU-2403", "Idrissi", "Meryem", "ING-2"),
        ("STU-2404", "Alaoui", "Omar", "ING-2"),
        ("STU-2405", "Bennani", "Lina", "ING-1"),
    ]
    student_ids = [
        add_student(*student, db_path=db_path) for student in demo_students
    ]
    today = date.today()
    sessions = [
        ("PY-01", "Python avancé", today - timedelta(days=5)),
        ("DB-02", "Bases de données", today - timedelta(days=3)),
        ("CV-03", "Vision par ordinateur", today - timedelta(days=1)),
    ]
    session_ids = [
        add_session(code, course, session_date, db_path=db_path)
        for code, course, session_date in sessions
    ]
    present_students = [
        (student_ids[0], session_ids[0]),
        (student_ids[1], session_ids[0]),
        (student_ids[2], session_ids[0]),
        (student_ids[0], session_ids[1]),
        (student_ids[2], session_ids[1]),
        (student_ids[3], session_ids[1]),
        (student_ids[0], session_ids[2]),
        (student_ids[1], session_ids[2]),
        (student_ids[3], session_ids[2]),
        (student_ids[4], session_ids[2]),
    ]
    for student_id, session_id in present_students:
        record_attendance(student_id, session_id, db_path=db_path)


if __name__ == "__main__":
    seed_demo_database()
    print(f"Base de démonstration créée : {DEMO_DB}")
