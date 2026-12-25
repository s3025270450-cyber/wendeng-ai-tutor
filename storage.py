"""Durable classroom, conversation tree and explicitly saved preferences."""

import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import JSON, Boolean, ForeignKey, String, Text, create_engine, event, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker
from sqlalchemy.pool import NullPool

import trial

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)
URL = os.getenv("WENDENG_DATABASE_URL") or f"sqlite:///{(DATA / 'wendeng.db').as_posix()}"
engine = create_engine(
    URL,
    pool_pre_ping=True,
    **(
        {"pool_size": 5, "max_overflow": 3, "pool_timeout": 5, "hide_parameters": True}
        if URL.startswith("postgresql")
        else {}
    ),
)
if engine.dialect.name == "sqlite":

    @event.listens_for(engine, "connect")
    def sqlite_setup(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=5000")
        connection.execute("PRAGMA journal_mode=WAL")


class ClassroomSessions(sessionmaker):
    def __call__(self, **kwargs):
        room = trial.guest.get()
        if room is not None:
            kwargs["bind"] = room.engine
        return super().__call__(**kwargs)


DB = ClassroomSessions(engine, expire_on_commit=False)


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

    drafts: Mapped["RecognitionDrafts | None"] = relationship(
        cascade="all, delete-orphan", single_parent=True
    )

    @property
    def review_pages(self):
        # Old versions return Handout.pages verbatim. Keep unapproved content separate.
        drafts = self.drafts.items if self.drafts else {}
        return [
            {**p, "draft": drafts[str(n)]} if str(n) in drafts and not p["checked"] else p
            for n, p in enumerate(self.pages, 1)
        ]

    def as_dict(self, *, teacher=False):
        return dict(
            id=self.id,
            title=self.title,
            private=self.private,
            kind=self.kind,
            pages=self.review_pages if teacher else self.pages,
            revision=self.revision,
            content="",
        )


class RecognitionDrafts(Base):
    __tablename__ = "recognition_drafts"
    handout_id: Mapped[str] = mapped_column(
        ForeignKey("handouts.id", ondelete="CASCADE"), primary_key=True
    )
    items: Mapped[dict] = mapped_column(JSON)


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


class GuestRoom:
    """An ephemeral SQLite database per invitation session, never the server volume."""

    def __init__(self):
        self.extractions = set()
        self.closed = False
        self.engine = create_engine(
            f"sqlite:///file:{uid()}?mode=memory&cache=shared&uri=true",
            poolclass=NullPool,
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(self.engine, "connect")
        def setup(conn, record):
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA max_page_count=2048")  # 8 MiB with default SQLite pages

        # Keep the named memory DB alive between independent requests.
        self.anchor = self.engine.connect()
        try:
            initialize(self.engine)
        except Exception:
            self.close()
            raise

    def close(self):
        self.closed = True
        self.anchor.close()
        self.engine.dispose()


def initialize(target=None):
    from samples import EXAMPLES

    target = engine if target is None else target
    Base.metadata.create_all(target)
    with DB(bind=target) as db, db.begin():
        if db.scalar(select(Lesson.id).limit(1)):
            return
        for item in EXAMPLES:
            lesson = Lesson(**item["course"], teacher="陈老师")
            db.add(lesson)
            db.flush()
            db.add(Material(lesson_id=lesson.id, **item["source"]))
