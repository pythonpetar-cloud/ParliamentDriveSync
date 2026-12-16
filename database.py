"""SQLite record of what has already been copied to Google Drive."""
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import DateTime, ForeignKey, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

DB_PATH = Path(__file__).resolve().parent / "sync.db"


class Base(DeclarativeBase):
    pass


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str]


# The primary keys below are the portal's own ids, so renumbered or renamed
# items are still recognised.

class Assembly(Base):
    __tablename__ = "assemblies"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    name: Mapped[str]
    drive_folder_id: Mapped[str | None]


class AgendaItem(Base):
    __tablename__ = "agenda_items"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    assembly_id: Mapped[int] = mapped_column(ForeignKey("assemblies.id"))
    number: Mapped[int]
    title: Mapped[str]
    drive_folder_id: Mapped[str | None]
    title_file_id: Mapped[str | None]


class Document(Base):
    __tablename__ = "documents"
    agenda_item_id: Mapped[int] = mapped_column(
        ForeignKey("agenda_items.id"), primary_key=True)
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    filename: Mapped[str]
    fingerprint: Mapped[str]  # changes when the portal's file is replaced
    drive_file_id: Mapped[str]
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc))


class PendingChange(Base):
    """An uploaded change that has not been emailed yet."""
    __tablename__ = "pending_changes"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str]
    assembly: Mapped[str]
    item: Mapped[str]
    folder_id: Mapped[str]
    filename: Mapped[str | None]


def open_db(url: str = f"sqlite:///{DB_PATH}") -> Session:
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    return Session(engine)
