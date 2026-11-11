import argparse
import hashlib
import sqlite3
from pathlib import Path

from sqlalchemy import (
    Column,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    String,
    Table,
    and_,
    create_engine,
    func,
    insert,
    inspect,
    select,
    text,
)

from database import BASE_DIR, engine as postgres_engine
from models import Base


MIGRATION_MAP = "sqlite_import_map"


def empreinte_fichier(path: Path) -> str:
    empreinte = hashlib.sha256()
    with path.open("rb") as fichier:
        for bloc in iter(lambda: fichier.read(1024 * 1024), b""):
            empreinte.update(bloc)
    return empreinte.hexdigest()


def correspondances_uniques(table, values, target):
    candidats = {}
    contraintes = [
        contrainte
        for contrainte in table.constraints
        if contrainte.__class__.__name__ == "UniqueConstraint"
    ]

    for contrainte in contraintes:
        colonnes = list(contrainte.columns)
        valeurs = [values[colonne.name] for colonne in colonnes]
        if any(valeur is None for valeur in valeurs):
            continue

        conditions = [
            colonne == valeur
            for colonne, valeur in zip(colonnes, valeurs)
        ]
        correspondances = target.execute(
            select(table).where(and_(*conditions))
        ).mappings().all()
        for ligne in correspondances:
            candidats[ligne[next(iter(table.primary_key.columns)).name]] = dict(ligne)

    return candidats


