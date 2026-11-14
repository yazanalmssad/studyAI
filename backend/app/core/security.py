
from pwdlib import PasswordHash
import os
from datetime import datetime, timedelta, timezone

import jwt
from dotenv import load_dotenv
from jwt.exceptions import InvalidTokenError

# Argon2 als sicheres Verfahren zum Hashen von Passwörtern verwenden.
password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    """
    Erstellt einen sicheren Passwort-Hash für die Datenbank.

    Das ursprüngliche Passwort wird nicht gespeichert.
    """
    return password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    """
    Überprüft, ob ein eingegebenes Passwort
    mit dem gespeicherten Passwort-Hash übereinstimmt.

    Gibt True bei Übereinstimmung zurück, sonst False.
    """
    return password_hash.verify(password, hashed_password)


# Umgebungsvariablen aus backend/.env laden.
load_dotenv()

# Geheimer Schlüssel zum Signieren und Prüfen von JWTs.
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY")

if not JWT_SECRET_KEY:
    raise RuntimeError("JWT_SECRET_KEY fehlt in der .env-Datei")

# Signaturalgorithmus und Gültigkeitsdauer festlegen.
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30


def create_access_token(user_id: int) -> str:
    """
    Erstellt einen signierten Login-Token für einen Benutzer.
    Der Token ist 30 Minuten gültig.
    """

    # Ablaufzeitpunkt des Tokens berechnen.
    expires_at = datetime.now(timezone.utc) + timedelta(
        minutes=ACCESS_TOKEN_EXPIRE_MINUTES
    )

    # Informationen, die im Token gespeichert werden.
    payload = {
        "sub": str(user_id),   # ID des angemeldeten Benutzers
        "exp": expires_at,     # Ablaufzeitpunkt
        "iat": datetime.now(timezone.utc),
    }

    # JWT mit unserem geheimen Schlüssel signieren.
    return jwt.encode(
        payload,
        JWT_SECRET_KEY,
        algorithm=JWT_ALGORITHM
    )


def verify_access_token(token: str) -> int | None:
    """
    Überprüft die Signatur und Gültigkeit eines JWTs.

    Gibt die Benutzer-ID zurück, wenn der Token gültig ist.
    Bei ungültigen oder abgelaufenen Tokens wird None zurückgegeben.
    """

    try:
        # Signatur und Ablaufzeitpunkt prüfen.
        payload = jwt.decode(
            token,
            JWT_SECRET_KEY,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "exp", "iat"]}
        )

        # Benutzer-ID aus dem Token auslesen.
        user_id = int(payload["sub"])

        if user_id <= 0:
            return None

        return user_id

    except (InvalidTokenError, ValueError, TypeError, KeyError):
        # Ungültige, manipulierte oder abgelaufene Tokens ablehnen.
        return None

