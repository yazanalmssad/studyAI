
import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

# Zugangsdaten aus backend/.env laden
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL fehlt in der .env-Datei")

# Verbindung zur PostgreSQL-Datenbank
engine = create_engine(DATABASE_URL, pool_pre_ping=True)

# Datenbank-Sessions für spätere API-Anfragen
SessionLocal = sessionmaker(bind=engine, autoflush=False)


# Basisklasse für unsere Datenbankmodelle
class Base(DeclarativeBase):
    pass


# Datenbank-Session bereitstellen
def get_db():
    with SessionLocal() as db:
        yield db
