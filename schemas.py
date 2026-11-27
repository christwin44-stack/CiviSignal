from pydantic import BaseModel, Field, field_validator
from datetime import datetime
from typing import Literal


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
    photos: list[str] = Field(default_factory=list)
    latitude: float | None = None
    longitude: float | None = None
    date_creation: datetime | None = None
    statut: str
    categorie_ia: str | None = None
    id_categorie: int | None = None
    id_utilisateur: int

    @field_validator("photo")
    @classmethod
    def premiere_photo(cls, valeur):
        return valeur.split(",")[0] if valeur else valeur

    model_config = {"from_attributes": True}    


class GeocodageOut(BaseModel):
    adresse: str | None = None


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


class AdminUtilisateurCreate(BaseModel):
    nom: str = Field(min_length=1, max_length=100)
    prenom: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=5, max_length=150)
    mot_de_passe: str = Field(min_length=8)
    telephone: str | None = Field(default=None, max_length=20)
    role: Literal["agent", "administrateur"] = "agent"


class AdminUtilisateurUpdate(BaseModel):
    nom: str | None = Field(default=None, min_length=1, max_length=100)
    prenom: str | None = Field(default=None, min_length=1, max_length=100)
    email: str | None = Field(default=None, min_length=5, max_length=150)
    telephone: str | None = Field(default=None, max_length=20)
    role: Literal["agent", "administrateur"] | None = None


class AdminCategorieCreate(BaseModel):
    nom_categorie: str = Field(min_length=1, max_length=100)


class AdminCategorieUpdate(BaseModel):
    nom_categorie: str = Field(min_length=1, max_length=100)


class CommentaireCreate(BaseModel):
    texte: str


class CommentaireOut(BaseModel):
    id_commentaire: int
    texte: str
    date_commentaire: datetime | None = None
    id_utilisateur: int
    auteur: str   