import joblib
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.pipeline import Pipeline

donnees = pd.read_csv("ia/donnees_signalements.csv")
textes = donnees["description"]
categories = donnees["categorie"]

print("Nombre d'exemples :", len(donnees))
print(categories.value_counts())

modele = Pipeline([
    ("vecteur", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5),
                                sublinear_tf=True, strip_accents="unicode")),
    ("classifieur", LogisticRegression(C=10, max_iter=1000, class_weight="balanced")),
])

textes_train, textes_test, cat_train, cat_test = train_test_split(
    textes, categories, test_size=0.2, stratify=categories, random_state=42
)

validation = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
scores = cross_val_score(modele, textes_train, cat_train, cv=validation, scoring="f1_macro")
print("\nValidation croisée (5 plis), F1 moyen : %.3f (+/- %.3f)" % (scores.mean(), scores.std()))

modele.fit(textes_train, cat_train)
predictions = modele.predict(textes_test)
print("\nRésultats sur le jeu de test :")
print(classification_report(cat_test, predictions))
print("Matrice de confusion :")
print(confusion_matrix(cat_test, predictions, labels=modele.classes_))
print("Ordre des classes :", list(modele.classes_))

modele.fit(textes, categories)
joblib.dump(modele, "ia/modele_categorie.joblib")
print("\nModèle enregistré dans ia/modele_categorie.joblib")

essais = [
    "Le trou devant chez moi est devenu un vrai danger pour les motos",
    "Les ordures s'accumulent derriere le marche",
    "L'eau coule dans la rue et le caniveau est plein",
    "Il fait noir ici, aucune lumiere depuis lundi",
    "Un chien errant mord les passants",
]
print("\nEssais à la main :")
for texte in essais:
    probas = modele.predict_proba([texte])[0]
    i = probas.argmax()
    print(" -", texte, "->", modele.classes_[i], "(%.2f)" % probas[i])