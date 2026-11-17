import uuid
from pathlib import Path
from fastapi import UploadFile, File
from fastapi.staticfiles import StaticFiles
import secrets
from datetime import datetime, timedelta
from fastapi import FastAPI, Depends, HTTPException
from sqlalchemy.orm import Session
import bcrypt
import categorisation
from sqlalchemy import func
from datetime import date

from database import get_db
from securite import (
    creer_token, utilisateur_connecte, agent_ou_admin,
    trop_de_tentatives, noter_echec, effacer_echecs,
)
import models
import schemas

app = FastAPI(title="API Signalement citoyen")
STATUTS_VALIDES = ["recu", "pris_en_charge", "resolu", "rejete"]

DOSSIER_PHOTOS = Path("uploads")
DOSSIER_PHOTOS.mkdir(exist_ok=True)
app.mount("/photos", StaticFiles(directory=DOSSIER_PHOTOS), name="photos")
app.mount("/agent", StaticFiles(directory="web", html=True), name="agent")

TAILLE_MAX_PHOTO = 5 * 1024 * 1024


def extension_image(contenu: bytes):
    if contenu.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if contenu.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    return None



@app.get("/")
def accueil():
    return {"message": "L'API fonctionne"}


@app.post("/utilisateurs", response_model=schemas.UtilisateurOut)
def creer_utilisateur(donnees: schemas.UtilisateurCreate, db: Session = Depends(get_db)):
    if len(donnees.mot_de_passe) < 8:
        raise HTTPException(
            status_code=400,
            detail="Le mot de passe doit contenir au moins 8 caractères",
        )
    if "@" not in donnees.email or len(donnees.email) < 5:
        raise HTTPException(status_code=400, detail="Adresse email invalide")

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
    code, confiance = categorisation.predire(donnees.description)
    nom_categorie = categorisation.NOMS.get(code) if code else None
    categorie = None
    if nom_categorie:
        categorie = db.query(models.Categorie).filter(
            models.Categorie.nom_categorie == nom_categorie
        ).first()

    signalement = models.Signalement(
        description=donnees.description,
        latitude=donnees.latitude,
        longitude=donnees.longitude,
        id_utilisateur=utilisateur.id_utilisateur,
        categorie_ia=nom_categorie,
        id_categorie=categorie.id_categorie if categorie else None,
    )
    db.add(signalement)
    db.commit()
    db.refresh(signalement)
    return signalement


@app.get("/signalements", response_model=list[schemas.SignalementOut])
def lister_signalements(
    statut: str | None = None,
    db: Session = Depends(get_db),
    agent: models.Utilisateur = Depends(agent_ou_admin),
):
    requete = db.query(models.Signalement)
    if statut:
        requete = requete.filter(models.Signalement.statut == statut)
    return requete.order_by(models.Signalement.date_creation.desc()).all()


@app.get("/signalements/{id_signalement}", response_model=schemas.SignalementOut)
def voir_signalement(
    id_signalement: int,
    db: Session = Depends(get_db),
    agent: models.Utilisateur = Depends(agent_ou_admin),
):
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
    cle = donnees.email.strip().lower()
    if trop_de_tentatives(cle):
        raise HTTPException(
            status_code=429,
            detail="Trop de tentatives. Réessaie dans 15 minutes.",
        )

    utilisateur = db.query(models.Utilisateur).filter(
        models.Utilisateur.email == donnees.email
    ).first()
    if not utilisateur or not bcrypt.checkpw(
        donnees.mot_de_passe.encode(), utilisateur.mot_de_passe.encode()
    ):
        noter_echec(cle)
        raise HTTPException(status_code=401, detail="Email ou mot de passe incorrect")

    effacer_echecs(cle)
    return {"access_token": creer_token(utilisateur), "token_type": "bearer"}


@app.get("/mes-signalements", response_model=list[schemas.SignalementOut])
def mes_signalements(
    db: Session = Depends(get_db),
    utilisateur: models.Utilisateur = Depends(utilisateur_connecte),
):
    return (
        db.query(models.Signalement)
        .filter(models.Signalement.id_utilisateur == utilisateur.id_utilisateur)
        .order_by(models.Signalement.date_creation.desc())
        .all()
    )    


