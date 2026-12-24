"""Durable classroom, conversation tree and explicitly saved preferences."""

import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import JSON, Boolean, ForeignKey, String, Text, create_engine, event, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)
URL = os.getenv("WENDENG_DATABASE_URL") or f"sqlite:///{(DATA / 'wendeng.db').as_posix()}"
engine = create_engine(URL, pool_pre_ping=True)
if engine.dialect.name == "sqlite":

    @event.listens_for(engine, "connect")
    def sqlite_setup(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=5000")
        connection.execute("PRAGMA journal_mode=WAL")


DB = sessionmaker(engine, expire_on_commit=False)


def uid():
    return uuid4().hex


def now():
    return datetime.now(UTC).isoformat()


class Base(DeclarativeBase):
    pass


class Entity(Base):
    __abstract__ = True
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=uid)
    created: Mapped[str] = mapped_column(default=now)

    def as_dict(self):
        return {c.name: getattr(self, c.name) for c in self.__table__.columns}


class Lesson(Entity):
    __tablename__ = "lessons"
    title: Mapped[str]
    subject: Mapped[str]
    teacher: Mapped[str]
    day: Mapped[str]
    theme: Mapped[str]
    topics: Mapped[str]
    prompts: Mapped[str]


class Material(Entity):
    __tablename__ = "materials"
    lesson_id: Mapped[str] = mapped_column(ForeignKey("lessons.id"), index=True)
    title: Mapped[str]
    content: Mapped[str] = mapped_column(Text)


class Handout(Entity):
    """Separate from legacy public materials so a rollback never publishes private files."""

    __tablename__ = "handouts"
    lesson_id: Mapped[str] = mapped_column(ForeignKey("lessons.id"), index=True)
    title: Mapped[str]
    private: Mapped[bool]
    kind: Mapped[str]
    original: Mapped[bytes] = mapped_column(deferred=True)
    pages: Mapped[list[dict]] = mapped_column(JSON)
    revision: Mapped[int] = mapped_column(default=1)

    def as_dict(self):
        return dict(
            id=self.id,
            title=self.title,
            private=self.private,
            kind=self.kind,
            pages=self.pages,
            revision=self.revision,
            content="",
        )


def course_materials(db, lesson_id, *, include_private=False):
    legacy = select(Material).where(Material.lesson_id == lesson_id)
    files = select(Handout).where(Handout.lesson_id == lesson_id)
    if not include_private:
        files = files.where(Handout.private.is_(False))
    return sorted([*db.scalars(legacy), *db.scalars(files)], key=lambda row: row.created)


class Branch(Entity):
    __tablename__ = "branches"
    owner: Mapped[str] = mapped_column(index=True)
    lesson_id: Mapped[str] = mapped_column(ForeignKey("lessons.id"))
    conversation: Mapped[str] = mapped_column(default=uid)
    title: Mapped[str]
    head: Mapped[str | None]
    forked_from: Mapped[str | None]
    parent_branch: Mapped[str | None]
    read_memory: Mapped[bool] = mapped_column(Boolean, default=True)
    write_memory: Mapped[bool] = mapped_column(Boolean, default=True)
    updated: Mapped[str] = mapped_column(default=now)


class Message(Entity):
    __tablename__ = "messages"
    owner: Mapped[str] = mapped_column(index=True)
    lesson_id: Mapped[str] = mapped_column(ForeignKey("lessons.id"), index=True)
    conversation: Mapped[str] = mapped_column(index=True)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("messages.id"))
    role: Mapped[str]
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(default="done")
    engine: Mapped[str] = mapped_column(default="")
    sources: Mapped[str] = mapped_column(default="")
    topic: Mapped[str] = mapped_column(default="")
    vote: Mapped[int] = mapped_column(default=0)
    shared: Mapped[bool] = mapped_column(default=False)
    note: Mapped[str] = mapped_column(Text, default="")

    references: Mapped["PageReferences | None"] = relationship(lazy="joined")

    def as_dict(self):
        data = super().as_dict()
        if self.references:
            data["citations"] = self.references.items
        return data


class PageReferences(Base):
    __tablename__ = "page_references"
    message_id: Mapped[str] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True
    )
    items: Mapped[list[dict]] = mapped_column(JSON)


class TeachingRecord(Base):
    """Server-only diagnostic summary. Never join it into the student or teacher payload."""

    __tablename__ = "teaching_records"
    message_id: Mapped[str] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True
    )
    summary: Mapped[str] = mapped_column(Text)
    clarification: Mapped[bool] = mapped_column(Boolean, default=False)


class SceneExtension(Base):
    """Optional player fields, kept out of the strict 0.3 scene format."""

    __tablename__ = "scene_extensions"
    demo_id: Mapped[str] = mapped_column(
        ForeignKey("demonstrations.id", ondelete="CASCADE"), primary_key=True
    )
    fields: Mapped[str] = mapped_column(Text)


class Demonstration(Entity):
    __tablename__ = "demonstrations"
    lesson_id: Mapped[str] = mapped_column(ForeignKey("lessons.id"), index=True)
    message_id: Mapped[str | None] = mapped_column(ForeignKey("messages.id"), unique=True)
    scene: Mapped[str] = mapped_column(Text)
    engine: Mapped[str]
    version: Mapped[str]
    extension: Mapped[SceneExtension | None] = relationship(
        lazy="joined", cascade="all, delete-orphan"
    )


class Preference(Entity):
    __tablename__ = "preferences"
    owner: Mapped[str] = mapped_column(index=True)
    scope: Mapped[str]
    value: Mapped[str]
    revision: Mapped[int] = mapped_column(default=1)
    updated: Mapped[str] = mapped_column(default=now)
    source: Mapped[str | None]


# A single, synthetic classroom on localhost. No login or production identity claims.
PEOPLE = {
    "lin": {"name": "林小满", "role": "student", "initial": "林"},
    "xu": {"name": "许嘉禾", "role": "student", "initial": "许"},
    "teacher": {"name": "陈老师", "role": "teacher", "initial": "陈"},
}


def path(db, branch):
    """Fetch once, then walk only the selected leaf's ancestors in memory."""
    rows = db.scalars(
        select(Message).where(
            Message.owner == branch.owner,
            Message.lesson_id == branch.lesson_id,
            Message.conversation == branch.conversation,
        )
    )
    index = {row.id: row for row in rows}
    current, result = branch.head, []
    while current:
        msg = index.pop(current)  # also rejects cycles or an invalid foreign head
        result.append(msg)
        current = msg.parent_id
    return result[::-1]


def initialize():
    from samples import EXAMPLES

    Base.metadata.create_all(engine)
    with DB.begin() as db:
        if db.scalar(select(Lesson.id).limit(1)):
            return
        for item in EXAMPLES:
            lesson = Lesson(**item["course"], teacher="陈老师")
            db.add(lesson)
            db.flush()
            db.add(Material(lesson_id=lesson.id, **item["source"]))
