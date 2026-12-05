from sqlalchemy import ForeignKey, Index, Integer, JSON, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Flashcard(Base):
    """Eine geordnete Frage-Antwort-Karte innerhalb eines Lernkartensatzes."""

    __tablename__ = "flashcards"
    __table_args__ = (
        UniqueConstraint(
            "deck_id",
            "position",
            name="uq_flashcards_deck_position",
        ),
        Index("ix_flashcards_deck_position", "deck_id", "position"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    deck_id: Mapped[int] = mapped_column(
        ForeignKey("flashcard_decks.id", ondelete="CASCADE"),
        nullable=False,
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    pages: Mapped[list[int]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
