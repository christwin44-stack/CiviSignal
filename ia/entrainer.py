import csv
import re
import statistics
import unicodedata
from collections import Counter
from pathlib import Path

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline


DOSSIER = Path(__file__).resolve().parent
FICHIER_CLASSE = DOSSIER / "donnees_classe.csv"
FICHIER_HISTORIQUE = DOSSIER / "donnees_signalements.csv"
FICHIER_MODELE = DOSSIER / "modele_categorie.joblib"

CATEGORIES_CLASSE = {"voirie", "insalubrite", "inondation", "eclairage", "eau"}
MAPPING_ANCIENNES_CATEGORIES = {
    "nid_de_poule": "voirie",
    "depot_sauvage": "insalubrite",
    "caniveau_bouche": "inondation",
    "eclairage": "eclairage",
    "autre": "autre",
}
COMMUNES = (
    "Abobo",
    "Adjamé",
    "Anyama",
    "Attécoubé",
    "Bingerville",
    "Cocody",
    "Koumassi",
    "Marcory",
    "Plateau",
    "Port-Bouët",
    "Treichville",
    "Yopougon",
    "Yamoussoukro",
)
FORMULES_FINALES = (
    "c'est urgent",
    "svp",
    "depuis longtemps",
    "on a besoin d'aide",
)


def sans_accents(texte):
    texte = unicodedata.normalize("NFKD", texte.casefold())
    return "".join(
        caractere
        for caractere in texte
        if not unicodedata.combining(caractere)
    ).replace("’", "'")


COMMUNES_NORMALISEES = tuple(sans_accents(commune) for commune in COMMUNES)
MOTIF_COMMUNES = re.compile(
    r"(?<!\w)(?:" + "|".join(re.escape(c) for c in COMMUNES_NORMALISEES) + r")(?!\w)"
)
MOTIF_FORMULE_FINALE = re.compile(
    r"\s+(?:"
    + "|".join(re.escape(formule) for formule in FORMULES_FINALES)
    + r")[.!?…]*\s*$"
)


def normaliser_formulation(texte):
    texte = sans_accents(texte)
    texte = MOTIF_FORMULE_FINALE.sub("", texte)
    texte = MOTIF_COMMUNES.sub(" commune ", texte)
    texte = re.sub(r"[.!?…]+$", "", texte)
    return " ".join(texte.split())


def charger_nouveau_jeu():
    with FICHIER_CLASSE.open("r", encoding="utf-8-sig", newline="") as fichier:
        lecteur = csv.DictReader(fichier)
        if not lecteur.fieldnames or not {"texte", "categorie"}.issubset(lecteur.fieldnames):
            raise ValueError(
                "donnees_classe.csv doit contenir les colonnes texte et categorie."
            )
        lignes = list(lecteur)

    textes_par_categorie = {}
    for numero, ligne in enumerate(lignes, start=2):
        texte = (ligne.get("texte") or "").strip()
        categorie = (ligne.get("categorie") or "").strip().lower()
        if not texte:
            raise ValueError(f"Texte vide dans donnees_classe.csv, ligne {numero}.")
        if categorie not in CATEGORIES_CLASSE:
            raise ValueError(
                f"Catégorie inattendue dans donnees_classe.csv, ligne {numero} : "
                f"{categorie!r}."
            )
        categorie_existante = textes_par_categorie.get(texte)
        if categorie_existante is not None and categorie_existante != categorie:
            raise ValueError(
                "Le même texte exact reçoit plusieurs catégories dans "
                f"donnees_classe.csv (ligne {numero})."
            )
        textes_par_categorie[texte] = categorie

    return lignes, [
        {"texte": texte, "categorie": categorie}
        for texte, categorie in textes_par_categorie.items()
    ]


def reparer_texte_historique(texte):
    if not any(marqueur in texte for marqueur in ("Ã", "Â", "â€")):
        return texte
    try:
        return texte.encode("cp1252").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return texte


