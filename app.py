"""Interface Streamlit de SmartAttend."""

from __future__ import annotations

import sqlite3
from datetime import date

import pandas as pd
import plotly.express as px
import streamlit as st
from pathlib import Path

from auth import authenticate, create_user, require_role
from ai_assistant import answer_question, external_summary, local_summary
from excel_import import confirm_import, list_excel_sheets, read_preview
from seed_official import seed_administrator, seed_official_timetable, seed_student_roster

from database import (
    DEFAULT_DB_PATH,
    DatabaseSchemaError,
    DuplicateRecordError,
    add_session,
    add_student,
    attendance_by_session,
    attendance_trend,
    dashboard_stats,
    delete_session,
    delete_student,
    initialize_database,
    list_sessions,
    list_students,
    recent_attendance,
    record_attendance,
    record_attendance_status,
    update_session,
    update_student,
)
from face_detection import FaceDetectionError, detect_faces
from reports import attendance_report, attendance_warnings, csv_export, pdf_export, student_rates


st.set_page_config(
    page_title="SmartAttend | Présences étudiantes",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@500;600;700;800&display=swap');
    :root { --navy:#10243a; --blue:#2866d6; --aqua:#16b8a6; --muted:#738297; }
    html, body, [class*="css"] { font-family:'DM Sans',sans-serif; }
    .stApp { background:#f5f8fc; color:#182b42; }
    [data-testid="stSidebar"] { background:linear-gradient(180deg,#10243a 0%,#183b5d 100%); }
    [data-testid="stSidebar"] * { color:#eef6ff; }
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p { color:#c3d4e7; }
    h1,h2,h3 { font-family:'Manrope',sans-serif; color:#10243a; letter-spacing:-.025em; }
    h1 { font-weight:800; }
    .eyebrow { color:#2866d6; text-transform:uppercase; font-size:.72rem; font-weight:700; letter-spacing:.12em; }
    .page-subtitle { color:#738297; margin-top:-.8rem; margin-bottom:1.4rem; }
    .metric-card { background:#fff; border:1px solid #e8eef5; border-radius:16px; padding:20px 22px; min-height:126px; box-shadow:0 5px 22px rgba(27,55,84,.04); }
    .metric-label { color:#738297; font-size:.82rem; font-weight:600; }
    .metric-value { color:#10243a; font:800 1.85rem 'Manrope',sans-serif; margin-top:8px; }
    .metric-accent { color:#16a99a; font-size:.78rem; margin-top:2px; }
    .section-card { background:#fff; border:1px solid #e8eef5; border-radius:16px; padding:22px; box-shadow:0 5px 22px rgba(27,55,84,.035); }
    .stButton>button, .stDownloadButton>button { border-radius:9px; font-weight:600; }
    .stButton>button[kind="primary"], .stDownloadButton>button { background:#2866d6; border-color:#2866d6; }
    div[data-testid="stDataFrame"] { border:1px solid #e8eef5; border-radius:12px; overflow:hidden; }
    div[data-testid="stAlert"] { border-radius:12px; }
    </style>
    """,
    unsafe_allow_html=True,
)

try:
    initialize_database(DEFAULT_DB_PATH)
    seed_administrator(DEFAULT_DB_PATH)
    seed_student_roster(DEFAULT_DB_PATH)
    seed_official_timetable(DEFAULT_DB_PATH)
except (DatabaseSchemaError, OSError, sqlite3.Error) as error:
    st.error(f"Impossible d'ouvrir la base de données : {error}")
    st.stop()


def heading(title: str, subtitle: str, eyebrow: str = "SMARTATTEND / ESPACE UNIVERSITAIRE") -> None:
    st.markdown(f'<div class="eyebrow">{eyebrow}</div>', unsafe_allow_html=True)
    st.title(title)
    st.markdown(f'<div class="page-subtitle">{subtitle}</div>', unsafe_allow_html=True)


def metric_card(label: str, value: str, hint: str) -> None:
    st.markdown(
        f'<div class="metric-card"><div class="metric-label">{label}</div>'
        f'<div class="metric-value">{value}</div><div class="metric-accent">{hint}</div></div>',
        unsafe_allow_html=True,
    )


def student_label(student: dict) -> str:
    return f"{student['identifiant']} · {student['prenom']} {student['nom']} — {student['classe']}"


def session_label(session: dict) -> str:
    return f"{session['code']} · {session['cours']} — {session['date_seance']}"


if "user" not in st.session_state:
    st.session_state.user = None

if st.session_state.user is None:
    left, center, right = st.columns([1, 1.25, 1])
    with center:
        st.markdown("<br><br>", unsafe_allow_html=True)
        st.markdown("## 🎓 SmartAttend")
        st.markdown("### Connexion sécurisée")
        with st.form("login_form"):
            username = st.text_input("Nom d’utilisateur")
            password = st.text_input("Mot de passe", type="password")
            submitted = st.form_submit_button("Se connecter", type="primary")
        if submitted:
            user = authenticate(username, password, DEFAULT_DB_PATH)
            if user:
                st.session_state.user = user
                log_payload = (
                    "Connexion",
                    f"Utilisateur {user['username']} connecté",
                )
                try:
                    from database import log_activity
                    log_activity(DEFAULT_DB_PATH, user["id"], *log_payload)
                except Exception:
                    pass
                st.rerun()
            else:
                st.error("Identifiants invalides ou compte désactivé.")
        st.caption("Démonstration: administrateur / Admin2026!")
    st.stop()


def dashboard_page() -> None:
    heading("Vue d’ensemble", "Les indicateurs se mettent à jour à partir des données enregistrées.")
    stats = dashboard_stats()
    columns = st.columns(5)
    cards = [
        ("Étudiants", str(stats["students"]), "Inscrits dans le répertoire"),
        ("Séances", str(stats["sessions"]), "Cours planifiés"),
        ("Présences", str(stats["attendance"]), "Validées manuellement"),
        ("Absences calculées", str(stats["absences"]), "Étudiant × séance"),
        ("Taux de présence", f"{stats['rate']:.1f} %", "Sur toutes les séances"),
    ]
    for column, values in zip(columns, cards):
        with column:
            metric_card(*values)

    warnings = attendance_warnings()
    active_warnings = warnings[
        warnings["type_avertissement"].isin(
            ["Vigilance", "Avertissement niveau 1", "Avertissement niveau 2"]
        )
    ]
    if not active_warnings.empty:
        st.warning(
            f"{len(active_warnings)} étudiant(s) ont atteint un seuil d’absence. "
            "Consultez la page « Avertissements »."
        )

    st.write("")
    left, right = st.columns([1.25, 1])
    with left:
        st.markdown('<div class="section-card">', unsafe_allow_html=True)
        st.subheader("Présences par séance")
        rows = attendance_by_session()
        if rows:
            frame = pd.DataFrame(rows)
            chart = px.bar(
                frame,
                x="code",
                y=["presents", "absents"],
                barmode="group",
                labels={"code": "Séance", "value": "Étudiants", "variable": "Statut"},
                color_discrete_sequence=["#2866d6", "#d8e2ef"],
            )
            chart.update_layout(
                margin=dict(l=0, r=0, t=8, b=0),
                legend_title_text="",
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font_color="#52657b",
            )
            st.plotly_chart(chart, width="stretch")
        else:
            st.info("Créez des étudiants et des séances pour afficher les statistiques.")
        st.markdown("</div>", unsafe_allow_html=True)
    with right:
        st.markdown('<div class="section-card">', unsafe_allow_html=True)
        st.subheader("Évolution des présences")
        trend = attendance_trend()
        if trend:
            chart = px.area(
                pd.DataFrame(trend),
                x="date",
                y="presences",
                markers=True,
                labels={"date": "Date", "presences": "Présences"},
                color_discrete_sequence=["#16b8a6"],
            )
            chart.update_layout(
                margin=dict(l=0, r=0, t=8, b=0),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font_color="#52657b",
            )
            st.plotly_chart(chart, width="stretch")
        else:
            st.info("Aucune séance à représenter pour le moment.")
        st.markdown("</div>", unsafe_allow_html=True)

    st.write("")
    st.markdown('<div class="section-card">', unsafe_allow_html=True)
    st.subheader("Dernières présences enregistrées")
    recent = recent_attendance()
    if recent:
        st.dataframe(
            pd.DataFrame(recent).rename(
                columns={
                    "identifiant": "Identifiant",
                    "nom": "Nom",
                    "prenom": "Prénom",
                    "code": "Code séance",
                    "cours": "Cours",
                    "heure": "Enregistrée le",
                }
            ),
            width="stretch",
            hide_index=True,
        )
    else:
        st.info("L’activité apparaîtra ici après le premier enregistrement.")
    st.markdown("</div>", unsafe_allow_html=True)


def students_page() -> None:
    heading("Gestion des étudiants", "Centralisez les profils et gardez un répertoire fiable.")
    with st.expander("＋ Ajouter un étudiant", expanded=False):
        with st.form("add_student_form", clear_on_submit=True):
            cols = st.columns(4)
            identifiant = cols[0].text_input("Identifiant *")
            nom = cols[1].text_input("Nom *")
            prenom = cols[2].text_input("Prénom *")
            classe = cols[3].text_input("Classe *")
            submitted = st.form_submit_button("Ajouter l’étudiant", type="primary")
        if submitted:
            try:
                add_student(identifiant, nom, prenom, classe)
                st.success("Étudiant ajouté.")
                st.rerun()
            except (ValueError, DuplicateRecordError, sqlite3.Error) as error:
                st.error(str(error))

    search = st.text_input("⌕  Rechercher par nom, identifiant ou classe", key="student_search")
    students = list_students(search)
    if students:
        visible = pd.DataFrame(students)[["identifiant", "nom", "prenom", "classe"]].rename(
            columns={
                "identifiant": "Identifiant",
                "nom": "Nom",
                "prenom": "Prénom",
                "classe": "Classe",
            }
        )
        st.dataframe(visible, width="stretch", hide_index=True)
        excel_buffer = __import__("io").BytesIO()
        visible.to_excel(excel_buffer, index=False, engine="openpyxl")
        st.download_button(
            "Exporter la liste vérifiée (Excel)",
            data=excel_buffer.getvalue(),
            file_name="smartattend_etudiants.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    else:
        st.info("Aucun étudiant ne correspond à la recherche.")

    all_students = list_students()
    if not all_students:
        return
    st.subheader("Modifier ou supprimer")
    selected = st.selectbox(
        "Étudiant",
        all_students,
        format_func=student_label,
        key="student_to_edit",
    )
    edit_col, delete_col = st.columns([1.4, 1])
    with edit_col:
        with st.form("edit_student_form"):
            fields = st.columns(4)
            new_identifiant = fields[0].text_input("Identifiant", value=selected["identifiant"])
            new_nom = fields[1].text_input("Nom", value=selected["nom"])
            new_prenom = fields[2].text_input("Prénom", value=selected["prenom"])
            new_classe = fields[3].text_input("Classe", value=selected["classe"])
            save = st.form_submit_button("Enregistrer les modifications")
        if save:
            try:
                update_student(
                    selected["id"], new_identifiant, new_nom, new_prenom, new_classe
                )
                st.success("Informations mises à jour.")
                st.rerun()
            except (ValueError, DuplicateRecordError, sqlite3.Error) as error:
                st.error(str(error))
    with delete_col:
        st.warning("La suppression est bloquée si un historique de présence existe.")
        confirmed = st.checkbox(
            f"Confirmer la suppression de {selected['identifiant']}",
            key=f"confirm_student_{selected['id']}",
        )
        if st.button("Supprimer l’étudiant", disabled=not confirmed):
            try:
                delete_student(selected["id"])
                st.success("Étudiant supprimé.")
                st.rerun()
            except (ValueError, sqlite3.Error) as error:
                st.error(str(error))


def sessions_page() -> None:
    heading("Gestion des séances", "Organisez les cours et leurs dates de manière centralisée.")
    with st.expander("＋ Créer une séance", expanded=False):
        with st.form("add_session_form", clear_on_submit=True):
            columns = st.columns(3)
            code = columns[0].text_input("Code unique *", placeholder="EX: MATH-2026-01")
            cours = columns[1].text_input("Nom du cours *")
            session_date = columns[2].date_input("Date", value=date.today())
            submitted = st.form_submit_button("Créer la séance", type="primary")
        if submitted:
            try:
                add_session(code, cours, session_date)
                st.success("Séance créée.")
                st.rerun()
            except (ValueError, DuplicateRecordError, sqlite3.Error) as error:
                st.error(str(error))

    search = st.text_input("⌕  Rechercher par cours, code ou date", key="session_search")
    sessions = list_sessions(search)
    if sessions:
        st.dataframe(
            pd.DataFrame(sessions)[["code", "cours", "date_seance"]].rename(
                columns={"code": "Code", "cours": "Cours", "date_seance": "Date"}
            ),
            width="stretch",
            hide_index=True,
        )
    else:
        st.info("Aucune séance ne correspond à la recherche.")

    all_sessions = list_sessions()
    if not all_sessions:
        return
    st.subheader("Modifier ou supprimer")
    selected = st.selectbox(
        "Séance",
        all_sessions,
        format_func=session_label,
        key="session_to_edit",
    )
    edit_col, delete_col = st.columns([1.4, 1])
    with edit_col:
        with st.form("edit_session_form"):
            fields = st.columns(3)
            new_code = fields[0].text_input("Code", value=selected["code"])
            new_course = fields[1].text_input("Cours", value=selected["cours"])
            new_date = fields[2].date_input(
                "Date de séance",
                value=date.fromisoformat(selected["date_seance"]),
                key=f"edit_date_{selected['id']}",
            )
            save = st.form_submit_button("Enregistrer les modifications")
        if save:
            try:
                update_session(selected["id"], new_code, new_course, new_date)
                st.success("Séance mise à jour.")
                st.rerun()
            except (ValueError, DuplicateRecordError, sqlite3.Error) as error:
                st.error(str(error))
    with delete_col:
        st.warning("La suppression est bloquée si des présences sont associées.")
        confirmed = st.checkbox(
            f"Confirmer la suppression de {selected['code']}",
            key=f"confirm_session_{selected['id']}",
        )
        if st.button("Supprimer la séance", disabled=not confirmed):
            try:
                delete_session(selected["id"])
                st.success("Séance supprimée.")
                st.rerun()
            except (ValueError, sqlite3.Error) as error:
                st.error(str(error))


def manual_attendance_page() -> None:
    heading("Saisie des présences", "La validation est faite par un opérateur, puis horodatée automatiquement.")
    students, sessions = list_students(), list_sessions()
    if not students or not sessions:
        st.info("Ajoutez au moins un étudiant et une séance avant de saisir une présence.")
        return
    with st.form("manual_attendance_form"):
        selected_student = st.selectbox("Étudiant", students, format_func=student_label)
        selected_session = st.selectbox("Séance", sessions, format_func=session_label)
        status = st.selectbox("Statut", ["present", "absent", "late", "excused"], format_func=lambda s: {
            "present": "Présent", "absent": "Absent", "late": "Retard", "excused": "Excusé"
        }[s])
        commentaire = st.text_input("Commentaire facultatif")
        verified = st.checkbox("Je confirme avoir vérifié la présence de cet étudiant.")
        submitted = st.form_submit_button("Valider la présence", type="primary")
    if submitted:
        if not verified:
            st.error("La confirmation humaine est obligatoire.")
        else:
            try:
                timestamp = record_attendance_status(
                    selected_student["id"], selected_session["id"], status, commentaire
                )
                st.success(f"Présence enregistrée à {timestamp}.")
                st.rerun()
            except (ValueError, DuplicateRecordError, sqlite3.Error) as error:
                st.error(str(error))


def face_detection_page() -> None:
    heading(
        "Caméra & détection",
        "OpenCV détecte des visages, mais ne reconnaît jamais l’identité des personnes.",
        "SMARTATTEND / VALIDATION HUMAINE",
    )
    st.info(
        "Utilisez uniquement des images de personnes consentantes. La photo reste en mémoire "
        "pendant la session et n’est pas enregistrée. Le comptage des visages ne détermine "
        "ni les identités ni les absences."
    )
    sessions, students = list_sessions(), list_students()
    if not students:
        st.warning("Aucun étudiant n’est chargé. Importez d’abord le fichier de noms.")
        return
    if not sessions:
        connection = sqlite3.connect(DEFAULT_DB_PATH)
        connection.row_factory = sqlite3.Row
        try:
            lessons = [
                dict(row)
                for row in connection.execute(
                    "SELECT DISTINCT m.id,m.nom FROM emploi_du_temps e "
                    "JOIN modules m ON m.id=e.module_id WHERE e.actif=1 ORDER BY m.nom"
                ).fetchall()
            ]
        finally:
            connection.close()
        if not lessons:
            st.warning("Aucune séance n’existe. Ajoutez un cours dans l’emploi du temps ou la page Séances.")
            return
        st.info("Créez une séance à partir du planning pour activer la validation de présence.")
        lesson = st.selectbox("Cours du planning", lessons, format_func=lambda item: item["nom"])
        session_date = st.date_input("Date de la séance", value=date.today(), key="face_session_date")
        if st.button("Créer la séance et continuer", type="primary"):
            code = f"CAM-{session_date:%Y%m%d}-M{lesson['id']:02d}"
            try:
                add_session(code, lesson["nom"], session_date)
                st.rerun()
            except (ValueError, DuplicateRecordError, sqlite3.Error) as error:
                st.error(f"Impossible de créer la séance : {error}")
        return

    selected_session = st.selectbox(
        "Séance concernée", sessions, format_func=session_label, key="face_session"
    )
    st.caption("La caméra nécessite l’autorisation du navigateur. Vous pouvez aussi importer une photo.")
    camera_photo = st.camera_input(
        "Prendre une photo",
        help="Autorisez l’accès à la caméra. La capture fonctionne sur cette adresse HTTPS.",
        key="attendance_camera",
    )
    uploaded_photo = st.file_uploader(
        "Ou importer une photo",
        type=["jpg", "jpeg", "png"],
        key="attendance_photo_fallback",
    )
    photo = camera_photo if camera_photo is not None else uploaded_photo
    if photo is None:
        st.info("Prenez une photo avec la caméra ou importez-en une pour lancer la détection.")
        return
    try:
        image, count, _boxes = detect_faces(photo.getvalue())
    except FaceDetectionError as error:
        st.error(f"Analyse impossible : {error}")
        return

    image_col, result_col = st.columns([1.4, 1])
    with image_col:
        st.image(image, caption="Image analysée — aucune photo n’est conservée", width="stretch")
    with result_col:
        st.metric("Visages détectés", count)
        if count == 0:
            st.warning("Aucun visage détecté. La détection peut échouer selon l’angle ou l’éclairage.")
        elif count > 1:
            st.info("Plusieurs visages détectés : le comptage ne permet pas d’identifier les étudiants.")
        st.caption("Choisissez manuellement la personne dont la présence a été vérifiée.")
        chosen_student = st.selectbox(
            "Étudiant vérifié",
            students,
            format_func=student_label,
            key="face_student",
        )
        with st.form("face_attendance_form"):
            verified = st.checkbox(
                "J’ai vérifié l’identité et la présence de cette personne."
            )
            submitted = st.form_submit_button(
                "Confirmer et enregistrer", type="primary"
            )
        if submitted:
            if not verified:
                st.error("La confirmation humaine est obligatoire.")
            else:
                try:
                    timestamp = record_attendance(chosen_student["id"], selected_session["id"])
                    st.success(f"Présence validée manuellement à {timestamp}.")
                    st.rerun()
                except (ValueError, DuplicateRecordError, sqlite3.Error) as error:
                    st.error(str(error))


def reports_page() -> None:
    heading("Rapports & statistiques", "Les absences sont calculées à la lecture, sans créer de fausses présences.")
    students, sessions = list_students(), list_sessions()
    filter_cols = st.columns([1.2, 1.2, 1, 1])
    student_options = [{"id": None, "identifiant": "Tous", "nom": "", "prenom": "", "classe": ""}] + students
    selected_student = filter_cols[0].selectbox(
        "Étudiant", student_options, format_func=student_label
    )
    courses = sorted({session["cours"] for session in sessions})
    selected_course = filter_cols[1].selectbox("Cours", ["Tous les cours"] + courses)
    start = filter_cols[2].date_input("Du", value=None)
    end = filter_cols[3].date_input("Au", value=None)
    if start and end and start > end:
        st.error("La date de début doit précéder la date de fin.")
        return
    frame = attendance_report(
        student_id=selected_student["id"],
        course=None if selected_course == "Tous les cours" else selected_course,
        start_date=start.isoformat() if start else None,
        end_date=end.isoformat() if end else None,
    )
    report_columns = [
        "identifiant", "nom", "prenom", "classe", "code_seance",
        "cours", "date_seance", "statut", "heure_presence",
    ]
    display = frame[report_columns].rename(
        columns={
            "identifiant": "Identifiant",
            "nom": "Nom",
            "prenom": "Prénom",
            "classe": "Classe",
            "code_seance": "Code séance",
            "cours": "Cours",
            "date_seance": "Date",
            "statut": "Statut",
            "heure_presence": "Heure de présence",
        }
    )
    if frame.empty:
        st.info("Aucune donnée ne correspond aux filtres sélectionnés.")
    else:
        present_count = int((frame["statut"] == "Présent").sum())
        absence_count = int((frame["statut"] == "Absent").sum())
        rate = present_count / len(frame) * 100 if len(frame) else 0
        kpis = st.columns(3)
        with kpis[0]:
            metric_card("Présences", str(present_count), "Sur la sélection courante")
        with kpis[1]:
            metric_card("Absences", str(absence_count), "Calculées, non enregistrées")
        with kpis[2]:
            metric_card("Taux de présence", f"{rate:.1f} %", "Sur la sélection courante")
        st.write("")
        st.dataframe(
            display,
            width="stretch",
            hide_index=True,
        )
    rates = student_rates()
    if not rates.empty:
        st.subheader("Taux individuels")
        rate_display = rates[
            ["identifiant", "nom", "prenom", "classe", "presences", "absences",
             "taux_presence", "taux_absence"]
        ].rename(
            columns={
                "identifiant": "Identifiant",
                "nom": "Nom",
                "prenom": "Prénom",
                "classe": "Classe",
                "presences": "Présences",
                "absences": "Absences",
                "taux_presence": "Taux présence (%)",
                "taux_absence": "Taux absence (%)",
            }
        )
        st.dataframe(rate_display, width="stretch", hide_index=True)
    st.download_button(
        "⬇ Exporter le rapport CSV",
        data=csv_export(display),
        file_name="smartattend_rapport.csv",
        mime="text/csv",
        disabled=frame.empty,
    )
    if not frame.empty:
        st.download_button(
            "⬇ Exporter le rapport PDF",
            data=pdf_export(display, "Rapport SmartAttend"),
            file_name="smartattend_rapport.pdf",
            mime="application/pdf",
        )


def warnings_page() -> None:
    heading(
        "Avertissements d’absence",
        "Suivi calculé automatiquement à partir des séances échues et des présences enregistrées.",
        "SMARTATTEND / SUIVI PÉDAGOGIQUE",
    )
    st.info(
        "Seuils d’exemple (à adapter au règlement de l’établissement) : vigilance dès 10 %, "
        "avertissement niveau 1 dès 20 %, niveau 2 dès 30 %. Un avertissement est affiché "
        "après au moins 3 séances échues. Exemple : 3 absences sur 10 séances = 30 % "
        "→ avertissement niveau 2."
    )
    warnings = attendance_warnings()
    if warnings.empty:
        st.info("Aucune séance échue n’est disponible pour calculer un taux d’absence.")
        return

    insufficient = warnings[warnings["type_avertissement"] == "Données insuffisantes"]
    eligible = warnings[warnings["seances_analysees"] >= 3]
    active = eligible[eligible["type_avertissement"] != "Aucun"]
    metric_columns = st.columns(4)
    metric_columns[0].metric("Étudiants analysés", len(eligible))
    metric_columns[1].metric(
        "Vigilance",
        int((eligible["type_avertissement"] == "Vigilance").sum()),
    )
    metric_columns[2].metric(
        "Avertissement niveau 1",
        int((eligible["type_avertissement"] == "Avertissement niveau 1").sum()),
    )
    metric_columns[3].metric(
        "Avertissement niveau 2",
        int((eligible["type_avertissement"] == "Avertissement niveau 2").sum()),
    )
    if len(insufficient):
        st.caption(
            f"{len(insufficient)} étudiant(s) ont moins de 3 séances échues; "
            "les données sont insuffisantes pour déclencher un avertissement."
        )
    if active.empty:
        st.success("Aucun étudiant n’a atteint les seuils d’avertissement.")
        return

    st.subheader("Étudiants à suivre")
    display = active[
        [
            "identifiant",
            "nom",
            "prenom",
            "classe",
            "seances_analysees",
            "absences",
            "taux_absence",
            "type_avertissement",
        ]
    ].rename(
        columns={
            "identifiant": "Identifiant",
            "nom": "Nom",
            "prenom": "Prénom",
            "classe": "Classe",
            "seances_analysees": "Séances échues",
            "absences": "Absences",
            "taux_absence": "Taux d’absence (%)",
            "type_avertissement": "Type d’avertissement",
        }
    )
    st.dataframe(display, width="stretch", hide_index=True)


def timetable_page() -> None:
    heading("Emploi du temps", "Planning hebdomadaire issu du document officiel fourni.")
    connection = sqlite3.connect(DEFAULT_DB_PATH)
    connection.row_factory = sqlite3.Row
    try:
        rows = connection.execute(
            """
            SELECT e.id, e.jour, e.heure_debut, e.heure_fin, e.semaines,
                   m.nom AS module, ens.nom AS enseignant,
                   g.nom AS groupe,
                   e.salle, e.type_cours
            FROM emploi_du_temps e
            JOIN modules m ON m.id=e.module_id
            JOIN enseignants ens ON ens.id=e.enseignant_id
            JOIN groupes g ON g.id=e.groupe_id
            WHERE e.actif=1
            ORDER BY CASE e.jour
              WHEN 'Lundi' THEN 1 WHEN 'Mardi' THEN 2 WHEN 'Mercredi' THEN 3
              WHEN 'Jeudi' THEN 4 WHEN 'Vendredi' THEN 5 ELSE 6 END,
              e.heure_debut
            """
        ).fetchall()
    finally:
        connection.close()
    frame = pd.DataFrame([dict(row) for row in rows])
    if frame.empty:
        st.info("Aucune entrée d'emploi du temps.")
        return
    jour_filter = st.selectbox("Jour", ["Tous"] + sorted(frame["jour"].unique()))
    module_filter = st.selectbox("Module", ["Tous"] + sorted(frame["module"].unique()))
    visible = frame.copy()
    if jour_filter != "Tous":
        visible = visible[visible["jour"] == jour_filter]
    if module_filter != "Tous":
        visible = visible[visible["module"] == module_filter]
    st.dataframe(
        visible.rename(columns={
            "jour": "Jour", "heure_debut": "Début", "heure_fin": "Fin",
            "module": "Module", "enseignant": "Professeur", "groupe": "Groupe",
            "semaines": "Semaines", "salle": "Salle", "type_cours": "Type",
        }),
        width="stretch",
        hide_index=True,
    )
    st.caption("Le vendredi après-midi commence à 14:30 selon la note du document.")


def justifications_page() -> None:
    heading("Justifications d’absence", "Soumission, validation et historique.")
    connection = sqlite3.connect(DEFAULT_DB_PATH)
    connection.row_factory = sqlite3.Row
    try:
        students = [dict(row) for row in connection.execute(
            "SELECT id,identifiant,nom,prenom FROM etudiants WHERE actif=1 ORDER BY nom,prenom"
        ).fetchall()]
        modules = [dict(row) for row in connection.execute(
            "SELECT id,nom FROM modules WHERE actif=1 ORDER BY nom"
        ).fetchall()]
        pending = [dict(row) for row in connection.execute(
            """
            SELECT j.*, e.nom,e.prenom,m.nom AS module_nom
            FROM justifications j JOIN etudiants e ON e.id=j.etudiant_id
            LEFT JOIN modules m ON m.id=j.module_id
            ORDER BY j.submitted_at DESC
            """
        ).fetchall()]
    finally:
        connection.close()
    if require_role(st.session_state.user, ("administrateur", "gestionnaire", "etudiant")):
        with st.expander("＋ Soumettre une justification", expanded=False):
            if not students:
                st.info("Aucun étudiant actif.")
            else:
                student = st.selectbox("Étudiant", students, format_func=lambda s: f"{s['identifiant']} · {s['nom']} {s['prenom']}")
                module = st.selectbox("Module", [{"id": None, "nom": "Non précisé"}] + modules, format_func=lambda m: m["nom"])
                absence_date = st.date_input("Date d’absence")
                motif = st.text_area("Motif")
                document = st.file_uploader("Document justificatif", type=["pdf", "jpg", "jpeg", "png"])
                if st.button("Enregistrer la justification", type="primary"):
                    if not motif.strip():
                        st.error("Le motif est obligatoire.")
                    elif document and document.size > 5 * 1024 * 1024:
                        st.error("Le document dépasse 5 Mo.")
                    else:
                        document_path = None
                        if document:
                            upload_dir = Path("data/uploads")
                            upload_dir.mkdir(parents=True, exist_ok=True)
                            safe_name = f"{student['id']}_{absence_date}_{document.name}".replace("/", "_")
                            document_path = str(upload_dir / safe_name)
                            Path(document_path).write_bytes(document.getvalue())
                        connection = sqlite3.connect(DEFAULT_DB_PATH)
                        try:
                            connection.execute(
                                "INSERT INTO justifications "
                                "(etudiant_id,module_id,date_absence,motif,document_path) "
                                "VALUES (?,?,?,?,?)",
                                (student["id"], module["id"], absence_date.isoformat(), motif.strip(), document_path),
                            )
                            connection.commit()
                        finally:
                            connection.close()
                        st.success("Justification enregistrée en attente.")
                        st.rerun()
    if pending:
        st.dataframe(pd.DataFrame(pending)[[
            "nom", "prenom", "module_nom", "date_absence", "motif", "statut", "decision_commentaire"
        ]].rename(columns={
            "nom": "Nom", "prenom": "Prénom", "module_nom": "Module",
            "date_absence": "Date", "motif": "Motif", "statut": "Statut",
            "decision_commentaire": "Décision",
        }), width="stretch", hide_index=True)
    else:
        st.info("Aucune justification enregistrée.")
    if require_role(st.session_state.user, ("administrateur", "gestionnaire")) and pending:
        selectable = [row for row in pending if row["statut"] == "pending"]
        if selectable:
            choice = st.selectbox("Justification à examiner", selectable, format_func=lambda j: f"{j['nom']} {j['prenom']} — {j['date_absence']}")
            decision = st.radio("Décision", ["Approuver", "Rejeter"], horizontal=True)
            comment = st.text_input("Commentaire de décision")
            if st.button("Confirmer la décision"):
                connection = sqlite3.connect(DEFAULT_DB_PATH)
                try:
                    connection.execute(
                        "UPDATE justifications SET statut=?,decision_commentaire=?,decideur_id=?,decided_at=CURRENT_TIMESTAMP "
                        "WHERE id=?",
                        ("approved" if decision == "Approuver" else "rejected", comment.strip(),
                         st.session_state.user["id"], choice["id"]),
                    )
                    connection.commit()
                finally:
                    connection.close()
                st.success("Décision enregistrée.")
                st.rerun()


def ai_page() -> None:
    heading("SmartAttend AI Assistant", "Analyse réelle des données, sans SQL arbitraire.")
    summary, mode = external_summary(DEFAULT_DB_PATH)
    st.markdown("**Mode actif :** " + mode)
    st.write(summary)
    question = st.text_area("Posez une question sur les présences")
    if st.button("Analyser", type="primary") and question.strip():
        answer, source = answer_question(question, DEFAULT_DB_PATH)
        st.info(answer)
        st.caption("Source: " + source)
    st.subheader("Alertes pédagogiques")
    connection = sqlite3.connect(DEFAULT_DB_PATH)
    connection.row_factory = sqlite3.Row
    try:
        alerts = connection.execute(
            """
            SELECT e.nom,e.prenom,COUNT(*) AS total
            FROM presences p JOIN etudiants e ON e.id=p.etudiant_id
            WHERE p.statut IN ('absent','late') GROUP BY e.id
            HAVING total>=2 ORDER BY total DESC
            """
        ).fetchall()
    finally:
        connection.close()
    if alerts:
        for alert in alerts:
            st.warning(f"Suivi suggéré: {alert['nom']} {alert['prenom']} ({alert['total']} absences/retards enregistrés).")
    else:
        st.success("Aucune alerte répétée avec le seuil actuel de 2.")


def import_page() -> None:
    heading(
        "Import Excel des étudiants",
        "Seuls les noms et prénoms sont importés; les notes et autres colonnes sont ignorées.",
    )
    uploaded = st.file_uploader("Fichier Excel ou CSV", type=["xlsx", "xls", "csv"])
    if not uploaded:
        st.info(
            "Les 23 noms du fichier fourni sont déjà chargés. Téléversez un autre fichier "
            "pour ajouter des étudiants; seules les colonnes Nom et Prénom seront lues."
        )
        return
    content = uploaded.getvalue()
    worksheets = list_excel_sheets(uploaded.name, content)
    worksheet = st.selectbox("Feuille", worksheets) if worksheets else None
    try:
        preview, missing, duplicates, warnings = read_preview(uploaded.name, content, worksheet)
    except ValueError as error:
        st.error(str(error))
        return
    st.metric("Étudiants détectés", len(preview))
    if missing:
        st.error("Erreurs détectées:\n- " + "\n- ".join(missing))
    if duplicates:
        st.warning("Matricules dupliqués: " + ", ".join(duplicates))
    for warning in warnings:
        st.info(warning)
    st.dataframe(preview.head(100), width="stretch", hide_index=True)
    if st.checkbox("Je confirme que la feuille correspond au groupe académique ciblé"):
        if st.button("Importer après vérification", type="primary"):
            if missing:
                st.error("Import refusé: corrigez les champs obligatoires.")
            else:
                result = confirm_import(
                    str(DEFAULT_DB_PATH), uploaded.name,
                    worksheet or "CSV", preview,
                )
                st.success(f"{result['imported']} étudiant(s) importé(s); {result['rejected']} rejeté(s).")


def users_page() -> None:
    heading("Utilisateurs & rôles", "Administration des accès.")
    if not require_role(st.session_state.user, ("administrateur",)):
        st.error("Accès réservé à l’administrateur.")
        return
    with st.form("create_user_form"):
        username = st.text_input("Nom d’utilisateur")
        full_name = st.text_input("Nom complet")
        password = st.text_input("Mot de passe", type="password")
        role = st.selectbox("Rôle", ["administrateur", "enseignant", "gestionnaire", "etudiant"])
        submitted = st.form_submit_button("Créer l’utilisateur", type="primary")
    if submitted:
        try:
            create_user(username, password, full_name, role, DEFAULT_DB_PATH)
            st.success("Utilisateur créé.")
        except ValueError as error:
            st.error(str(error))


def entities_page() -> None:
    heading("Annuaire académique", "Gestion des enseignants, groupes et modules.")
    tab1, tab2, tab3 = st.tabs(["Enseignants", "Groupes", "Modules"])
    connection = sqlite3.connect(DEFAULT_DB_PATH)
    connection.row_factory = sqlite3.Row
    with tab1:
        nom = st.text_input("Nom de l’enseignant")
        prenom = st.text_input("Prénom")
        email = st.text_input("Email")
        if st.button("Ajouter l’enseignant"):
            if not nom.strip():
                st.error("Le nom est obligatoire.")
            else:
                connection.execute(
                    "INSERT INTO enseignants (nom,prenom,email) VALUES (?,?,?)",
                    (nom.strip(), prenom.strip(), email.strip()),
                )
                connection.commit()
                st.success("Enseignant ajouté.")
        rows = connection.execute("SELECT id,nom,prenom,email,actif FROM enseignants ORDER BY nom").fetchall()
        st.dataframe(pd.DataFrame([dict(row) for row in rows]), width="stretch", hide_index=True)
    with tab2:
        code = st.text_input("Code du groupe")
        nom_group = st.text_input("Nom du groupe")
        programme = st.text_input("Programme")
        if st.button("Ajouter le groupe"):
            if not code.strip() or not nom_group.strip():
                st.error("Code et nom sont obligatoires.")
            else:
                try:
                    connection.execute(
                        "INSERT INTO groupes (code,nom,programme) VALUES (?,?,?)",
                        (code.strip(), nom_group.strip(), programme.strip()),
                    )
                    connection.commit()
                    st.success("Groupe ajouté.")
                except sqlite3.IntegrityError:
                    st.error("Ce code de groupe existe déjà.")
        rows = connection.execute("SELECT id,code,nom,programme,actif FROM groupes ORDER BY code").fetchall()
        st.dataframe(pd.DataFrame([dict(row) for row in rows]), width="stretch", hide_index=True)
    with tab3:
        code_module = st.text_input("Code du module")
        nom_module = st.text_input("Nom du module")
        semestre = st.text_input("Semestre")
        teachers = connection.execute("SELECT id,nom,prenom FROM enseignants").fetchall()
        teacher = st.selectbox("Enseignant", [dict(row) for row in teachers], format_func=lambda t: f"{t['nom']} {t['prenom']}") if teachers else None
        if st.button("Ajouter le module"):
            if not code_module.strip() or not nom_module.strip():
                st.error("Code et nom sont obligatoires.")
            else:
                try:
                    connection.execute(
                        "INSERT INTO modules (code,nom,semestre,enseignant_id) VALUES (?,?,?,?)",
                        (code_module.strip(), nom_module.strip(), semestre.strip(),
                         teacher["id"] if teacher else None),
                    )
                    connection.commit()
                    st.success("Module ajouté.")
                except sqlite3.IntegrityError:
                    st.error("Ce code de module existe déjà.")
        rows = connection.execute(
            "SELECT m.id,m.code,m.nom,m.semestre,COALESCE(e.nom,'') AS enseignant "
            "FROM modules m LEFT JOIN enseignants e ON e.id=m.enseignant_id ORDER BY m.nom"
        ).fetchall()
        st.dataframe(pd.DataFrame([dict(row) for row in rows]), width="stretch", hide_index=True)
    connection.close()


role = st.session_state.user["role"]
PAGES = {
    "⌂  Tableau de bord": dashboard_page,
}
if require_role(st.session_state.user, ("administrateur", "enseignant", "gestionnaire")):
    PAGES["♙  Étudiants"] = students_page
    PAGES["▣  Séances"] = sessions_page
    PAGES["▦  Emploi du temps"] = timetable_page
    PAGES["◆  Annuaire académique"] = entities_page
    PAGES["⚠  Avertissements"] = warnings_page
if require_role(st.session_state.user, ("administrateur", "enseignant", "gestionnaire")):
    PAGES["✓  Saisie des présences"] = manual_attendance_page
    PAGES["◉  Caméra & détection"] = face_detection_page
PAGES["▤  Rapports"] = reports_page
PAGES["◇  Justifications"] = justifications_page
PAGES["✦  SmartAttend AI"] = ai_page
if require_role(st.session_state.user, ("administrateur",)):
    PAGES["⬆  Import Excel"] = import_page
    PAGES["⚙  Utilisateurs"] = users_page

with st.sidebar:
    st.markdown("## 🎓 SmartAttend")
    st.markdown("**GESTION UNIVERSITAIRE**")
    st.divider()
    st.caption(f"{st.session_state.user['full_name']} · {role}")
    selected_page = st.radio("Navigation", list(PAGES), label_visibility="collapsed")
    st.divider()
    if st.button("Se déconnecter"):
        st.session_state.user = None
        st.rerun()
    st.caption("Détection visuelle uniquement · validation humaine obligatoire")

PAGES[selected_page]()
