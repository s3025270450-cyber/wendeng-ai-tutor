"""Private personal library and opt-in topic journal for the account service."""

from fastapi import APIRouter, HTTPException, UploadFile
from fastapi import Form as Multipart
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

import accounts
import extraction
import handouts
import hubdb
import reader
from hubdb import one, sql
from storage import DB, Branch, Handout, Lesson, Material, course_materials

router = APIRouter(prefix="/api/study")
LOCATOR = """
 document text NOT NULL,
 paper text REFERENCES handouts ON DELETE CASCADE,
 note text REFERENCES materials ON DELETE CASCADE,
 CHECK ((paper IS NOT NULL AND note IS NULL AND document=paper) OR
        (note IS NOT NULL AND paper IS NULL AND document=note))
"""
TABLES = {
    "study_images": """document text NOT NULL REFERENCES handouts ON DELETE CASCADE,
                    page integer NOT NULL CHECK (page BETWEEN 2 AND 80), original bytea NOT NULL,
                    PRIMARY KEY(workspace,document,page)""",
    "study_links": f"""lesson text REFERENCES lessons ON DELETE CASCADE,{LOCATOR},
                   PRIMARY KEY(workspace,lesson,document)""",
    "study_marks": f"""{LOCATOR}, part integer NOT NULL, page integer, revision integer NOT NULL,
                    plan text NOT NULL, updated timestamptz NOT NULL DEFAULT now(),
                    PRIMARY KEY(workspace,document,part)""",
    "study_consent": "enabled boolean NOT NULL, PRIMARY KEY(workspace)",
    "study_topics": """message text REFERENCES messages ON DELETE CASCADE,
                   branch text NOT NULL REFERENCES branches ON DELETE CASCADE,
                   label text NOT NULL DEFAULT '', PRIMARY KEY(workspace,message)""",
}


