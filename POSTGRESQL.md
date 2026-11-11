# Utiliser PostgreSQL

L'API n'utilise plus SQLite implicitement : elle exige une URL PostgreSQL dans
`DATABASE_URL`. Définissez-la dans l'environnement ou copiez `.env.example` vers
`.env` puis remplacez les valeurs par celles de votre instance. Le fichier `.env`
est ignoré par Git ; ne partagez pas et ne committez pas les identifiants.

Pour importer les données de `signalement.db` :

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# Renseigner DATABASE_URL dans .env avant de continuer
.\venv\Scripts\python migrate_sqlite_to_postgres.py
```

Le script ouvre SQLite en lecture seule. Il crée uniquement les tables
PostgreSQL manquantes, ajoute les lignes absentes et ignore celles qui sont déjà
identiques. Si un identifiant primaire est déjà utilisé par une autre ligne,
un nouvel identifiant est attribué à la ligne importée et ses clés étrangères
sont adaptées. Les identifiants source restent inchangés dans SQLite. Une table
de correspondance dans PostgreSQL rend une nouvelle exécution idempotente pour
la même copie source. En cas de conflit de données ou de contrainte unique,
l'import s'arrête et la transaction de données est annulée : aucune ligne
existante n'est remplacée ou supprimée. Les séquences PostgreSQL sont ajustées
sans les faire reculer.

La base SQLite reste à son emplacement d'origine. Vérifiez le résultat de
l'import avant de démarrer l'API :

```powershell
.\venv\Scripts\python -m uvicorn main:app --reload
```
