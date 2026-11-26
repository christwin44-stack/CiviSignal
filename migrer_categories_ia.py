from sqlalchemy import inspect, text

from categorisation import NOMS
from database import engine


def migrer():
    inspecteur = inspect(engine)
    if not inspecteur.has_table("categorie"):
        raise RuntimeError("La table categorie est absente. Crée d'abord les tables.")

    colonnes = {colonne["name"] for colonne in inspecteur.get_columns("categorie")}
    if "code_ia" not in colonnes:
        with engine.begin() as connexion:
            connexion.exec_driver_sql(
                "ALTER TABLE categorie ADD COLUMN code_ia VARCHAR(100)"
            )

    index_existant = next(
        (
            index
            for index in inspect(engine).get_indexes("categorie")
            if index["name"] == "uq_categorie_code_ia"
        ),
        None,
    )
    if index_existant and (
        not index_existant["unique"] or index_existant["column_names"] != ["code_ia"]
    ):
        raise RuntimeError(
            "L'index uq_categorie_code_ia existe avec une définition inattendue."
        )

    with engine.begin() as connexion:
        for code, nom in NOMS.items():
            existe = connexion.execute(
                text("SELECT id_categorie FROM categorie WHERE code_ia = :code"),
                {"code": code},
            ).first()
            if existe:
                continue

            par_nom = connexion.execute(
                text(
                    "SELECT id_categorie, code_ia FROM categorie "
                    "WHERE nom_categorie = :nom"
                ),
                {"nom": nom},
            ).first()
            if par_nom:
                if par_nom.code_ia is not None:
                    raise RuntimeError(
                        f"Le nom de catégorie {nom!r} est déjà associé à un autre code IA."
                    )
                connexion.execute(
                    text(
                        "UPDATE categorie SET code_ia = :code "
                        "WHERE id_categorie = :id"
                    ),
                    {"code": code, "id": par_nom.id_categorie},
                )
            else:
                connexion.execute(
                    text(
                        "INSERT INTO categorie (nom_categorie, code_ia) "
                        "VALUES (:nom, :code)"
                    ),
                    {"nom": nom, "code": code},
                )

        doublons = connexion.execute(
            text(
                "SELECT code_ia, COUNT(*) AS nombre FROM categorie "
                "WHERE code_ia IS NOT NULL GROUP BY code_ia HAVING COUNT(*) > 1"
            )
        ).all()
        if doublons:
            raise RuntimeError("Des codes IA de catégorie sont dupliqués.")
        if not index_existant:
            connexion.exec_driver_sql(
                "CREATE UNIQUE INDEX uq_categorie_code_ia ON categorie (code_ia)"
            )


if __name__ == "__main__":
    migrer()
    print("Migration des codes IA de catégories terminée.")
