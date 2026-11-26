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
l'import avant de démarrer l'API. L'importeur applique la migration additive
des catégories IA ; si la base PostgreSQL existait déjà et que vous n'importez
pas SQLite, exécutez cette migration directement :

```powershell
.\venv\Scripts\python migrer_categories_ia.py
.\venv\Scripts\python -m uvicorn main:app --reload
```

La migration des catégories ajoute, sans supprimer ni remplacer de données,
une correspondance stable entre les classes de l'IA et les catégories. Elle est
à exécuter une fois sur la base indiquée par `DATABASE_URL` avant de démarrer
la nouvelle version de l'API. Elle peut être relancée sans dupliquer les
catégories. `create_tables.py` l'exécute également après la création des
tables.

## Espace d'administration

Les agents conservent le tableau de bord et le suivi des signalements. Le rôle
`administrateur` dispose en plus d'une section d'administration pour créer et
modifier les comptes de l'équipe et gérer les catégories. Les routes
`/admin/*` vérifient le rôle côté API ; masquer la section dans l'interface ne
constitue pas le contrôle d'accès. Les comptes ne sont pas supprimés, et les
catégories IA ou déjà référencées par un signalement ne peuvent pas l'être.
