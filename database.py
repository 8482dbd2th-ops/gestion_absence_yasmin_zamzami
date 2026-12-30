"""Accès SQLite et opérations métier de SmartAttend."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Iterator


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = Path(os.environ.get("SMARTATTEND_DB_PATH", PROJECT_DIR / "data" / "smartattend.db"))


class DatabaseSchemaError(RuntimeError):
    """La base existante n'est pas compatible avec le schéma attendu."""


class DuplicateRecordError(ValueError):
    """Un identifiant ou une présence existe déjà."""


def connect(db_path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Ouvre une connexion courte, avec clés étrangères et résultats nommés."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 10000")
    return connection


@contextmanager
def _connection(db_path: str | Path = DEFAULT_DB_PATH) -> Iterator[sqlite3.Connection]:
    connection = connect(db_path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def _table_names(connection: sqlite3.Connection) -> set[str]:
    return {
        row["name"]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
    }


def _validate_existing_schema(connection: sqlite3.Connection) -> None:
    expected = {
        "etudiants": {"id", "identifiant", "nom", "prenom", "classe", "created_at"},
        "seances": {"id", "code", "cours", "date_seance", "created_at"},
        "presences": {"id", "etudiant_id", "seance_id", "heure"},
    }
    existing = _table_names(connection)
    problems: list[str] = []
    for table, required in expected.items():
        if table not in existing:
            continue
        actual = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
        missing = sorted(required - actual)
        if missing:
            problems.append(f"{table}: colonnes manquantes ({', '.join(missing)})")
        else:
            primary_keys = {
                row["name"] for row in connection.execute(f"PRAGMA table_info({table})") if row["pk"]
            }
            if primary_keys != {"id"}:
                problems.append(f"{table}: la clé primaire attendue est id")

    if "presences" in existing:
        foreign_keys = {
            (row["table"], row["from"], row["to"])
            for row in connection.execute("PRAGMA foreign_key_list(presences)")
        }
        required_fks = {
            ("etudiants", "etudiant_id", "id"),
            ("seances", "seance_id", "id"),
        }
        if not required_fks.issubset(foreign_keys):
            problems.append("presences: clés étrangères vers etudiants(id) et seances(id) absentes")

    if problems:
        raise DatabaseSchemaError(
            "La base existante ne correspond pas au schéma SmartAttend. "
            "Aucune donnée n'a été modifiée. Vérifiez la base TP4 et préparez une migration "
            "explicite avant de relancer. Détails : " + "; ".join(problems)
        )


def initialize_database(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    """Migration additive et sécurisée : aucune table ni donnée existante n'est supprimée."""
    connection = connect(db_path)
    try:
        _validate_existing_schema(connection)
        with connection:
            statements = (
                """
            CREATE TABLE IF NOT EXISTS etudiants (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                identifiant TEXT NOT NULL UNIQUE,
                nom TEXT NOT NULL,
                prenom TEXT NOT NULL,
                classe TEXT NOT NULL,
                programme TEXT,
                groupe_id INTEGER,
                actif INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """,
                """
            CREATE TABLE IF NOT EXISTS seances (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                cours TEXT NOT NULL,
                date_seance TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """,
                """
            CREATE TABLE IF NOT EXISTS presences (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                etudiant_id INTEGER NOT NULL,
                seance_id INTEGER NOT NULL,
                heure TEXT NOT NULL,
                statut TEXT NOT NULL DEFAULT 'present',
                module_id INTEGER,
                enseignant_id INTEGER,
                commentaire TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (etudiant_id, seance_id),
                FOREIGN KEY (etudiant_id) REFERENCES etudiants(id) ON DELETE RESTRICT,
                FOREIGN KEY (seance_id) REFERENCES seances(id) ON DELETE RESTRICT
            )
            """,
                "CREATE INDEX IF NOT EXISTS idx_presences_seance ON presences(seance_id)",
                "CREATE INDEX IF NOT EXISTS idx_presences_etudiant ON presences(etudiant_id)",
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    full_name TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('administrateur','enseignant','gestionnaire','etudiant')),
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS enseignants (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    numero TEXT UNIQUE,
                    nom TEXT NOT NULL,
                    prenom TEXT NOT NULL,
                    email TEXT,
                    actif INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS groupes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code TEXT NOT NULL UNIQUE,
                    nom TEXT NOT NULL,
                    programme TEXT,
                    actif INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS modules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code TEXT NOT NULL UNIQUE,
                    nom TEXT NOT NULL,
                    semestre TEXT,
                    enseignant_id INTEGER,
                    actif INTEGER NOT NULL DEFAULT 1,
                    FOREIGN KEY (enseignant_id) REFERENCES enseignants(id)
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS emploi_du_temps (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    jour TEXT NOT NULL,
                    heure_debut TEXT,
                    heure_fin TEXT,
                    module_id INTEGER NOT NULL,
                    enseignant_id INTEGER NOT NULL,
                    groupe_id INTEGER NOT NULL,
                    salle TEXT,
                    type_cours TEXT NOT NULL DEFAULT 'Cours',
                    semaines TEXT,
                    actif INTEGER NOT NULL DEFAULT 1,
                    FOREIGN KEY (module_id) REFERENCES modules(id),
                    FOREIGN KEY (enseignant_id) REFERENCES enseignants(id),
                    FOREIGN KEY (groupe_id) REFERENCES groupes(id)
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS justifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    etudiant_id INTEGER NOT NULL,
                    module_id INTEGER,
                    date_absence TEXT NOT NULL,
                    motif TEXT NOT NULL,
                    document_path TEXT,
                    statut TEXT NOT NULL DEFAULT 'pending',
                    decision_commentaire TEXT,
                    decideur_id INTEGER,
                    submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    decided_at TEXT,
                    FOREIGN KEY (etudiant_id) REFERENCES etudiants(id),
                    FOREIGN KEY (module_id) REFERENCES modules(id),
                    FOREIGN KEY (decideur_id) REFERENCES users(id)
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    titre TEXT NOT NULL,
                    message TEXT NOT NULL,
                    niveau TEXT NOT NULL DEFAULT 'info',
                    lu INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users(id)
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS activity_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    action TEXT NOT NULL,
                    details TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users(id)
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS import_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    filename TEXT NOT NULL,
                    worksheet TEXT NOT NULL,
                    imported_count INTEGER NOT NULL,
                    rejected_count INTEGER NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """,
            )
            for statement in statements:
                connection.execute(statement)
            _ensure_additive_columns(connection)
        _validate_existing_schema(connection)
    finally:
        connection.close()


def _validate_uniqueness(connection: sqlite3.Connection) -> None:
    for table, column in (("etudiants", "identifiant"), ("seances", "code")):
        column_is_unique = False
        for index in connection.execute(f"PRAGMA index_list({table})"):
            if index["unique"]:
                columns = [
                    row["name"] for row in connection.execute(f"PRAGMA index_info({index['name']})")
                ]
                if columns == [column]:
                    column_is_unique = True
        if not column_is_unique:
            raise DatabaseSchemaError(
                f"La contrainte d'unicité {table}.{column} est absente. "
                "Aucune migration automatique n'a été effectuée."
            )
    attendance_unique = False
    for index in connection.execute("PRAGMA index_list(presences)"):
        if index["unique"]:
            columns = [
                row["name"] for row in connection.execute(f"PRAGMA index_info({index['name']})")
            ]
            if columns == ["etudiant_id", "seance_id"]:
                attendance_unique = True
    if not attendance_unique:
        raise DatabaseSchemaError(
            "La contrainte empêchant les présences en double est absente. "
            "Aucune migration automatique n'a été effectuée."
        )


def _ensure_additive_columns(connection: sqlite3.Connection) -> None:
    """Ajoute les nouvelles colonnes aux bases existantes sans supprimer les anciennes."""
    expected_columns = {
        "etudiants": (
            ("programme", "TEXT"),
            ("groupe_id", "INTEGER"),
            ("actif", "INTEGER NOT NULL DEFAULT 1"),
        ),
        "seances": (
            ("module_id", "INTEGER"),
            ("enseignant_id", "INTEGER"),
            ("groupe_id", "INTEGER"),
            ("statut", "TEXT NOT NULL DEFAULT 'planifiee'"),
        ),
        "presences": (
            ("statut", "TEXT NOT NULL DEFAULT 'present'"),
            ("module_id", "INTEGER"),
            ("enseignant_id", "INTEGER"),
            ("commentaire", "TEXT"),
            ("created_at", "TEXT"),
        ),
    }
    for table, columns in expected_columns.items():
        existing = {
            row["name"]
            for row in connection.execute(f"PRAGMA table_info({table})")
        }
        for name, definition in columns:
            if name not in existing:
                connection.execute(
                    f"ALTER TABLE {table} ADD COLUMN {name} {definition}"
                )


def add_student(
    identifiant: str, nom: str, prenom: str, classe: str, db_path: str | Path = DEFAULT_DB_PATH
) -> int:
    fields = [identifiant.strip(), nom.strip(), prenom.strip(), classe.strip()]
    if not all(fields):
        raise ValueError("Tous les champs étudiant sont obligatoires.")
    try:
        with _connection(db_path) as connection:
            cursor = connection.execute(
                "INSERT INTO etudiants (identifiant, nom, prenom, classe) VALUES (?, ?, ?, ?)",
                fields,
            )
            return int(cursor.lastrowid)
    except sqlite3.IntegrityError as exc:
        if "identifiant" in str(exc).lower() or "unique" in str(exc).lower():
            raise DuplicateRecordError("Cet identifiant étudiant existe déjà.") from exc
        raise


def update_student(
    student_id: int,
    identifiant: str,
    nom: str,
    prenom: str,
    classe: str,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> None:
    fields = [identifiant.strip(), nom.strip(), prenom.strip(), classe.strip()]
    if not all(fields):
        raise ValueError("Tous les champs étudiant sont obligatoires.")
    try:
        with _connection(db_path) as connection:
            cursor = connection.execute(
                "UPDATE etudiants SET identifiant=?, nom=?, prenom=?, classe=? WHERE id=?",
                (*fields, student_id),
            )
            if cursor.rowcount == 0:
                raise ValueError("Étudiant introuvable.")
    except sqlite3.IntegrityError as exc:
        raise DuplicateRecordError("Cet identifiant étudiant existe déjà.") from exc


def delete_student(student_id: int, db_path: str | Path = DEFAULT_DB_PATH) -> None:
    with _connection(db_path) as connection:
        try:
            cursor = connection.execute("DELETE FROM etudiants WHERE id=?", (student_id,))
        except sqlite3.IntegrityError as exc:
            raise ValueError(
                "Suppression impossible : cet étudiant possède un historique de présence."
            ) from exc
        if cursor.rowcount == 0:
            raise ValueError("Étudiant introuvable.")


def list_students(search: str = "", db_path: str | Path = DEFAULT_DB_PATH) -> list[dict]:
    term = f"%{search.strip()}%"
    with _connection(db_path) as connection:
        rows = connection.execute(
            """
            SELECT id, identifiant, nom, prenom, classe, created_at
            FROM etudiants
            WHERE identifiant LIKE ? OR nom LIKE ? OR prenom LIKE ? OR classe LIKE ?
            ORDER BY nom COLLATE NOCASE, prenom COLLATE NOCASE
            """,
            (term, term, term, term),
        ).fetchall()
        return [dict(row) for row in rows]


def add_session(
    code: str, cours: str, date_seance: date | str, db_path: str | Path = DEFAULT_DB_PATH
) -> int:
    code, cours = code.strip(), cours.strip()
    normalized_date = date_seance.isoformat() if isinstance(date_seance, date) else str(date_seance).strip()
    if not code or not cours or not normalized_date:
        raise ValueError("Le code, le cours et la date de séance sont obligatoires.")
    try:
        datetime.strptime(normalized_date, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("La date doit être au format AAAA-MM-JJ.") from exc
    try:
        with _connection(db_path) as connection:
            cursor = connection.execute(
                "INSERT INTO seances (code, cours, date_seance) VALUES (?, ?, ?)",
                (code, cours, normalized_date),
            )
            return int(cursor.lastrowid)
    except sqlite3.IntegrityError as exc:
        raise DuplicateRecordError("Ce code de séance existe déjà.") from exc


def update_session(
    session_id: int,
    code: str,
    cours: str,
    date_seance: date | str,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> None:
    code, cours = code.strip(), cours.strip()
    normalized_date = date_seance.isoformat() if isinstance(date_seance, date) else str(date_seance).strip()
    if not code or not cours:
        raise ValueError("Le code et le cours sont obligatoires.")
    try:
        datetime.strptime(normalized_date, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("La date doit être au format AAAA-MM-JJ.") from exc
    try:
        with _connection(db_path) as connection:
            cursor = connection.execute(
                "UPDATE seances SET code=?, cours=?, date_seance=? WHERE id=?",
                (code, cours, normalized_date, session_id),
            )
            if cursor.rowcount == 0:
                raise ValueError("Séance introuvable.")
    except sqlite3.IntegrityError as exc:
        raise DuplicateRecordError("Ce code de séance existe déjà.") from exc


def delete_session(session_id: int, db_path: str | Path = DEFAULT_DB_PATH) -> None:
    with _connection(db_path) as connection:
        try:
            cursor = connection.execute("DELETE FROM seances WHERE id=?", (session_id,))
        except sqlite3.IntegrityError as exc:
            raise ValueError(
                "Suppression impossible : cette séance possède un historique de présence."
            ) from exc
        if cursor.rowcount == 0:
            raise ValueError("Séance introuvable.")


def list_sessions(search: str = "", db_path: str | Path = DEFAULT_DB_PATH) -> list[dict]:
    term = f"%{search.strip()}%"
    with _connection(db_path) as connection:
        rows = connection.execute(
            """
            SELECT id, code, cours, date_seance, created_at
            FROM seances
            WHERE code LIKE ? OR cours LIKE ? OR date_seance LIKE ?
            ORDER BY date_seance DESC, id DESC
            """,
            (term, term, term),
        ).fetchall()
        return [dict(row) for row in rows]


def record_attendance(
    student_id: int, session_id: int, db_path: str | Path = DEFAULT_DB_PATH
) -> str:
    timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
    try:
        with _connection(db_path) as connection:
            connection.execute(
                "INSERT INTO presences (etudiant_id, seance_id, heure) VALUES (?, ?, ?)",
                (student_id, session_id, timestamp),
            )
        return timestamp
    except sqlite3.IntegrityError as exc:
        if "UNIQUE" in str(exc).upper():
            raise DuplicateRecordError(
                "La présence de cet étudiant est déjà enregistrée pour cette séance."
            ) from exc
        raise ValueError("Étudiant ou séance introuvable.") from exc


def record_attendance_status(
    student_id: int,
    session_id: int,
    status: str,
    commentaire: str = "",
    db_path: str | Path = DEFAULT_DB_PATH,
) -> str:
    if status not in {"present", "absent", "late", "excused"}:
        raise ValueError("Statut de présence invalide.")
    timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
    try:
        with _connection(db_path) as connection:
            connection.execute(
                "INSERT INTO presences "
                "(etudiant_id,seance_id,heure,statut,commentaire,created_at) "
                "VALUES (?,?,?,?,?,?)",
                (student_id, session_id, timestamp, status, commentaire.strip(), timestamp),
            )
        return timestamp
    except sqlite3.IntegrityError as exc:
        if "UNIQUE" in str(exc).upper():
            raise DuplicateRecordError(
                "Cette présence est déjà enregistrée pour cet étudiant et cette séance."
            ) from exc
        raise ValueError("Étudiant ou séance introuvable.") from exc


def dashboard_stats(db_path: str | Path = DEFAULT_DB_PATH) -> dict:
    with _connection(db_path) as connection:
        students = connection.execute("SELECT COUNT(*) FROM etudiants").fetchone()[0]
        sessions = connection.execute("SELECT COUNT(*) FROM seances").fetchone()[0]
        attendance = connection.execute(
            "SELECT COUNT(*) FROM presences WHERE statut IN ('present','excused')"
        ).fetchone()[0]
        absences = connection.execute(
            "SELECT COUNT(*) FROM presences WHERE statut='absent'"
        ).fetchone()[0]
        justified = connection.execute(
            "SELECT COUNT(*) FROM justifications WHERE statut='approved'"
        ).fetchone()[0]
        expected = students * sessions
        return {
            "students": students,
            "sessions": sessions,
            "attendance": attendance,
            "absences": absences,
            "justified": justified,
            "unjustified": max(absences - justified, 0),
            "rate": (attendance / expected * 100) if expected else 0.0,
        }


def recent_attendance(limit: int = 8, db_path: str | Path = DEFAULT_DB_PATH) -> list[dict]:
    with _connection(db_path) as connection:
        rows = connection.execute(
            """
            SELECT e.identifiant, e.nom, e.prenom, s.code, s.cours, p.heure
            FROM presences p
            JOIN etudiants e ON e.id = p.etudiant_id
            JOIN seances s ON s.id = p.seance_id
            ORDER BY p.heure DESC, p.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]


def attendance_by_session(db_path: str | Path = DEFAULT_DB_PATH) -> list[dict]:
    with _connection(db_path) as connection:
        rows = connection.execute(
            """
            SELECT s.id, s.code, s.cours, s.date_seance,
                   SUM(CASE WHEN p.statut='present' THEN 1 ELSE 0 END) AS presents,
                   SUM(CASE WHEN p.statut='absent' THEN 1 ELSE 0 END) AS absents
            FROM seances s
            LEFT JOIN presences p ON p.seance_id = s.id
            GROUP BY s.id
            ORDER BY s.date_seance
            """
        ).fetchall()
        return [dict(row) for row in rows]


def attendance_trend(db_path: str | Path = DEFAULT_DB_PATH) -> list[dict]:
    with _connection(db_path) as connection:
        rows = connection.execute(
            """
            SELECT s.date_seance AS date, COUNT(p.id) AS presences
            FROM seances s
            LEFT JOIN presences p ON p.seance_id = s.id
            GROUP BY s.date_seance
            ORDER BY s.date_seance
            """
        ).fetchall()
        return [dict(row) for row in rows]


def log_activity(db_path: str | Path, user_id: int | None, action: str, details: str = "") -> None:
    with _connection(db_path) as connection:
        connection.execute(
            "INSERT INTO activity_logs (user_id,action,details) VALUES (?,?,?)",
            (user_id, action, details[:2000]),
        )