def migrer(sqlite_path: Path) -> None:
    if not sqlite_path.is_file():
        raise FileNotFoundError(f"Base SQLite introuvable : {sqlite_path}")

    fingerprint = empreinte_fichier(sqlite_path)
    tables = Base.metadata.sorted_tables
    expected_tables = {table.name for table in tables}
    source_uri = sqlite_path.resolve().as_uri() + "?mode=ro"
    sqlite_engine = create_engine(
        "sqlite+pysqlite://",
        creator=lambda: sqlite3.connect(source_uri, uri=True),
    )
    migration_map = Table(
        MIGRATION_MAP,
        MetaData(),
        Column("source_hash", String(64), nullable=False),
        Column("table_name", String(100), nullable=False),
        Column("source_id", Integer, nullable=False),
        Column("target_id", Integer, nullable=False),
        PrimaryKeyConstraint("source_hash", "table_name", "source_id"),
    )

    try:
        source_tables = set(inspect(sqlite_engine).get_table_names())
        missing_tables = expected_tables - source_tables
        if missing_tables:
            raise RuntimeError(
                "La base SQLite ne contient pas toutes les tables attendues : "
                + ", ".join(sorted(missing_tables))
            )

        Base.metadata.create_all(bind=postgres_engine)
        migration_map.create(bind=postgres_engine, checkfirst=True)
        transferred = {table.name: 0 for table in tables}
        already_present = {table.name: 0 for table in tables}
        remapped = {table.name: 0 for table in tables}
        id_maps = {table.name: {} for table in tables}

        with sqlite_engine.connect() as source, postgres_engine.begin() as target:
            for table in tables:
                primary_keys = list(table.primary_key.columns)
                if len(primary_keys) != 1:
                    raise RuntimeError(
                        f"Clé primaire non prise en charge pour {table.name}."
                    )

                primary_key = primary_keys[0]
                source_rows = source.execute(select(table)).mappings().all()
                target_max = target.scalar(
                    select(func.max(primary_key)).select_from(table)
                )
                source_max = max(
                    (row[primary_key.name] for row in source_rows),
                    default=0,
                )
                next_id = max(target_max or 0, source_max or 0) + 1

                for source_row in source_rows:
                    values = dict(source_row)
                    source_id = values[primary_key.name]

                    for column in table.columns:
                        for foreign_key in column.foreign_keys:
                            parent_table = foreign_key.column.table.name
                            parent_id = values[column.name]
                            if parent_id is not None:
                                values[column.name] = id_maps[parent_table].get(
                                    parent_id, parent_id
                                )

                    recorded_id = target.execute(
                        select(migration_map.c.target_id).where(
                            migration_map.c.source_hash == fingerprint,
                            migration_map.c.table_name == table.name,
                            migration_map.c.source_id == source_id,
                        )
                    ).scalar_one_or_none()

                    if recorded_id is not None:
                        values[primary_key.name] = recorded_id
                        existing = target.execute(
                            select(table).where(primary_key == recorded_id)
                        ).mappings().one_or_none()
                        if existing is None or dict(existing) != values:
                            raise RuntimeError(
                                f"La ligne importée de {table.name} "
                                f"(ID source {source_id}) a été modifiée depuis "
                                "l'import précédent. Aucune donnée n'a été écrasée."
                            )
                        id_maps[table.name][source_id] = recorded_id
                        already_present[table.name] += 1
                        continue

                    unique_matches = correspondances_uniques(table, values, target)
                    if len(unique_matches) > 1:
                        raise RuntimeError(
                            f"Plusieurs lignes PostgreSQL correspondent à une "
                            f"contrainte unique de {table.name} "
                            f"(ID source {source_id}). Import annulé."
                        )
                    if unique_matches:
                        matched_id, matched_row = next(iter(unique_matches.items()))
                        comparable_values = {
                            key: value
                            for key, value in values.items()
                            if key != primary_key.name
                        }
                        comparable_row = {
                            key: value
                            for key, value in matched_row.items()
                            if key != primary_key.name
                        }
                        if comparable_row != comparable_values:
                            raise RuntimeError(
                                f"Conflit de contrainte unique dans {table.name} "
                                f"(ID source {source_id}). Aucune ligne n'a été modifiée."
                            )
                        id_maps[table.name][source_id] = matched_id
                        target.execute(
                            insert(migration_map).values(
                                source_hash=fingerprint,
                                table_name=table.name,
                                source_id=source_id,
                                target_id=matched_id,
                            )
                        )
                        already_present[table.name] += 1
                        continue

                    existing = target.execute(
                        select(table).where(primary_key == source_id)
                    ).mappings().one_or_none()
                    if existing is not None and dict(existing) == values:
                        target_id = source_id
                        already_present[table.name] += 1
                    elif existing is not None:
                        target_id = next_id
                        next_id += 1
                        remapped[table.name] += 1
                        values[primary_key.name] = target_id
                        target.execute(insert(table).values(**values))
                        transferred[table.name] += 1
                    else:
                        target_id = source_id
                        target.execute(insert(table).values(**values))
                        transferred[table.name] += 1

                    id_maps[table.name][source_id] = target_id
                    target.execute(
                        insert(migration_map).values(
                            source_hash=fingerprint,
                            table_name=table.name,
                            source_id=source_id,
                            target_id=target_id,
                        )
                    )

            for table in tables:
                primary_key = next(iter(table.primary_key.columns))
                if not primary_key.autoincrement:
                    continue
                max_id = target.scalar(select(func.max(primary_key)).select_from(table))
                if max_id is None:
                    continue
                sequence_name = target.scalar(
                    select(func.pg_get_serial_sequence(table.name, primary_key.name))
                )
                if sequence_name:
                    last_value = target.scalar(
                        text(
                            "SELECT pg_sequence_last_value("
                            "CAST(:sequence_name AS regclass))"
                        ),
                        {"sequence_name": sequence_name},
                    )
                    if last_value is None or max_id > last_value:
                        target.execute(
                            text(
                                "SELECT setval("
                                "CAST(:sequence_name AS regclass), :value, true)"
                            ),
                            {"sequence_name": sequence_name, "value": max_id},
                        )

        print("Import terminé.")
        for table in tables:
            print(
                f"{table.name}: {transferred[table.name]} ajoutée(s), "
                f"{already_present[table.name]} déjà présentes, "
                f"{remapped[table.name]} ID réattribué(s)"
            )
        print(f"Base SQLite conservée sans modification : {sqlite_path}")
    finally:
        sqlite_engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=(
            "Copie les données SQLite vers PostgreSQL sans écraser les lignes "
            "existantes ; les ID en collision sont réattribués."
        )
    )
    parser.add_argument(
        "--sqlite",
        type=Path,
        default=BASE_DIR / "signalement.db",
        help="Chemin de la base SQLite source (par défaut : signalement.db).",
    )
    arguments = parser.parse_args()
    migrer(arguments.sqlite)
