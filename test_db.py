from database import engine

with engine.connect() as connexion:
    print("Connexion réussie")