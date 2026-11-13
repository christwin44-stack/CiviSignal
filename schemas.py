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
    id_categorie: int | None = None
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


class CategorieOut(BaseModel):
    id_categorie: int
    nom_categorie: str

    model_config = {"from_attributes": True}


class CategorieUpdate(BaseModel):
    id_categorie: int


class CommentaireCreate(BaseModel):
    texte: str


class CommentaireOut(BaseModel):
    id_commentaire: int
    texte: str
    date_commentaire: datetime | None = None
    id_utilisateur: int
    auteur: str   