def retirer_guillemets(valeur):
    valeur = valeur.strip()
    if len(valeur) >= 2 and valeur[0] == valeur[-1] == '"':
        return valeur[1:-1].replace('""', '"')
    return valeur


def charger_ancien_jeu():
    contenu = FICHIER_HISTORIQUE.read_bytes()
    try:
        texte_csv = contenu.decode("utf-8-sig")
    except UnicodeDecodeError:
        texte_csv = contenu.decode("cp1252")

    lignes = texte_csv.splitlines()
    if not lignes or [col.strip().lower() for col in lignes[0].split(",")] != [
        "description",
        "categorie",
    ]:
        raise ValueError(
            "donnees_signalements.csv doit commencer par les colonnes "
            "description,categorie."
        )

    enregistrements = []
    categories = Counter()
    lignes_sans_categorie = 0
    textes_repares = 0
    for numero, ligne in enumerate(lignes[1:], start=2):
        if not ligne.strip():
            continue
        if "," not in ligne:
            lignes_sans_categorie += 1
            continue

        description, code = ligne.rsplit(",", 1)
        description = retirer_guillemets(description)
        code = retirer_guillemets(code).strip().lower()
        if code not in MAPPING_ANCIENNES_CATEGORIES:
            raise ValueError(
                f"Catégorie historique inconnue à la ligne {numero} : {code!r}."
            )
        if not description.strip():
            raise ValueError(f"Description vide dans le jeu historique, ligne {numero}.")

        texte_repare = reparer_texte_historique(description.strip())
        textes_repares += texte_repare != description.strip()
        categorie = MAPPING_ANCIENNES_CATEGORIES[code]
        enregistrements.append({"texte": texte_repare, "categorie": categorie})
        categories[categorie] += 1

    if not categories["autre"]:
        raise ValueError("Le jeu historique ne contient aucun exemple de la classe autre.")
    return enregistrements, categories, lignes_sans_categorie, textes_repares


def creer_modele():
    return Pipeline(
        [
            (
                "vecteur",
                TfidfVectorizer(
                    analyzer="char_wb",
                    ngram_range=(2, 5),
                    sublinear_tf=True,
                    strip_accents="unicode",
                ),
            ),
            (
                "classifieur",
                LogisticRegression(
                    C=10,
                    max_iter=1000,
                    class_weight="balanced",
                ),
            ),
        ]
    )


