# SmartAttend

Application de gestion des présences, basée sur Streamlit et SQLite.

## Lancement

```bash
python -m venv .venv
source .venv/bin/activate  # Windows : .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

## Version HTML autonome

Ouvrez `SmartAttend.html` dans un navigateur moderne. Cette version enregistre les séances
et les présences dans le stockage local du navigateur (`localStorage`), sans compte ni base
de données serveur. Les données ne sont donc pas partagées entre appareils ou navigateurs;
exportez les présences en CSV pour en conserver une copie. Les avertissements sont des
seuils d'exemple, non une décision administrative.

La première ouverture initialise `data/smartattend.db`, charge les noms/prénoms fournis et
le planning hebdomadaire du document. Les notes du classeur ne sont pas importées. Le compte de démonstration est
`administrateur` / `Admin2026!`. Changez le mot de passe après la première connexion.
Vous pouvez aussi définir `SMARTATTEND_ADMIN_USERNAME` et `SMARTATTEND_ADMIN_PASSWORD`
avant le premier lancement.

La page Caméra permet de créer une séance à partir du planning si nécessaire, puis de prendre
une photo ou d'en importer une si le navigateur ne donne pas accès à sa caméra. La capture
nécessite l'autorisation de la caméra dans le navigateur.
Les analyses restent locales; aucune donnée n'est transmise à un service d'IA externe.

La page « Avertissements » propose des seuils d'exemple : vigilance à 10 %, avertissement
niveau 1 à 20 % et niveau 2 à 30 %, après au moins trois séances échues. Ces seuils sont
indicatifs et doivent être adaptés au règlement de l'établissement.

## Base fournie

`data/smartattend.db` est initialisée avec le compte administrateur, les noms fournis et le
planning du semestre 3. Le fichier `data/students_biotech.csv` ne contient que les noms et
prénoms, sans résultats académiques.
