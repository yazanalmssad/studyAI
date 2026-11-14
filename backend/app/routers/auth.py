
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.database import get_db
from app.models.user import User
from app.schemas.user import UserCreate, UserResponse
# Funktionen für die Passwortprüfung und JWT-Erstellung.
from app.core.security import verify_password, create_access_token

# Schema für die Anmeldung.
from app.schemas.user import UserLogin

# Alle Endpunkte für Registrierung und Anmeldung.
router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED
)
def register_user(
    data: UserCreate,
    db: Session = Depends(get_db)
):
    """Registriert einen neuen Benutzer in PostgreSQL."""

    # E-Mail-Adresse vereinheitlichen.
    email = str(data.email).lower()

    # Prüfen, ob diese E-Mail-Adresse bereits registriert ist.
    existing_user = db.scalar(
        select(User).where(User.email == email)
    )

    if existing_user is not None:
        raise HTTPException(
            status_code=409,
            detail="Diese E-Mail-Adresse ist bereits registriert."
        )

    # Passwort sicher mit Argon2 hashen.
    # Das Klartextpasswort wird nicht in PostgreSQL gespeichert.
    hashed_password = hash_password(data.password)

    # Neuen Benutzer als SQLAlchemy-Objekt erstellen.
    user = User(
        email=email,
        password_hash=hashed_password
    )

    try:
        # Benutzer in der Datenbank speichern.
        db.add(user)
        db.commit()
        db.refresh(user)

    except IntegrityError:
        # Verhindert doppelte E-Mail-Adressen auch bei
        # gleichzeitig eintreffenden Registrierungen.
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Diese E-Mail-Adresse ist bereits registriert."
        )

    # FastAPI gibt nur die Felder aus UserResponse zurück.
    # Der Passwort-Hash bleibt im Backend.
    return user


@router.post("/login")
def login_user(
    data: UserLogin,
    db: Session = Depends(get_db)
):
    """Meldet einen Benutzer an und gibt einen JWT zurück."""

    # E-Mail-Adresse vereinheitlichen.
    email = str(data.email).lower()

    # Benutzer anhand seiner E-Mail-Adresse suchen.
    user = db.scalar(
        select(User).where(User.email == email)
    )

    # Prüfen, ob der Benutzer existiert.
    # Anschließend das eingegebene Passwort überprüfen.
    if user is None or not verify_password(
        data.password, user.password_hash
    ):
        raise HTTPException(
            status_code=401,
            detail="Ungültige E-Mail-Adresse oder Passwort",
            headers={"WWW-Authenticate": "Bearer"}
        )

    # Nach erfolgreicher Anmeldung einen JWT erstellen.
    token = create_access_token(user.id)

    # Token an das Frontend zurückgeben.
    return {
        "access_token": token,
        "token_type": "bearer"
    }

