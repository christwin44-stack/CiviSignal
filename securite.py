from datetime import datetime, timedelta, timezone
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from database import get_db
import models

SECRET_KEY = "fb30c38e6cda636015e87a2167046863d0119e184c68a9f7cbe22ef2a8021cd5"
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