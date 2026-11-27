from sqlalchemy import Column, Integer, String, Text, Numeric, DateTime, ForeignKey, Index
from sqlalchemy.sql import func
from database import Base


class Utilisateur(Base):
    __tablename__ = "utilisateur"
    id_utilisateur = Column(Integer, primary_key=True)
    nom = Column(String(100), nullable=False)
    prenom = Column(String(100), nullable=False)
    email = Column(String(150), unique=True, nullable=False)
    mot_de_passe = Column(String(255), nullable=False)
    telephone = Column(String(20))
    role = Column(String(20), nullable=False, default="citoyen")


class Categorie(Base):
    __tablename__ = "categorie"
    id_categorie = Column(Integer, primary_key=True)
    nom_categorie = Column(String(100), unique=True, nullable=False)
    description = Column(Text)
    code_ia = Column(String(100))
    __table_args__ = (Index("uq_categorie_code_ia", "code_ia", unique=True),)


class Quartier(Base):
    __tablename__ = "quartier"
    id_quartier = Column(Integer, primary_key=True)
    nom_quartier = Column(String(100), nullable=False)
    commune = Column(String(100), nullable=False)


class Signalement(Base):
    __tablename__ = "signalement"
    id_signalement = Column(Integer, primary_key=True)
    description = Column(Text, nullable=False)
    photo = Column(String(255))
    latitude = Column(Numeric(9, 6))
    longitude = Column(Numeric(9, 6))
    date_creation = Column(DateTime, server_default=func.now())
    statut = Column(String(20), nullable=False, default="recu")
    categorie_ia = Column(String(100))
    id_utilisateur = Column(Integer, ForeignKey("utilisateur.id_utilisateur"), nullable=False)
    id_categorie = Column(Integer, ForeignKey("categorie.id_categorie"))
    id_quartier = Column(Integer, ForeignKey("quartier.id_quartier"))

    @property
    def photos(self) -> list[str]:
        """Noms des fichiers photo (la colonne 'photo' contient les noms séparés par des virgules)."""
        return [nom for nom in (self.photo or "").split(",") if nom]


class Commentaire(Base):
    __tablename__ = "commentaire"
    id_commentaire = Column(Integer, primary_key=True)
    texte = Column(Text, nullable=False)
    date_commentaire = Column(DateTime, server_default=func.now())
    id_utilisateur = Column(Integer, ForeignKey("utilisateur.id_utilisateur"), nullable=False)
    id_signalement = Column(Integer, ForeignKey("signalement.id_signalement"), nullable=False)


class HistoriqueStatut(Base):
    __tablename__ = "historique_statut"
    id_historique = Column(Integer, primary_key=True)
    ancien_statut = Column(String(20))
    nouveau_statut = Column(String(20), nullable=False)
    date_changement = Column(DateTime, server_default=func.now())
    id_signalement = Column(Integer, ForeignKey("signalement.id_signalement"), nullable=False)
    id_utilisateur = Column(Integer, ForeignKey("utilisateur.id_utilisateur"), nullable=False)

class CodeReinitialisation(Base):
    __tablename__ = "code_reinitialisation"
    id_code = Column(Integer, primary_key=True)
    id_utilisateur = Column(Integer, ForeignKey("utilisateur.id_utilisateur"), nullable=False)
    code_chiffre = Column(String(255), nullable=False)
    date_expiration = Column(DateTime, nullable=False)
    essais = Column(Integer, nullable=False, default=0)    