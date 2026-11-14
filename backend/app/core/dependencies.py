
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import verify_access_token
from app.database import get_db
from app.models.user import User


# Liest den Bearer-Token aus dem Authorization-Header.
# auto_error=False ermöglicht eine einheitliche 401-Fehlermeldung.
bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme)
    ],
    db: Annotated[Session, Depends(get_db)]
) -> User:
    """
    Ermittelt den angemeldeten Benutzer anhand seines JWT.

    Wird später als Abhängigkeit für geschützte
    REST-Endpunkte verwendet.
    """

    # Prüfen, ob ein Bearer-Token übergeben wurde.
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Anmeldung erforderlich",
            headers={"WWW-Authenticate": "Bearer"}
        )

    # Signatur und Gültigkeit des JWT überprüfen.
    user_id = verify_access_token(credentials.credentials)

    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Ungültiger oder abgelaufener Token",
            headers={"WWW-Authenticate": "Bearer"}
        )

    # Zugehörigen Benutzer aus PostgreSQL laden.
    user = db.get(User, user_id)

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Benutzer nicht gefunden",
            headers={"WWW-Authenticate": "Bearer"}
        )

    # Den authentifizierten Benutzer zurückgeben.
    return user