@app.post("/mot-de-passe/demande")
def demander_code(donnees: schemas.DemandeCode, db: Session = Depends(get_db)):
    utilisateur = db.query(models.Utilisateur).filter(
        models.Utilisateur.email == donnees.email
    ).first()
    if utilisateur:
        code = f"{secrets.randbelow(1000000):06d}"
        db.query(models.CodeReinitialisation).filter(
            models.CodeReinitialisation.id_utilisateur == utilisateur.id_utilisateur
        ).delete()
        db.add(models.CodeReinitialisation(
            id_utilisateur=utilisateur.id_utilisateur,
            code_chiffre=bcrypt.hashpw(code.encode(), bcrypt.gensalt()).decode(),
            date_expiration=datetime.utcnow() + timedelta(minutes=15),
        ))
        db.commit()
        print(f"[MODE DEMO] Code de réinitialisation pour {utilisateur.email} : {code}")
    return {"message": "Si cet email existe, un code a été envoyé."}


@app.post("/mot-de-passe/reinitialiser")
def reinitialiser_mot_de_passe(donnees: schemas.NouveauMotDePasse, db: Session = Depends(get_db)):
    if len(donnees.nouveau_mot_de_passe) < 8:
        raise HTTPException(status_code=400, detail="Le mot de passe doit contenir au moins 8 caractères")

    refus = HTTPException(status_code=400, detail="Code invalide ou expiré")
    utilisateur = db.query(models.Utilisateur).filter(
        models.Utilisateur.email == donnees.email
    ).first()
    if not utilisateur:
        raise refus

    enregistrement = db.query(models.CodeReinitialisation).filter(
        models.CodeReinitialisation.id_utilisateur == utilisateur.id_utilisateur
    ).first()
    if (not enregistrement
            or enregistrement.date_expiration < datetime.utcnow()
            or enregistrement.essais >= 5):
        raise refus

    if not bcrypt.checkpw(donnees.code.encode(), enregistrement.code_chiffre.encode()):
        enregistrement.essais += 1
        db.commit()
        raise refus

    utilisateur.mot_de_passe = bcrypt.hashpw(
        donnees.nouveau_mot_de_passe.encode(), bcrypt.gensalt()
    ).decode()
    db.delete(enregistrement)
    db.commit()
    return {"message": "Mot de passe modifié"}

@app.post("/signalements/{id_signalement}/photo", response_model=schemas.SignalementOut)
def ajouter_photo(
    id_signalement: int,
    fichier: UploadFile = File(...),
    db: Session = Depends(get_db),
    utilisateur: models.Utilisateur = Depends(utilisateur_connecte),
):
    signalement = db.get(models.Signalement, id_signalement)
    if not signalement:
        raise HTTPException(status_code=404, detail="Signalement introuvable")
    if signalement.id_utilisateur != utilisateur.id_utilisateur:
        raise HTTPException(status_code=403, detail="Ce signalement n'est pas le tien")

    contenu = fichier.file.read(TAILLE_MAX_PHOTO + 1)
    if len(contenu) > TAILLE_MAX_PHOTO:
        raise HTTPException(status_code=400, detail="Photo trop lourde (5 Mo maximum)")
    extension = extension_image(contenu)
    if extension is None:
        raise HTTPException(status_code=400, detail="Format non accepté (JPEG ou PNG)")

    nom = uuid.uuid4().hex + extension
    (DOSSIER_PHOTOS / nom).write_bytes(contenu)
    signalement.photo = nom
    db.commit()
    db.refresh(signalement)
    return signalement

@app.get("/moi", response_model=schemas.UtilisateurOut)
def moi(utilisateur: models.Utilisateur = Depends(utilisateur_connecte)):
    return utilisateur    

