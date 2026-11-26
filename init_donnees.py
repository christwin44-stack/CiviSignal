from database import SessionLocal
import models
from categorisation import NOMS

db = SessionLocal()
for code, nom in NOMS.items():
    existe = db.query(models.Categorie).filter(models.Categorie.code_ia == code).first()
    if existe:
        continue
    existe = db.query(models.Categorie).filter(models.Categorie.nom_categorie == nom).first()
    if existe:
        existe.code_ia = code
    else:
        db.add(models.Categorie(nom_categorie=nom, code_ia=code))
db.commit()
db.close()
print("Catégories prêtes")