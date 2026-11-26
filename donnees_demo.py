import csv
import random
from datetime import datetime, timedelta

import categorisation
import models
from database import SessionLocal

random.seed(1)
db = SessionLocal()

auteur = db.query(models.Utilisateur).filter(models.Utilisateur.role == "citoyen").first()
agent = db.query(models.Utilisateur).filter(
    models.Utilisateur.role.in_(["agent", "administrateur"])
).first()
if not auteur or not agent:
    print("Il faut au moins un citoyen et un agent dans la base.")
    raise SystemExit

with open("ia/donnees_signalements.csv", encoding="utf-8") as fichier:
    descriptions = [ligne["description"] for ligne in csv.DictReader(fichier)]
random.shuffle(descriptions)

for texte in descriptions[:40]:
    creation = datetime.now() - timedelta(days=random.randint(0, 25), hours=random.randint(0, 23))
    code, _ = categorisation.predire(texte)
    nom = categorisation.NOMS.get(code) if code else None
    categorie = None
    if code:
        categorie = db.query(models.Categorie).filter(
            models.Categorie.code_ia == code
        ).first()
    if categorie:
        nom = categorie.nom_categorie
    statut = random.choices(
        ["recu", "pris_en_charge", "resolu", "rejete"], weights=[30, 25, 35, 10]
    )[0]

    signalement = models.Signalement(
        description="[DEMO] " + texte,
        latitude=6.8276 + random.uniform(-0.02, 0.02),
        longitude=-5.2893 + random.uniform(-0.02, 0.02),
        date_creation=creation,
        statut=statut,
        categorie_ia=nom,
        id_categorie=categorie.id_categorie if categorie else None,
        id_utilisateur=auteur.id_utilisateur,
    )
    db.add(signalement)
    db.flush()

    if statut != "recu":
        db.add(models.HistoriqueStatut(
            ancien_statut="recu",
            nouveau_statut=statut,
            date_changement=creation + timedelta(hours=random.randint(2, 96)),
            id_signalement=signalement.id_signalement,
            id_utilisateur=agent.id_utilisateur,
        ))

db.commit()
db.close()
print("40 signalements de démonstration ajoutés")