@app.get("/statistiques")
def statistiques(
    jours: int = 30,
    db: Session = Depends(get_db),
    agent: models.Utilisateur = Depends(agent_ou_admin),
):
    jours = max(1, min(jours, 365))
    S = models.Signalement
    H = models.HistoriqueStatut

    total = db.query(func.count(S.id_signalement)).scalar()
    par_statut = {
        statut: n
        for statut, n in db.query(S.statut, func.count(S.id_signalement)).group_by(S.statut).all()
    }
    resolus = par_statut.get("resolu", 0)
    en_attente = par_statut.get("recu", 0) + par_statut.get("pris_en_charge", 0)

    categorie = func.coalesce(S.categorie_ia, "Non classé")
    nombre = func.count(S.id_signalement)
    lignes = db.query(categorie, nombre).group_by(categorie).order_by(nombre.desc()).all()
    par_categorie = [{"categorie": c, "nombre": n} for c, n in lignes]

    debut = date.today() - timedelta(days=jours - 1)
    jour = func.date(S.date_creation)
    comptes = dict(
        db.query(jour, nombre).filter(S.date_creation >= debut).group_by(jour).all()
    )
    par_jour = []
    for i in range(jours):
        d = debut + timedelta(days=i)
        par_jour.append({"date": d.isoformat(), "nombre": comptes.get(d, 0)})

    delai = (
        db.query(func.avg(func.extract("epoch", H.date_changement - S.date_creation)) / 3600)
        .select_from(H)
        .join(S, S.id_signalement == H.id_signalement)
        .filter(H.nouveau_statut == "resolu")
        .scalar()
    )

    return {
        "total": total,
        "resolus": resolus,
        "taux_resolution": round(100 * resolus / total) if total else 0,
        "en_attente": en_attente,
        "delai_moyen_heures": round(float(delai), 1) if delai is not None else None,
        "par_statut": par_statut,
        "par_categorie": par_categorie,
        "par_jour": par_jour,
    }

@app.get("/categories", response_model=list[schemas.CategorieOut])
def lister_categories(
    db: Session = Depends(get_db),
    agent: models.Utilisateur = Depends(agent_ou_admin),
):
    return db.query(models.Categorie).order_by(models.Categorie.id_categorie).all()


@app.patch("/signalements/{id_signalement}/categorie", response_model=schemas.SignalementOut)
def corriger_categorie(
    id_signalement: int,
    donnees: schemas.CategorieUpdate,
    db: Session = Depends(get_db),
    agent: models.Utilisateur = Depends(agent_ou_admin),
):
    signalement = db.get(models.Signalement, id_signalement)
    if not signalement:
        raise HTTPException(status_code=404, detail="Signalement introuvable")
    categorie = db.get(models.Categorie, donnees.id_categorie)
    if not categorie:
        raise HTTPException(status_code=404, detail="Catégorie introuvable")

    signalement.id_categorie = categorie.id_categorie
    db.commit()
    db.refresh(signalement)
    return signalement


@app.get("/signalements/{id_signalement}/commentaires", response_model=list[schemas.CommentaireOut])
def lister_commentaires(
    id_signalement: int,
    db: Session = Depends(get_db),
    agent: models.Utilisateur = Depends(agent_ou_admin),
):
    if not db.get(models.Signalement, id_signalement):
        raise HTTPException(status_code=404, detail="Signalement introuvable")

    lignes = (
        db.query(models.Commentaire, models.Utilisateur)
        .join(models.Utilisateur, models.Utilisateur.id_utilisateur == models.Commentaire.id_utilisateur)
        .filter(models.Commentaire.id_signalement == id_signalement)
        .order_by(models.Commentaire.date_commentaire.asc())
        .all()
    )
    return [
        schemas.CommentaireOut(
            id_commentaire=c.id_commentaire,
            texte=c.texte,
            date_commentaire=c.date_commentaire,
            id_utilisateur=c.id_utilisateur,
            auteur=u.prenom + " " + u.nom,
        )
        for c, u in lignes
    ]


@app.post("/signalements/{id_signalement}/commentaires", response_model=schemas.CommentaireOut)
def ajouter_commentaire(
    id_signalement: int,
    donnees: schemas.CommentaireCreate,
    db: Session = Depends(get_db),
    agent: models.Utilisateur = Depends(agent_ou_admin),
):
    if not db.get(models.Signalement, id_signalement):
        raise HTTPException(status_code=404, detail="Signalement introuvable")
    texte = donnees.texte.strip()
    if not texte:
        raise HTTPException(status_code=400, detail="Le commentaire est vide")
    if len(texte) > 500:
        raise HTTPException(status_code=400, detail="Commentaire trop long (500 caractères maximum)")

    commentaire = models.Commentaire(
        texte=texte,
        id_utilisateur=agent.id_utilisateur,
        id_signalement=id_signalement,
    )
    db.add(commentaire)
    db.commit()
    db.refresh(commentaire)
    return schemas.CommentaireOut(
        id_commentaire=commentaire.id_commentaire,
        texte=commentaire.texte,
        date_commentaire=commentaire.date_commentaire,
        id_utilisateur=commentaire.id_utilisateur,
        auteur=agent.prenom + " " + agent.nom,
    )