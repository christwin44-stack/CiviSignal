from pydantic import BaseModel
from datetime import datetime


class UtilisateurCreate(BaseModel):
    nom: str
    prenom: str
    email: str
    mot_de_passe: str
    telephone: str | None = None


class UtilisateurOut(BaseModel):
    id_utilisateur: int
    nom: str
    prenom: str
    email: str
    role: str

    model_config = {"from_attributes": True}

    
class SignalementCreate(BaseModel):
    description: str
    latitude: float | None = None
    longitude: float | None = None


class SignalementOut(BaseModel):
    id_signalement: int
    description: str
    photo: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    date_creation: datetime | None = None
    statut: str
    categorie_ia: str | None = None
    id_utilisateur: int

    model_config = {"from_attributes": True}    

class StatutUpdate(BaseModel):
    nouveau_statut: str
     

class ConnexionIn(BaseModel):
    email: str
    mot_de_passe: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str    

class DemandeCode(BaseModel):
    email: str


class NouveauMotDePasse(BaseModel):
    email: str
    code: str
    nouveau_mot_de_passe: str    