def install(db):
    # Additive extension. Keep the base version readable by the 0.5.5 rollback image.
    for name, columns in TABLES.items():
        if not sql(db, "SELECT to_regclass(:name)", name=name).scalar():
            sql(
                db,
                f"""CREATE TABLE {name} (
                workspace text NOT NULL DEFAULT current_setting('wendeng.space',true)
                REFERENCES spaces ON DELETE CASCADE, {columns})""",
            )
            sql(db, f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
            sql(db, f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
            sql(
                db,
                f"""CREATE POLICY isolated ON {name}
                USING (workspace=current_setting('wendeng.space',true))
                WITH CHECK (workspace=current_setting('wendeng.space',true))""",
            )
        if not sql(
            db,
            "SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE oid=to_regclass(:name)",
            name=name,
        ).scalar():
            raise RuntimeError("学习资料隔离未启用")


def private(account=False):
    if not accounts.personal() or (account and accounts.guest()):
        raise HTTPException(403, "请使用个人账号")


def document(db, key):
    row = db.get(Handout, key) or db.get(Material, key)
    if not row or getattr(row, "private", False):
        raise HTTPException(404, "资料不可用")
    return row


def references(doc):
    paper = isinstance(doc, Handout)
    return dict(k=doc.id, h=doc.id if paper else None, m=None if paper else doc.id)


def linked(db, key, lesson):
    return bool(
        sql(
            db, "SELECT 1 FROM study_links WHERE document=:k AND lesson=:l", k=key, l=lesson
        ).first()
    )


def files(db, lesson):
    rows = course_materials(db, lesson)
    ids = list(sql(db, "SELECT document FROM study_links WHERE lesson=:l", l=lesson).scalars())
    if ids:
        rows.extend(db.scalars(select(Material).where(Material.id.in_(ids))))
        rows.extend(
            db.scalars(select(Handout).where(Handout.id.in_(ids), Handout.private.is_(False)))
        )
    return rows


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Search(Form):
    q: str = Field(default="", max_length=100)
    offset: int = Field(default=0, ge=0, le=1000000)


@router.post("/library")
def library(b: Search):
    private()
    with DB() as db:
        # Filter first and return short snippets, never whole books or binary files.
        rows = sql(
            db,
            """WITH docs AS (
           SELECT id,title,lesson_id,created,'text' AS kind,content AS body,1 AS n FROM materials
           UNION ALL SELECT id,title,lesson_id,created,kind,
           CASE WHEN :q='' THEN '' ELSE (SELECT string_agg(p->>'text',E'\\n') FROM json_array_elements(pages) p) END,
           json_array_length(pages) FROM handouts WHERE NOT private
        ) SELECT d.*,l.title AS origin FROM docs d JOIN lessons l ON l.id=d.lesson_id
        WHERE :q='' OR position(lower(:q) in lower(d.title))>0 OR position(lower(:q) in lower(d.body))>0
        ORDER BY d.created DESC,d.id OFFSET :skip LIMIT 21""",
            q=b.q,
            skip=b.offset,
        ).mappings()
        items = []
        for row in rows:
            item = dict(row)
            item["snippet"] = reader.excerpt(item.pop("body") or "", b.q) if b.q else ""
            items.append(item)
        return {"items": items[:20], "more": len(items) > 20}


@router.put("/links/{lesson}/{key}")
def attach(lesson: str, key: str):
    private()
    with DB.begin() as db:
        doc = document(db, key)
        if not db.get(Lesson, lesson):
            raise HTTPException(404, "主题不存在")
        if doc.lesson_id != lesson:
            if sql(db, "SELECT count(*) FROM study_links WHERE lesson=:l", l=lesson).scalar() >= 20:
                raise HTTPException(409, "本主题已引用 20 份资料，请先移除部分引用")
            sql(
                db,
                """INSERT INTO study_links(lesson,document,paper,note) VALUES(:l,:k,:h,:m)
                ON CONFLICT DO NOTHING""",
                l=lesson,
                **references(doc),
            )
    return {"ok": True}


@router.delete("/links/{lesson}/{key}")
def detach(lesson: str, key: str):
    private()
    with DB.begin() as db:
        sql(db, "DELETE FROM study_links WHERE lesson=:l AND document=:k", l=lesson, k=key)
    return {"ok": True}


class Reading(Search):
    part: int = Field(default=1, ge=1, le=160000)
    page: int | None = Field(default=None, ge=1, le=80)


@router.post("/read/{key}")
def read(key: str, b: Reading):
    private()
    with DB() as db:
        doc = document(db, key)
        blocks = list(reader.pieces(doc))
        focus = next((p for p in blocks if p.page == b.page), None) if b.page else None
        focus = focus or blocks[min(b.part, len(blocks)) - 1]
        outlines = [{"part": p.part, "page": p.page, "title": p.heading} for p in blocks if p.start]
        hits = []
        if b.q:
            for p in blocks:
                if b.q.lower() in p.text.lower():
                    hits.append(dict(part=p.part, page=p.page, title=reader.excerpt(p.text, b.q)))
        mark = one(
            db,
            "SELECT plan,revision FROM study_marks WHERE document=:k AND part=:n",
            k=key,
            n=focus.part,
        )
        return dict(
            total=len(blocks),
            title=doc.title,
            origin=doc.lesson_id,
            kind=getattr(doc, "kind", "text"),
            page_count=len(getattr(doc, "pages", [])),
            revision=getattr(doc, "revision", 1),
            current=vars(focus),
            outline=outlines[:300],
            hits=hits[b.offset : b.offset + 20],
            matches=len(hits),
            mark=dict(mark) if mark else None,
        )


class Mark(Form):
    part: int = Field(ge=1, le=160000)
    revision: int = Field(ge=1)
    plan: str = Field(default="", max_length=180)


@router.put("/marks/{key}")
def mark(key: str, b: Mark):
    private()
    with DB.begin() as db:
        doc = document(db, key)
        p = next((p for p in reader.pieces(doc) if p.part == b.part), None)
        if not p or b.revision != getattr(doc, "revision", 1):
            raise HTTPException(409, "文字已变化，请重新定位")
        sql(
            db,
            """INSERT INTO study_marks(document,paper,note,part,page,revision,plan)
            VALUES(:k,:h,:m,:part,:page,:revision,:plan)
            ON CONFLICT(workspace,document,part) DO UPDATE SET plan=excluded.plan,
            revision=excluded.revision,page=excluded.page,updated=now()""",
            **references(doc),
            page=p.page,
            **b.model_dump(),
        )
    return {"ok": True}


@router.delete("/marks/{key}/{part}")
def unmark(key: str, part: int):
    private()
    with DB.begin() as db:
        sql(db, "DELETE FROM study_marks WHERE document=:k AND part=:part", k=key, part=part)
    return {"ok": True}


@router.get("/marks")
def marks():
    private()
    with DB() as db:
        return [
            dict(row)
            for row in sql(
                db,
                """SELECT m.document AS id,m.part,m.page,m.plan,m.updated,
          coalesce(h.title,n.title) AS title,coalesce(h.lesson_id,n.lesson_id) AS lesson_id,
          coalesce(h.revision,1)<>m.revision AS changed
          FROM study_marks m LEFT JOIN handouts h ON h.id=m.paper LEFT JOIN materials n ON n.id=m.note
          WHERE n.id IS NOT NULL OR NOT h.private ORDER BY m.updated DESC LIMIT 200""",
            ).mappings()
        ]


def enabled(db):
    return bool(sql(db, "SELECT enabled FROM study_consent").scalar())


def remember(db, branch, message):
    if not accounts.guest() and branch.write_memory and enabled(db):
        sql(
            db,
            """INSERT INTO study_topics(message,branch)
            SELECT :m,:b FROM study_consent WHERE enabled FOR SHARE ON CONFLICT DO NOTHING""",
            m=message.id,
            b=branch.id,
        )


class Consent(Form):
    enabled: bool


@router.put("/consent")
def consent(b: Consent):
    private(True)
    with DB.begin() as db:
        sql(
            db,
            """INSERT INTO study_consent(enabled) VALUES(:v)
             ON CONFLICT(workspace) DO UPDATE SET enabled=excluded.enabled""",
            v=b.enabled,
        )
    return {"ok": True}


@router.post("/topics")
def topics(b: Search):
    private(True)
    with DB() as db:
        rows = sql(
            db,
            """SELECT m.id,m.created,t.branch,m.lesson_id,l.title,
              left(m.content,240) AS question,t.label
            FROM study_topics t JOIN messages m ON m.id=t.message
            JOIN lessons l ON l.id=m.lesson_id JOIN branches b ON b.id=t.branch
            WHERE m.role='user' AND b.owner='lin' AND m.owner=b.owner AND m.lesson_id=b.lesson_id
            AND (:q='' OR position(lower(:q) in lower(concat_ws(' ',l.title,m.content,t.label)))>0)
            ORDER BY m.created DESC,m.id OFFSET :skip LIMIT 31""",
            q=b.q,
            skip=b.offset,
        ).mappings()
        items = [dict(r) for r in rows]
        return dict(enabled=enabled(db), items=items[:30], more=len(items) > 30)


class Label(Form):
    label: str = Field(max_length=80)


@router.put("/topics/{key}")
def rename(key: str, b: Label):
    private(True)
    with DB.begin() as db:
        if not sql(
            db, "UPDATE study_topics SET label=:v WHERE message=:m", m=key, v=b.label
        ).rowcount:
            raise HTTPException(404, "记录已移除")
    return {"ok": True}


@router.delete("/topics/{key}")
def forget(key: str):
    private(True)
    with DB.begin() as db:
        if key == "all":
            sql(db, "UPDATE study_consent SET enabled=false")
            sql(db, "DELETE FROM study_topics")
        else:
            sql(db, "DELETE FROM study_topics WHERE message=:m", m=key)
    return {"ok": True}


@router.get("/related/{branch}")
def related(branch: str):
    """Only topic labels/questions, never old answers or sibling chains. No model calls."""
    private(True)
    with DB() as db:
        b = db.get(Branch, branch)
        if not b or not b.read_memory or not enabled(db):
            return []
        rows = sql(
            db,
            """SELECT m.id,t.branch,m.lesson_id,m.created,coalesce(nullif(t.label,''),left(m.content,90)) AS topic
            FROM study_topics t JOIN messages m ON m.id=t.message
            JOIN branches b ON b.id=t.branch WHERE m.lesson_id=:l AND m.conversation<>:c
            AND m.owner='lin' AND m.role='user' AND b.read_memory AND b.write_memory
            ORDER BY m.created DESC LIMIT 60""",
            l=b.lesson_id,
            c=b.conversation,
        )
        return [dict(r) for r in rows.mappings()]


@router.post("/materials")
async def pictures(
    files: list[UploadFile],
    title: str = Multipart(min_length=1, max_length=120),
    lesson: str = Multipart(default=""),
    key: str = Multipart(default=""),
    revision: int = Multipart(default=0),
):
    """Keep page one in the original handout. Append raw images without copying older pages."""
    private()
    title = title.strip()
    if not title or "\x00" in title or bool(lesson) == bool(key) or not 1 <= len(files) <= 80:
        raise HTTPException(422, "请填写资料名称，选择 1 至 80 张图片")
    if key:
        extraction.ensure_idle(key)
    with DB() as db:
        if key:
            current = document(db, key)
            if getattr(current, "kind", "") not in ("photo", "album"):
                raise HTTPException(422, "仅图片资料支持补页")
            if current.revision != revision:
                raise HTTPException(409, "资料已更新，请重新打开")
        elif not db.get(Lesson, lesson):
            raise HTTPException(404, "主题不存在")
    mb = 2 if accounts.guest() else 8
    remaining = mb * 1024 * 1024
    images = []
    for f in files:
        data = await f.read(remaining + 1)
        remaining -= len(data)
        if remaining < 0:
            raise HTTPException(413, f"每批图片合计限 {mb} MB，请分批补充")
        name = f.filename or ""
        if not name.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            raise HTTPException(415, "合并或补充时只能选择 JPG、PNG、WebP 图片")
        await run_in_threadpool(handouts.ingest, name, data)
        images.append(data)
    if key:
        extraction.ensure_idle(key)
    with DB.begin() as db:
        if key:
            doc = db.get(Handout, key, with_for_update=True)
            if (
                not doc
                or doc.private
                or doc.kind not in ("photo", "album")
                or doc.revision != revision
            ):
                raise HTTPException(409, "资料已更新或删除，请重新打开")
            first = len(doc.pages) + 1
            if first + len(images) - 1 > 80:
                raise HTTPException(413, "单份资料最多 80 页，请另建一份")
            doc.pages = doc.pages + [{"text": "", "checked": False} for _ in images]
            doc.kind = "album"
            doc.title = title
            doc.revision += 1
        else:
            first = 1
            doc = Handout(
                lesson_id=lesson,
                title=title,
                private=False,
                kind="album" if len(images) > 1 else "photo",
                original=images[0],
                pages=[{"text": "", "checked": False} for _ in images],
            )
            db.add(doc)
        hubdb.meter("upload")
        db.flush()
        for n, image in enumerate(images, first):
            if n > 1:
                sql(
                    db,
                    "INSERT INTO study_images(document,page,original) VALUES(:key,:n,:image)",
                    key=doc.id,
                    n=n,
                    image=image,
                )
        return dict(id=doc.id, first=first, pages=len(doc.pages), revision=doc.revision)
