import glob
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import make_url

os.chdir(Path(__file__).parent)
load_dotenv()

DOSSIER_SAUVEGARDES = Path(os.environ.get("BACKUP_DIR", "sauvegardes"))
GARDER = 14


def trouver_pg_dump():
    chemin = shutil.which("pg_dump")
    if chemin:
        return chemin
    candidats = glob.glob(r"C:\Program Files\PostgreSQL\*\bin\pg_dump.exe")
    if candidats:
        return max(candidats, key=lambda c: int(Path(c).parents[1].name.split(".")[0]))
    sys.exit("pg_dump est introuvable. Ajoute le dossier bin de PostgreSQL au PATH.")


url = make_url(os.environ["DATABASE_URL"])
horodatage = datetime.now().strftime("%Y-%m-%d_%H-%M")
dossier = DOSSIER_SAUVEGARDES / horodatage
dossier.mkdir(parents=True)

environnement = os.environ.copy()
environnement["PGPASSWORD"] = url.password or ""
commande = [
    trouver_pg_dump(),
    "-h", url.host or "localhost",
    "-p", str(url.port or 5432),
    "-U", url.username,
    "-F", "c",
    "-f", str(dossier / "signalement.backup"),
    url.database,
]
resultat = subprocess.run(commande, env=environnement, capture_output=True, text=True)
if resultat.returncode != 0:
    print("Échec de la sauvegarde de la base :")
    print(resultat.stderr)
    shutil.rmtree(dossier)
    sys.exit(1)

if Path("uploads").exists():
    shutil.make_archive(str(dossier / "photos"), "zip", "uploads")

anciennes = sorted(p for p in DOSSIER_SAUVEGARDES.iterdir() if p.is_dir())
for ancienne in anciennes[:-GARDER]:
    shutil.rmtree(ancienne)

print("Sauvegarde terminée :", dossier)