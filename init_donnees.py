from database import SessionLocal
import models
from categorisation import NOMS

db = SessionLocal()
for nom in NOMS.values():
    existe = db.query(models.Categorie).filter(models.Categorie.nom_categorie == nom).first()
    if not existe:
        db.add(models.Categorie(nom_categorie=nom))
db.commit()
db.close()
print("Catégories prêtes")