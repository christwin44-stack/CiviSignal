from database import engine, Base
import models
from migrer_categories_ia import migrer as migrer_categories_ia

Base.metadata.create_all(bind=engine)
migrer_categories_ia()
print("Tables créées")