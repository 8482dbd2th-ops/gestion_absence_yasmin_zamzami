"""Authentification locale et gestion des rôles SmartAttend."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import sqlite3
from pathlib import Path

from database import DEFAULT_DB_PATH

_ITERATIONS = 310_000
_ROLES = {"administrateur", "enseignant", "gestionnaire", "etudiant"}


def _password_hash(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _ITERATIONS)
    return "pbkdf2_sha256${}${}${}".format(
        _ITERATIONS,
        base64.urlsafe_b64encode(salt).decode("ascii"),
        base64.urlsafe_b64encode(digest).decode("ascii"),
    )


def _verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, iterations, salt, expected = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            base64.urlsafe_b64decode(salt.encode("ascii")),
            int(iterations),
        )
        return hmac.compare_digest(
            digest, base64.urlsafe_b64decode(expected.encode("ascii"))
        )
    except (ValueError, TypeError):
        return False


def create_user(
    username: str,
    password: str,
    full_name: str,
    role: str,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> int:
    username, full_name = username.strip(), full_name.strip()
    if not username or not full_name:
        raise ValueError("Le nom d’utilisateur et le nom complet sont obligatoires.")
    if len(password) < 8:
        raise ValueError("Le mot de passe doit contenir au moins 8 caractères.")
    if role not in _ROLES:
        raise ValueError("Rôle invalide.")
    connection = sqlite3.connect(db_path)
    try:
        cursor = connection.execute(
            "INSERT INTO users (username,password_hash,full_name,role) VALUES (?,?,?,?)",
            (username, _password_hash(password), full_name, role),
        )
        connection.commit()
        return int(cursor.lastrowid)
    except sqlite3.IntegrityError as error:
        if "username" in str(error).lower() or "unique" in str(error).lower():
            raise ValueError("Ce nom d’utilisateur existe déjà.") from error
        raise
    finally:
        connection.close()


def authenticate(
    username: str, password: str, db_path: str | Path = DEFAULT_DB_PATH
) -> dict | None:
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    try:
        row = connection.execute(
            "SELECT id,username,password_hash,full_name,role,active FROM users WHERE username=?",
            (username.strip(),),
        ).fetchone()
        if row is None or not row["active"] or not _verify_password(password, row["password_hash"]):
            return None
        return {key: row[key] for key in ("id", "username", "full_name", "role")}
    finally:
        connection.close()


def require_role(user: dict | None, allowed_roles: tuple[str, ...]) -> bool:
    return bool(user and user.get("role") in allowed_roles)
