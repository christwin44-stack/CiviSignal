import json
import secrets
import threading
import time
import uuid
from datetime import datetime, timedelta
from datetime import date
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from fastapi import UploadFile, File
from fastapi.staticfiles import StaticFiles
from fastapi import FastAPI, Depends, HTTPException, Query
from sqlalchemy.orm import Session
import bcrypt
import categorisation
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError

from database import get_db
from securite import (
    creer_token, utilisateur_connecte, agent_ou_admin, administrateur,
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
_GEOCODAGE_LOCK = threading.Lock()
_GEOCODAGE_CACHE: dict[tuple[float, float], str | None] = {}
_GEOCODAGE_DERNIERE_REQUETE = 0.0


def extension_image(contenu: bytes):
    if contenu.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if contenu.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    return None


def normaliser_email(email: str) -> str:
    email = email.strip().lower()
    parties = email.split("@")
    if (
        len(email) < 5
        or len(email) > 150
        or len(parties) != 2
        or not parties[0]
        or not parties[1]
    ):
        raise HTTPException(status_code=400, detail="Adresse email invalide")
    return email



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
    email = normaliser_email(donnees.email)

    existant = db.query(models.Utilisateur).filter(
        func.lower(models.Utilisateur.email) == email
    ).first()
    if existant:
        raise HTTPException(status_code=400, detail="Cet email est déjà utilisé")

    mot_de_passe_chiffre = bcrypt.hashpw(
        donnees.mot_de_passe.encode(), bcrypt.gensalt()
    ).decode()

    utilisateur = models.Utilisateur(
        nom=donnees.nom,
        prenom=donnees.prenom,
        email=email,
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
    categorie = None
    if code:
        categorie = db.query(models.Categorie).filter(
            models.Categorie.code_ia == code
        ).first()
    nom_categorie = (
        categorie.nom_categorie
        if categorie
        else categorisation.NOMS.get(code) if code else None
    )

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


def _formater_adresse_nominatim(donnees: dict) -> str | None:
    adresse = donnees.get("address")
    if isinstance(adresse, dict):
        voie = next((
            adresse.get(cle)
            for cle in ("road", "pedestrian", "footway", "residential", "path", "service")
            if adresse.get(cle)
        ), None)
        numero = adresse.get("house_number")
        localite = (
            adresse.get("city")
            or adresse.get("town")
            or adresse.get("village")
            or adresse.get("municipality")
        )
        composants = [
            f"{numero} {voie}" if numero and voie else voie,
            adresse.get("neighbourhood"),
            adresse.get("quarter"),
            adresse.get("suburb"),
            adresse.get("city_district"),
            adresse.get("village") if localite != adresse.get("village") else None,
            localite,
        ]
        composants_uniques = []
        for composant in composants:
            if composant and str(composant).casefold() not in {
                valeur.casefold() for valeur in composants_uniques
            }:
                composants_uniques.append(str(composant))
        if voie:
            return ", ".join(composants_uniques)
        sous_localites = (
            adresse.get("neighbourhood"),
            adresse.get("quarter"),
            adresse.get("suburb"),
            adresse.get("city_district"),
            adresse.get("village") if localite != adresse.get("village") else None,
        )
        if any(
            valeur and (not localite or str(valeur).casefold() != str(localite).casefold())
            for valeur in sous_localites
        ):
            return ", ".join(composants_uniques)

    libelle = donnees.get("display_name")
    if isinstance(libelle, str) and libelle.strip():
        pays = adresse.get("country") if isinstance(adresse, dict) else None
        morceaux = [morceau.strip() for morceau in libelle.split(",") if morceau.strip()]
        if pays:
            morceaux = [morceau for morceau in morceaux if morceau.casefold() != str(pays).casefold()]
        return ", ".join(morceaux) or libelle.strip()
    if isinstance(adresse, dict):
        localite = adresse.get("city") or adresse.get("town") or adresse.get("village")
        return str(localite) if localite else None
    return None


def _geocoder_inverse(latitude: float, longitude: float) -> str | None:
    global _GEOCODAGE_DERNIERE_REQUETE

    cle = (round(latitude, 5), round(longitude, 5))
    with _GEOCODAGE_LOCK:
        if cle in _GEOCODAGE_CACHE:
            return _GEOCODAGE_CACHE[cle]

        attente = 1.0 - (time.monotonic() - _GEOCODAGE_DERNIERE_REQUETE)
        if attente > 0:
            time.sleep(attente)

        params = urlencode({
            "lat": latitude,
            "lon": longitude,
            "format": "jsonv2",
            "addressdetails": 1,
            "accept-language": "fr",
            "zoom": 18,
            "layer": "address",
        })
        requete = Request(
            "https://nominatim.openstreetmap.org/reverse?" + params,
            headers={"User-Agent": "CiviSignal/1.0 (service de signalement citoyen)"},
        )
        _GEOCODAGE_DERNIERE_REQUETE = time.monotonic()
        try:
            with urlopen(requete, timeout=5) as reponse:
                donnees = json.load(reponse)
        except HTTPError as erreur:
            if erreur.code == 404:
                _GEOCODAGE_CACHE[cle] = None
                return None
            raise HTTPException(
                status_code=502,
                detail="Le service d’adresse a répondu avec une erreur.",
            ) from erreur
        except (URLError, TimeoutError) as erreur:
            raise HTTPException(
                status_code=502,
                detail="Le service d’adresse est temporairement inaccessible.",
            ) from erreur
        except (json.JSONDecodeError, UnicodeDecodeError) as erreur:
            raise HTTPException(
                status_code=502,
                detail="Le service d’adresse a renvoyé une réponse invalide.",
            ) from erreur

        if not isinstance(donnees, dict):
            raise HTTPException(
                status_code=502,
                detail="Le service d’adresse a renvoyé une réponse invalide.",
            )
        resultat = _formater_adresse_nominatim(donnees)
        _GEOCODAGE_CACHE[cle] = resultat
        if len(_GEOCODAGE_CACHE) > 512:
            _GEOCODAGE_CACHE.pop(next(iter(_GEOCODAGE_CACHE)))
        return resultat


@app.get(
    "/geocodage/inverse",
    response_model=schemas.GeocodageOut,
    summary="Convertir des coordonnées en adresse",
    description="Recherche une adresse en français via OpenStreetMap Nominatim.",
    dependencies=[Depends(agent_ou_admin)],
)
def geocoder_position(
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
):
    return {"adresse": _geocoder_inverse(latitude, longitude)}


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

    existantes = signalement.photos
    if len(existantes) >= 3:
        raise HTTPException(status_code=400, detail="3 photos maximum par signalement")
    nom = uuid.uuid4().hex + extension
    (DOSSIER_PHOTOS / nom).write_bytes(contenu)
    signalement.photo = ",".join(existantes + [nom])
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

    categorie = func.coalesce(models.Categorie.nom_categorie, S.categorie_ia, "Non classé")
    nombre = func.count(S.id_signalement)
    lignes = (
        db.query(categorie, nombre)
        .select_from(S)
        .outerjoin(models.Categorie, models.Categorie.id_categorie == S.id_categorie)
        .group_by(categorie)
        .order_by(nombre.desc())
        .all()
    )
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


@app.get("/admin/utilisateurs", response_model=list[schemas.UtilisateurOut])
def lister_utilisateurs_admin(
    db: Session = Depends(get_db),
    _: models.Utilisateur = Depends(administrateur),
):
    return (
        db.query(models.Utilisateur)
        .filter(models.Utilisateur.role.in_(("agent", "administrateur")))
        .order_by(models.Utilisateur.prenom, models.Utilisateur.nom)
        .all()
    )


@app.post(
    "/admin/utilisateurs",
    response_model=schemas.UtilisateurOut,
    status_code=201,
)
def creer_utilisateur_admin(
    donnees: schemas.AdminUtilisateurCreate,
    db: Session = Depends(get_db),
    _: models.Utilisateur = Depends(administrateur),
):
    email = normaliser_email(donnees.email)
    if db.query(models.Utilisateur).filter(
        func.lower(models.Utilisateur.email) == email
    ).first():
        raise HTTPException(status_code=409, detail="Cet email est déjà utilisé")

    mot_de_passe = donnees.mot_de_passe.encode()
    if len(mot_de_passe) > 72:
        raise HTTPException(
            status_code=400,
            detail="Le mot de passe ne peut pas dépasser 72 octets",
        )
    utilisateur = models.Utilisateur(
        nom=donnees.nom.strip(),
        prenom=donnees.prenom.strip(),
        email=email,
        mot_de_passe=bcrypt.hashpw(mot_de_passe, bcrypt.gensalt()).decode(),
        telephone=donnees.telephone.strip() if donnees.telephone else None,
        role=donnees.role,
    )
    if not utilisateur.nom or not utilisateur.prenom:
        raise HTTPException(status_code=400, detail="Nom et prénom obligatoires")

    db.add(utilisateur)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Cet email est déjà utilisé")
    db.refresh(utilisateur)
    return utilisateur


@app.patch(
    "/admin/utilisateurs/{id_utilisateur}",
    response_model=schemas.UtilisateurOut,
)
def modifier_utilisateur_admin(
    id_utilisateur: int,
    donnees: schemas.AdminUtilisateurUpdate,
    db: Session = Depends(get_db),
    admin: models.Utilisateur = Depends(administrateur),
):
    utilisateur = db.get(models.Utilisateur, id_utilisateur)
    if not utilisateur or utilisateur.role not in ("agent", "administrateur"):
        raise HTTPException(status_code=404, detail="Compte agent introuvable")

    changements = donnees.model_dump(exclude_unset=True)
    if not changements:
        raise HTTPException(status_code=400, detail="Aucune modification fournie")
    if "role" in changements and changements["role"] is None:
        raise HTTPException(status_code=400, detail="Rôle invalide")
    if (
        id_utilisateur == admin.id_utilisateur
        and changements.get("role", utilisateur.role) != "administrateur"
    ):
        raise HTTPException(
            status_code=400,
            detail="Tu ne peux pas retirer ton propre rôle administrateur",
        )
    if (
        utilisateur.role == "administrateur"
        and changements.get("role") == "agent"
        and db.query(models.Utilisateur)
        .filter(models.Utilisateur.role == "administrateur")
        .count() <= 1
    ):
        raise HTTPException(
            status_code=409,
            detail="Le dernier administrateur ne peut pas être rétrogradé",
        )

    if "email" in changements:
        if changements["email"] is None:
            raise HTTPException(status_code=400, detail="Adresse email invalide")
        email = normaliser_email(changements["email"])
        if db.query(models.Utilisateur).filter(
            func.lower(models.Utilisateur.email) == email,
            models.Utilisateur.id_utilisateur != id_utilisateur,
        ).first():
            raise HTTPException(status_code=409, detail="Cet email est déjà utilisé")
        changements["email"] = email

    for champ in ("nom", "prenom"):
        if champ in changements:
            valeur = changements[champ]
            if valeur is None or not valeur.strip():
                raise HTTPException(status_code=400, detail=f"{champ.capitalize()} obligatoire")
            changements[champ] = valeur.strip()
    if "telephone" in changements and changements["telephone"] is not None:
        changements["telephone"] = changements["telephone"].strip() or None

    for champ, valeur in changements.items():
        setattr(utilisateur, champ, valeur)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Modification en conflit avec un compte existant")
    db.refresh(utilisateur)
    return utilisateur


@app.post(
    "/admin/categories",
    response_model=schemas.CategorieOut,
    status_code=201,
)
def creer_categorie_admin(
    donnees: schemas.AdminCategorieCreate,
    db: Session = Depends(get_db),
    _: models.Utilisateur = Depends(administrateur),
):
    nom = donnees.nom_categorie.strip()
    if not nom:
        raise HTTPException(status_code=400, detail="Le nom de catégorie est obligatoire")
    if db.query(models.Categorie).filter(
        func.lower(models.Categorie.nom_categorie) == nom.lower()
    ).first():
        raise HTTPException(status_code=409, detail="Cette catégorie existe déjà")
    categorie = models.Categorie(nom_categorie=nom)
    db.add(categorie)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Cette catégorie existe déjà")
    db.refresh(categorie)
    return categorie


@app.patch("/admin/categories/{id_categorie}", response_model=schemas.CategorieOut)
def modifier_categorie_admin(
    id_categorie: int,
    donnees: schemas.AdminCategorieUpdate,
    db: Session = Depends(get_db),
    _: models.Utilisateur = Depends(administrateur),
):
    categorie = db.get(models.Categorie, id_categorie)
    if not categorie:
        raise HTTPException(status_code=404, detail="Catégorie introuvable")
    nom = donnees.nom_categorie.strip()
    if not nom:
        raise HTTPException(status_code=400, detail="Le nom de catégorie est obligatoire")
    if db.query(models.Categorie).filter(
        func.lower(models.Categorie.nom_categorie) == nom.lower(),
        models.Categorie.id_categorie != id_categorie,
    ).first():
        raise HTTPException(status_code=409, detail="Cette catégorie existe déjà")

    ancien_nom = categorie.nom_categorie
    categorie.nom_categorie = nom
    db.query(models.Signalement).filter(
        or_(
            models.Signalement.id_categorie == id_categorie,
            models.Signalement.categorie_ia == ancien_nom,
        )
    ).update(
        {models.Signalement.categorie_ia: nom},
        synchronize_session=False,
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Cette catégorie existe déjà")
    db.refresh(categorie)
    return categorie


@app.delete("/admin/categories/{id_categorie}")
def supprimer_categorie_admin(
    id_categorie: int,
    db: Session = Depends(get_db),
    _: models.Utilisateur = Depends(administrateur),
):
    categorie = db.get(models.Categorie, id_categorie)
    if not categorie:
        raise HTTPException(status_code=404, detail="Catégorie introuvable")
    if categorie.code_ia is not None:
        raise HTTPException(
            status_code=409,
            detail="Cette catégorie est liée au modèle IA et ne peut pas être supprimée",
        )
    utilisee = db.query(models.Signalement.id_signalement).filter(
        or_(
            models.Signalement.id_categorie == id_categorie,
            models.Signalement.categorie_ia == categorie.nom_categorie,
        )
    ).first()
    if utilisee:
        raise HTTPException(
            status_code=409,
            detail="Cette catégorie est utilisée par des signalements et ne peut pas être supprimée",
        )
    db.delete(categorie)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Cette catégorie est utilisée par des signalements et ne peut pas être supprimée",
        )
    return {"message": "Catégorie supprimée"}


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