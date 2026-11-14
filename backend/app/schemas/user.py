
from pydantic import BaseModel, EmailStr, Field, ConfigDict


class UserCreate(BaseModel):
    """Daten, die bei der Registrierung eingegeben werden."""

    # Gültige E-Mail-Adresse des neuen Benutzers.
    email: EmailStr

    # Passwort mit mindestens 8 und maximal 128 Zeichen.
    password: str = Field(min_length=8, max_length=128)


class UserResponse(BaseModel):
    """Daten, die nach der Registrierung zurückgegeben werden."""

    # SQLAlchemy-Objekte direkt in API-Antworten umwandeln.
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr

    # password_hash wird bewusst nicht zurückgegeben.
class UserLogin(BaseModel):
    """Eingabedaten für die Benutzeranmeldung."""

    email: EmailStr
    password: str