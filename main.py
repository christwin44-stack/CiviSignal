from fastapi import FastAPI, Depends, HTTPException
from sqlalchemy.orm import Session
import bcrypt

from database import get_db
from securite import creer_token, utilisateur_connecte, agent_ou_admin
import models
import schemas

app = FastAPI(title="API Signalement citoyen")
STATUTS_VALIDES = ["recu", "pris_en_charge", "resolu", "rejete"]



@app.get("/")
def accueil():
    return {"message": "L'API fonctionne"}


@app.post("/utilisateurs", response_model=schemas.UtilisateurOut)
def creer_utilisateur(donnees: schemas.UtilisateurCreate, db: Session = Depends(get_db)):
    existant = db.query(models.Utilisateur).filter(
        models.Utilisateur.email == donnees.email
    ).first()
    if existant:
        raise HTTPException(status_code=400, detail="Cet email est déjà utilisé")

    mot_de_passe_chiffre = bcrypt.hashpw(
        donnees.mot_de_passe.encode(), bcrypt.gensalt()
    ).decode()

    utilisateur = models.Utilisateur(
        nom=donnees.nom,
        prenom=donnees.prenom,
        email=donnees.email,
        mot_de_passe=mot_de_passe_chiffre,
        telephone=donnees.telephone,
        role="citoyen",
    )
    db.add(utilisateur)
    db.commit()
    db.refresh(utilisateur)
    return utilisateur
@app.post("/signalements", response_model=schemas.SignalementOut)
def creer_signalement(
    donnees: schemas.SignalementCreate,
    db: Session = Depends(get_db),
    utilisateur: models.Utilisateur = Depends(utilisateur_connecte),
):
    signalement = models.Signalement(
        description=donnees.description,
        latitude=donnees.latitude,
        longitude=donnees.longitude,
        id_utilisateur=utilisateur.id_utilisateur,
    )
    db.add(signalement)
    db.commit()
    db.refresh(signalement)
    return signalement


@app.get("/signalements", response_model=list[schemas.SignalementOut])
def lister_signalements(statut: str | None = None, db: Session = Depends(get_db)):
    requete = db.query(models.Signalement)
    if statut:
        requete = requete.filter(models.Signalement.statut == statut)
    return requete.order_by(models.Signalement.date_creation.desc()).all()


@app.get("/signalements/{id_signalement}", response_model=schemas.SignalementOut)
def voir_signalement(id_signalement: int, db: Session = Depends(get_db)):
    signalement = db.get(models.Signalement, id_signalement)
    if not signalement:
        raise HTTPException(status_code=404, detail="Signalement introuvable")
    return signalement


@app.patch("/signalements/{id_signalement}/statut", response_model=schemas.SignalementOut)
def changer_statut(
    id_signalement: int,
    donnees: schemas.StatutUpdate,
    db: Session = Depends(get_db),
    agent: models.Utilisateur = Depends(agent_ou_admin),
):
    if donnees.nouveau_statut not in STATUTS_VALIDES:
        raise HTTPException(
            status_code=400,
            detail=f"Statut invalide. Valeurs possibles : {STATUTS_VALIDES}",
        )

    signalement = db.get(models.Signalement, id_signalement)
    if not signalement:
        raise HTTPException(status_code=404, detail="Signalement introuvable")

    historique = models.HistoriqueStatut(
        ancien_statut=signalement.statut,
        nouveau_statut=donnees.nouveau_statut,
        id_signalement=id_signalement,
        id_utilisateur=agent.id_utilisateur,
    )
    signalement.statut = donnees.nouveau_statut
    db.add(historique)
    db.commit()
    db.refresh(signalement)
    return signalement


@app.post("/connexion", response_model=schemas.TokenOut)
def connexion(donnees: schemas.ConnexionIn, db: Session = Depends(get_db)):
    utilisateur = db.query(models.Utilisateur).filter(
        models.Utilisateur.email == donnees.email
    ).first()
    if not utilisateur or not bcrypt.checkpw(
        donnees.mot_de_passe.encode(), utilisateur.mot_de_passe.encode()
    ):
        raise HTTPException(status_code=401, detail="Email ou mot de passe incorrect")
    return {"access_token": creer_token(utilisateur), "token_type": "bearer"}