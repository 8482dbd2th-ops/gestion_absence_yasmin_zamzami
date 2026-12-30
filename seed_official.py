"""Initialisation idempotente du compte admin, de la liste et du planning fournis."""

from __future__ import annotations

import csv
import os
import sqlite3
from pathlib import Path

from auth import create_user
from database import DEFAULT_DB_PATH

PROJECT_DIR = Path(__file__).resolve().parent
ROSTER_PATH = PROJECT_DIR / "data" / "students_biotech.csv"
GROUP_CODE = "BIO-S3"
GROUP_NAME = "2e Année Cycle Ingénieur — Génie Biotechnologie (Semestre 3)"
PROGRAM = "Génie Biotechnologie"
ROOM = "Bât. Santé, salle 08"

_TIMETABLE = (
    ("Lundi", "08:30", "10:25", "Biochimie Appliquée", "SALHI", "S2-S14", "Cours"),
    ("Lundi", "10:35", "12:30", "Technologie des omics", "TADLAOUI", "S2-S14", "Cours"),
    ("Lundi", "13:30", "17:30", "EPS", "ADDI", "S2-S12", "EPS"),
    ("Mardi", "08:30", "10:25", "Pharmacologie/Toxicologie", "GHANNAME", "S2-S14", "Cours"),
    ("Mardi", "10:35", "12:30", "Pharmacologie/Toxicologie", "GHANNAME", "S2-S14", "Cours"),
    ("Mardi", "13:30", "17:30", "Technologie de l’intelligence artificielle", "BELHADDAOUI", "S2-S14", "Cours"),
    ("Mercredi", "08:30", "10:25", "Français", "RIAD", "S2-S14", "Cours"),
    ("Mercredi", "10:35", "12:30", "Technologie des omics", "TADLAOUI", "S2-S14", "Cours"),
    ("Mercredi", "13:30", "15:25", "TP Histologie et biologie du développement", "GHANNAME", "S9-S10", "TP"),
    ("Mercredi", "15:35", "17:30", "TP Biochimie appliquée et Biochimie clinique", "SALHI", "S11-S13", "TP"),
    ("Jeudi", "08:30", "10:25", "Biochimie Clinique", "SALHI", "S2-S14", "Cours"),
    ("Jeudi", "10:35", "12:30", "Anglais", "BELHAJ", "S2-S14", "Cours"),
    ("Jeudi", "13:30", "15:25", "TP Nanobiotechnologie", "MOUSSAFIR", "S8-S9", "TP"),
    ("Jeudi", "15:35", "17:30", "TP Technologies des OMICS", "TADLAOUI", "S10-S11", "TP"),
    ("Vendredi", "08:30", "10:25", "Histologie", "GHANNAME", "S2-S14", "Cours"),
    ("Vendredi", "10:35", "12:30", "Biologie du développement", "GHANNAME", "S2-S14", "Cours"),
    ("Vendredi", "14:30", "17:30", "Nanotechnologie", "MOUSSAFIR", "S2-S14", "Cours"),
)


