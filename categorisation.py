from pathlib import Path
import joblib

CHEMIN_MODELE = Path(__file__).parent / "ia" / "modele_categorie.joblib"
SEUIL = 0.40

NOMS = {
    "voirie": "Voirie dégradée",
    "insalubrite": "Insalubrité et déchets",
    "inondation": "Inondation et caniveaux bouchés",
    "eclairage": "Éclairage public défaillant",
    "eau": "Eau et fuites",
    "autre": "Autre",
}

_modele = joblib.load(CHEMIN_MODELE) if CHEMIN_MODELE.exists() else None


def predire(texte):
    if _modele is None:
        return None, 0.0
    probas = _modele.predict_proba([texte])[0]
    i = probas.argmax()
    code = _modele.classes_[i]
    confiance = float(probas[i])
    if confiance < SEUIL:
        code = "autre"
    return code, confiance