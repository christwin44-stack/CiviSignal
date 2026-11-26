BEGIN;

UPDATE signalement AS s
SET categorie_ia = correspondance.nouveau_nom
FROM (
    VALUES
        ('Nid-de-poule / route dégradée', 'Voirie dégradée'),
        ('Dépôt sauvage d''ordures', 'Insalubrité et déchets'),
        ('Caniveau bouché / eaux stagnantes', 'Inondation et caniveaux bouchés')
) AS correspondance(ancien_nom, nouveau_nom)
WHERE s.categorie_ia = correspondance.ancien_nom;

DO $$
DECLARE
    correspondance RECORD;
    ancienne_id INTEGER;
    nouvelle_id INTEGER;
BEGIN
    FOR correspondance IN
        SELECT *
        FROM (
            VALUES
                ('Nid-de-poule / route dégradée', 'Voirie dégradée', 'nid_de_poule', 'voirie'),
                ('Dépôt sauvage d''ordures', 'Insalubrité et déchets', 'depot_sauvage', 'insalubrite'),
                ('Caniveau bouché / eaux stagnantes', 'Inondation et caniveaux bouchés', 'caniveau_bouche', 'inondation'),
                ('Éclairage public défaillant', 'Éclairage public défaillant', 'eclairage', 'eclairage'),
                ('Autre', 'Autre', 'autre', 'autre')
        ) AS mapping(ancien_nom, nouveau_nom, ancien_code, nouveau_code)
    LOOP
        SELECT id_categorie
        INTO ancienne_id
        FROM categorie
        WHERE nom_categorie = correspondance.ancien_nom;

        SELECT id_categorie
        INTO nouvelle_id
        FROM categorie
        WHERE nom_categorie = correspondance.nouveau_nom;

        IF ancienne_id IS NOT NULL AND ancienne_id = nouvelle_id THEN
            UPDATE categorie
            SET code_ia = correspondance.nouveau_code
            WHERE id_categorie = ancienne_id;
        ELSIF ancienne_id IS NOT NULL AND nouvelle_id IS NULL THEN
            UPDATE categorie
            SET nom_categorie = correspondance.nouveau_nom,
                code_ia = correspondance.nouveau_code
            WHERE id_categorie = ancienne_id;
        ELSIF ancienne_id IS NOT NULL AND nouvelle_id IS NOT NULL THEN
            UPDATE signalement
            SET id_categorie = nouvelle_id
            WHERE id_categorie = ancienne_id;

            UPDATE categorie
            SET code_ia = NULL
            WHERE id_categorie = ancienne_id;

            DELETE FROM categorie
            WHERE id_categorie = ancienne_id;

            UPDATE categorie
            SET code_ia = correspondance.nouveau_code
            WHERE id_categorie = nouvelle_id;
        ELSIF nouvelle_id IS NOT NULL THEN
            UPDATE categorie
            SET code_ia = correspondance.nouveau_code
            WHERE id_categorie = nouvelle_id;
        END IF;
    END LOOP;
END
$$;

COMMIT;