def seed_administrator(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    connection = sqlite3.connect(db_path)
    try:
        existing = connection.execute("SELECT 1 FROM users LIMIT 1").fetchone()
    finally:
        connection.close()
    if existing:
        return
    username = os.environ.get("SMARTATTEND_ADMIN_USERNAME", "administrateur")
    password = os.environ.get("SMARTATTEND_ADMIN_PASSWORD", "Admin2026!")
    create_user(username, password, "Administrateur SmartAttend", "administrateur", db_path)


def seed_student_roster(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    """Ajoute uniquement les noms et prénoms du fichier nettoyé, sans notes."""
    with ROSTER_PATH.open(encoding="utf-8-sig", newline="") as roster_file:
        reader = csv.DictReader(roster_file)
        if reader.fieldnames is None or not {"nom", "prenom"}.issubset(reader.fieldnames):
            raise ValueError(f"Le fichier de liste doit contenir les colonnes nom,prenom : {ROSTER_PATH}")
        records = [
            (row["nom"].strip(), row["prenom"].strip())
            for row in reader
            if row["nom"].strip() and row["prenom"].strip()
        ]

    connection = sqlite3.connect(db_path)
    try:
        existing_names = {
            (row[0].strip().casefold(), row[1].strip().casefold())
            for row in connection.execute("SELECT nom,prenom FROM etudiants")
        }
        used_ids = {row[0] for row in connection.execute("SELECT identifiant FROM etudiants")}
        with connection:
            for index, (nom, prenom) in enumerate(records, start=1):
                name_key = (nom.casefold(), prenom.casefold())
                if name_key in existing_names:
                    continue
                base_id = f"BIO-S3-{index:03d}"
                identifiant = base_id
                suffix = 1
                while identifiant in used_ids:
                    suffix += 1
                    identifiant = f"{base_id}-{suffix}"
                connection.execute(
                    "INSERT INTO etudiants (identifiant,nom,prenom,classe) VALUES (?,?,?,?)",
                    (identifiant, nom, prenom, "Génie Biotechnologie S3"),
                )
                used_ids.add(identifiant)
                existing_names.add(name_key)
    finally:
        connection.close()


def seed_official_timetable(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    """Ajoute idempotemment le planning reproduit depuis l'image fournie."""
    connection = sqlite3.connect(db_path)
    try:
        # Retire uniquement l'entrée de démonstration ajoutée par la version précédente.
        connection.execute(
            "DELETE FROM emploi_du_temps WHERE id IN ("
            "SELECT e.id FROM emploi_du_temps e "
            "JOIN modules m ON m.id=e.module_id JOIN groupes g ON g.id=e.groupe_id "
            "WHERE m.code='DEMO-MOD-01' AND g.code='DEMO-G1')"
        )
        connection.execute(
            "INSERT OR IGNORE INTO groupes (code,nom,programme) VALUES (?,?,?)",
            (GROUP_CODE, GROUP_NAME, PROGRAM),
        )
        group_id = connection.execute(
            "SELECT id FROM groupes WHERE code=?", (GROUP_CODE,)
        ).fetchone()[0]
        teacher_ids: dict[str, int] = {}
        module_ids: dict[str, int] = {}
        with connection:
            for teacher in sorted({entry[4] for entry in _TIMETABLE}):
                number = f"BIO-S3-{teacher}"
                connection.execute(
                    "INSERT OR IGNORE INTO enseignants (numero,nom,prenom,email) VALUES (?,?,?,?)",
                    (number, f"Pr. {teacher}", "", ""),
                )
                teacher_ids[teacher] = connection.execute(
                    "SELECT id FROM enseignants WHERE numero=?", (number,)
                ).fetchone()[0]

            for index, module in enumerate(sorted({entry[3] for entry in _TIMETABLE}), start=1):
                code = f"BIO-S3-M{index:02d}"
                teacher = next(entry[4] for entry in _TIMETABLE if entry[3] == module)
                connection.execute(
                    "INSERT OR IGNORE INTO modules (code,nom,semestre,enseignant_id) "
                    "VALUES (?,?,?,?)",
                    (code, module, "S3", teacher_ids[teacher]),
                )
                module_ids[module] = connection.execute(
                    "SELECT id FROM modules WHERE code=?", (code,)
                ).fetchone()[0]

            for day, start, end, module, teacher, weeks, lesson_type in _TIMETABLE:
                exists = connection.execute(
                    "SELECT 1 FROM emploi_du_temps "
                    "WHERE jour=? AND heure_debut=? AND heure_fin=? AND module_id=? "
                    "AND enseignant_id=? AND groupe_id=? AND semaines=?",
                    (day, start, end, module_ids[module], teacher_ids[teacher], group_id, weeks),
                ).fetchone()
                if exists:
                    continue
                connection.execute(
                    "INSERT INTO emploi_du_temps "
                    "(jour,heure_debut,heure_fin,module_id,enseignant_id,groupe_id,salle,type_cours,semaines) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        day, start, end, module_ids[module], teacher_ids[teacher],
                        group_id, ROOM, lesson_type, weeks,
                    ),
                )
    finally:
        connection.close()
