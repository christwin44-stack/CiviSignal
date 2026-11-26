from datetime import datetime, timedelta, timezone
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from database import get_db
import models
import os
from dotenv import load_dotenv

import time
from collections import defaultdict

load_dotenv()

SECRET_KEY = os.environ.get("SECRET_KEY", "")
if len(SECRET_KEY) < 32:
    raise RuntimeError("SECRET_KEY est absente ou trop courte (32 caractères minimum). Vérifie ton fichier .env.")
ALGORITHME = "HS256"
DUREE_HEURES = 24

schema_bearer = HTTPBearer()


def creer_token(utilisateur):
    expiration = datetime.now(timezone.utc) + timedelta(hours=DUREE_HEURES)
    contenu = {"sub": str(utilisateur.id_utilisateur), "exp": expiration}
    return jwt.encode(contenu, SECRET_KEY, algorithm=ALGORITHME)


def utilisateur_connecte(
    identifiants: HTTPAuthorizationCredentials = Depends(schema_bearer),
    db: Session = Depends(get_db),
):
    try:
        contenu = jwt.decode(identifiants.credentials, SECRET_KEY, algorithms=[ALGORITHME])
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Jeton invalide ou expiré")
    utilisateur = db.get(models.Utilisateur, int(contenu["sub"]))
    if not utilisateur:
        raise HTTPException(status_code=401, detail="Utilisateur introuvable")
    return utilisateur


def agent_ou_admin(utilisateur=Depends(utilisateur_connecte)):
    if utilisateur.role not in ("agent", "administrateur"):
        raise HTTPException(status_code=403, detail="Accès réservé aux agents et administrateurs")
    return utilisateur


def administrateur(utilisateur=Depends(utilisateur_connecte)):
    if utilisateur.role != "administrateur":
        raise HTTPException(status_code=403, detail="Accès réservé aux administrateurs")
    return utilisateur


ECHECS = defaultdict(list)
MAX_ECHECS = 5
FENETRE_SECONDES = 15 * 60


def trop_de_tentatives(cle: str) -> bool:
    maintenant = time.time()
    ECHECS[cle] = [t for t in ECHECS[cle] if maintenant - t < FENETRE_SECONDES]
    return len(ECHECS[cle]) >= MAX_ECHECS


def noter_echec(cle: str) -> None:
    ECHECS[cle].append(time.time())


def effacer_echecs(cle: str) -> None:
    ECHECS.pop(cle, None)