def main():
    lignes_classe, nouveau_jeu = charger_nouveau_jeu()
    ancien_jeu, categories_anciennes, lignes_sans_categorie, textes_repares = (
        charger_ancien_jeu()
    )

    textes_par_categorie = {
        ligne["texte"]: ligne["categorie"]
        for ligne in nouveau_jeu
    }
    doublons_combines = 0
    for ligne in ancien_jeu:
        categorie_existante = textes_par_categorie.get(ligne["texte"])
        if categorie_existante is not None:
            if categorie_existante != ligne["categorie"]:
                raise ValueError(
                    "Un texte exact des deux jeux reçoit des catégories différentes : "
                    f"{ligne['texte']!r}."
                )
            doublons_combines += 1
            continue
        textes_par_categorie[ligne["texte"]] = ligne["categorie"]

    enregistrements = [
        {"texte": texte, "categorie": categorie}
        for texte, categorie in textes_par_categorie.items()
    ]
    textes = [ligne["texte"] for ligne in enregistrements]
    categories = [ligne["categorie"] for ligne in enregistrements]
    groupes = [normaliser_formulation(texte) for texte in textes]
    classes = sorted(set(categories))

    formulations_classe = {
        categorie: {
            normaliser_formulation(ligne["texte"])
            for ligne in nouveau_jeu
            if ligne["categorie"] == categorie
        }
        for categorie in sorted(CATEGORIES_CLASSE)
    }

    print("Analyse de donnees_classe.csv :")
    print(f" - Lignes lues : {len(lignes_classe)}")
    print(f" - Textes distincts exacts : {len(nouveau_jeu)}")
    print(
        " - Formulations après retrait des communes et des formules finales : "
        f"{len({normaliser_formulation(ligne['texte']) for ligne in nouveau_jeu})}"
    )
    print(
        " - Formulations distinctes par catégorie : "
        + ", ".join(
            f"{categorie}={len(formulations_classe[categorie])}"
            for categorie in sorted(formulations_classe)
        )
    )
    print(
        " - Répartition : "
        + ", ".join(
            f"{categorie}={compte}"
            for categorie, compte in sorted(
                Counter(ligne["categorie"] for ligne in nouveau_jeu).items()
            )
        )
    )

    print("\nJeu historique :")
    print(f" - Exemples étiquetés chargés : {len(ancien_jeu)}")
    print(f" - Lignes sans catégorie exclues : {lignes_sans_categorie}")
    print(f" - Textes réparés depuis le mojibake CP1252/UTF-8 : {textes_repares}")
    print(
        " - Répartition après conversion : "
        + ", ".join(
            f"{categorie}={compte}"
            for categorie, compte in sorted(categories_anciennes.items())
        )
    )
    print(f" - Doublons exacts entre les deux jeux écartés : {doublons_combines}")
    print(f"\nExemples uniques utilisés pour l'évaluation et le modèle final : {len(textes)}")
    print(f"Formulations/gabarits de validation : {len(set(groupes))}")
    print("Classes :", ", ".join(classes))

    separateur = GroupShuffleSplit(n_splits=8, test_size=0.2, random_state=42)
    exactitudes = []
    f1_macros = []
    for tirage, (indices_train, indices_test) in enumerate(
        separateur.split(textes, categories, groups=groupes),
        start=1,
    ):
        modele = creer_modele()
        textes_train = [textes[index] for index in indices_train]
        categories_train = [categories[index] for index in indices_train]
        textes_test = [textes[index] for index in indices_test]
        categories_test = [categories[index] for index in indices_test]
        modele.fit(textes_train, categories_train)
        predictions = modele.predict(textes_test)
        exactitude = accuracy_score(categories_test, predictions)
        f1_macro = f1_score(
            categories_test,
            predictions,
            labels=classes,
            average="macro",
            zero_division=0,
        )
        exactitudes.append(exactitude)
        f1_macros.append(f1_macro)
        print(
            f"Tirage {tirage}/8 — exactitude : {exactitude:.3f} ; "
            f"F1 macro : {f1_macro:.3f} ; "
            f"formulations test : {len(set(groupes[i] for i in indices_test))}"
        )

    print(
        "\nMoyenne des 8 tirages — exactitude : "
        f"{statistics.mean(exactitudes):.3f} "
        f"(écart-type : {statistics.pstdev(exactitudes):.3f})"
    )
    print(
        "Moyenne des 8 tirages — F1 macro : "
        f"{statistics.mean(f1_macros):.3f} "
        f"(écart-type : {statistics.pstdev(f1_macros):.3f})"
    )

    modele_final = creer_modele()
    modele_final.fit(textes, categories)
    joblib.dump(modele_final, FICHIER_MODELE)
    print(f"\nModèle final entraîné sur {len(textes)} exemples et enregistré dans :")
    print(FICHIER_MODELE)

    essais = [
        "Un nid-de-poule profond menace les motos près du marché.",
        "Des ordures s'accumulent et les poubelles débordent dans la rue.",
        "Après la pluie, le caniveau bouché fait déborder l'eau chez les riverains.",
        "Les lampadaires sont éteints la nuit dans notre quartier.",
        "Une fuite d'eau énorme sur la route près de chez moi.",
        "Un chien errant a mordu un passant près de l'école.",
    ]
    print("\nPhrases d'essai écrites à la main :")
    for texte in essais:
        probabilites = modele_final.predict_proba([texte])[0]
        position = probabilites.argmax()
        print(
            f" - {texte} -> {modele_final.classes_[position]} "
            f"(confiance : {probabilites[position]:.2f})"
        )


if __name__ == "__main__":
    main()
