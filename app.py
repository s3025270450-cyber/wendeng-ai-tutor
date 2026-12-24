"""Local trial with three synthetic profiles. No real school accounts."""

import json
import os
import secrets
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from starlette.concurrency import run_in_threadpool
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

import agent
import diagnostics
import handouts
import lesson_flow
import llm
import pedagogy
import scenes
import studio
import trial
from storage import (
    DB,
    PEOPLE,
    ROOT,
    Branch,
    Handout,
    Lesson,
    Material,
    Message,
    PageReferences,
    Preference,
    TeachingRecord,
    course_materials,
    initialize,
    now,
    path,
    uid,
)


@asynccontextmanager
async def lifespan(app):
    initialize()
    yield


app = FastAPI(title="问灯", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
if trial.active:
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=[trial.active.host.split(":")[0]]
    if trial.active
    else ["127.0.0.1", "localhost", "testserver"],
)


@app.middleware("http")
async def same_origin(request: Request, call_next):
    if trial.active:
        if time.monotonic() >= trial.active.end:
            return JSONResponse({"detail": "本次体验已结束"}, 403)
        if request.headers.get("host") != trial.active.host:
            return JSONResponse({"detail": "地址无效"}, 400)
        if request.method not in ("GET", "HEAD"):
            if request.headers.get("origin") != "https://" + trial.active.host:
                return JSONResponse({"detail": "仅支持同源访问"}, 403)
            length = request.headers.get(
                "content-length", "" if request.headers.get("transfer-encoding") else "0"
            )
            size = 9 * 1024 * 1024 if request.url.path.endswith("/materials") else 360000
            if not length.isdigit() or len(length) > 10 or int(length) > size:
                return JSONResponse({"detail": "请求体大小异常"}, 413)
    elif request.method not in ("GET", "HEAD"):
        origin = request.headers.get("origin")
        if origin and origin != f"{request.url.scheme}://{request.url.netloc}":
            return JSONResponse({"detail": "仅支持同源访问"}, 403)
    result = await call_next(request)
    if request.url.path.startswith("/api"):
        result.headers["Cache-Control"] = "no-store"
    result.headers["Referrer-Policy"] = "no-referrer"
    result.headers["X-Robots-Tag"] = "noindex, nofollow"
    result.headers["Content-Security-Policy"] = (
        "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
        "img-src 'self' data:; font-src 'self' data:; style-src 'self' 'unsafe-inline'"
    )
    result.headers["X-Content-Type-Options"] = "nosniff"
    return result


def require(ok, detail="记录不存在", status=404):
    if not ok:
        raise HTTPException(status, detail)


@app.middleware("http")
async def private_api(request: Request, call_next):
    if (
        trial.active
        and request.url.path.startswith("/api/")
        and request.url.path != "/api/enter"
        and not request.session.get("admitted")
    ):
        return JSONResponse({"detail": "请输入体验码"}, 401, headers={"Cache-Control": "no-store"})
    return await call_next(request)


app.add_middleware(
    SessionMiddleware,
    secret_key=secrets.token_hex(32),
    session_cookie="__Host-wendeng" if trial.active else "wendeng_demo",
    https_only=bool(trial.active),
    max_age=int(getattr(trial.active, "lifetime", 7200)) if trial.active else 1209600,
    same_site="strict",
)


def identity(request: Request):
    if trial.active and not request.session.get("admitted"):
        raise HTTPException(401, "请输入体验码")
    return request.session.get("person", "teacher" if trial.active else "lin")


def student(me=Depends(identity)):
    require(PEOPLE[me]["role"] == "student", "仅学生可操作", 403)
    return me


def teacher(me=Depends(identity)):
    require(me == "teacher", "仅教师可操作", 403)
    return me


def owned(db, kind, key, owner):
    item = db.get(kind, key)
    require(item and item.owner == owner)
    return item


def preferences(db, me):
    return list(
        db.scalars(
            select(Preference).where(Preference.owner == me).order_by(Preference.updated.desc())
        )
    )


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


app.include_router(studio.router(teacher))


class Entry(Input):
    code: str = Field(max_length=80)


@app.post("/api/enter")
async def enter(request: Request, body: Entry):
    require(
        trial.active and trial.active.login(body.code.upper()),
        "体验码无效或尝试过多，请稍后再试",
        403,
    )
    request.session.clear()
    request.session["admitted"] = True
    return {"ok": True}


@app.post("/api/leave")
def leave(request: Request):
    request.session.clear()
    return {"ok": True}


class LessonForm(Input):
    title: str = Field(min_length=1, max_length=80)
    subject: str = Field(min_length=1, max_length=15)
    day: date
    topics: list[str] = Field(default_factory=list, max_length=12)
    notes: str = Field(default="", max_length=80000)


class Fork(Input):
    message: str
    title: str = Field(min_length=1, max_length=50)


class Options(Input):
    title: str | None = Field(default=None, min_length=1, max_length=50)
    read_memory: bool | None = None
    write_memory: bool | None = None


class Memory(Input):
    scope: str = Field(min_length=1, max_length=15)
    value: str = Field(min_length=1, max_length=240)
    revision: int = 0
    branch: str | None = None
    source: str | None = None


class Ask(Input):
    intent: Literal["auto", "hint", "explain", "guided"] = "auto"
    demo_message: str | None = None
    text: str = Field(min_length=1, max_length=4000)
    head: str | None
    material: str | None = None
    material_page: int | None = Field(default=None, ge=1, le=80)


class Feedback(Input):
    vote: Literal[-1, 0, 1] | None = None
    shared: bool | None = None


class Note(Input):
    text: str = Field(max_length=1200)


def review_key():
    key = os.getenv("WENDENG_DIAGNOSTICS_KEY", "")
    return key if len(key) >= 32 and key.isascii() and key.isprintable() else ""


def developer(request: Request, me=Depends(student)):
    key = review_key()
    supplied = request.headers.get("X-Wendeng-Diagnostics", "")
    require(
        key and supplied.isascii() and secrets.compare_digest(key, supplied),
        "开发者授权无效或未开启",
        403,
    )
    return me


@app.get("/api/diagnostics")
def check_developer(me=Depends(developer)):
    return {"ok": True}


@app.get("/api/messages/{key}/decision")
def teaching_record(key: str, me=Depends(developer)):
    with DB() as db:
        owned(db, Message, key, me)
        record = db.get(TeachingRecord, key)
        require(record, "这条消息没有教学决策记录")
        return json.loads(record.summary)


@app.get("/api/home")
def home(me=Depends(identity)):
    with DB() as db:
        lessons = db.scalars(select(Lesson).order_by(Lesson.day.desc(), Lesson.created.desc()))
        key, model = llm.settings()
        return dict(
            me=me,
            people=PEOPLE,
            invited=bool(trial.active),
            review_available=bool(getattr(trial.active, "review_available", False)),
            version=pedagogy.VERSION,
            model=model if key else "本地演示",
            configured=bool(key),
            diagnostics_available=bool(review_key()) and PEOPLE[me]["role"] == "student",
            lessons=[r.as_dict() for r in lessons],
        )


@app.post("/api/demo/{person}")
def switch(person: str, request: Request, me=Depends(identity)):
    require(person in PEOPLE)
    request.session["person"] = person
    return {"ok": True}


@app.post("/api/lessons")
def create(body: LessonForm, me=Depends(teacher)):
    with DB.begin() as db:
        topics = [s[:20].replace("|", "") for s in body.topics if s]
        row = Lesson(
            title=body.title,
            subject=body.subject,
            teacher=PEOPLE[me]["name"],
            day=body.day.isoformat(),
            theme={"化学": "chem", "数学": "math", "物理": "physics"}.get(body.subject, "general"),
            topics="|".join(topics) or body.title,
            prompts="",
        )
        db.add(row)
        db.flush()
        if body.notes:
            db.add(
                Material(
                    lesson_id=row.id,
                    title=body.title + " · 课堂笔记",
                    content=body.notes,
                )
            )
        return row.as_dict()


@app.get("/api/lessons/{lesson}")
def detail(lesson: str, me=Depends(identity)):
    with DB() as db:
        require(db.get(Lesson, lesson))
        branches = db.scalars(
            select(Branch)
            .where(Branch.lesson_id == lesson, Branch.owner == me)
            .order_by(Branch.updated.desc())
        )
        return dict(
            materials=[
                m.as_dict() for m in course_materials(db, lesson, include_private=me == "teacher")
            ],
            branches=[b.as_dict() for b in branches],
        )


@app.post("/api/lessons/{lesson}/materials")
async def upload(
    lesson: str, file: UploadFile, private: bool | None = Form(None), me=Depends(teacher)
):
    with DB() as db:
        require(db.get(Lesson, lesson))
    data = await file.read(8 * 1024 * 1024 + 1)
    require(len(data) <= 8 * 1024 * 1024, "文件超过 8 MB", 413)
    title = Path(file.filename or "资料.txt").name.replace("\x00", "")[:120]
    kind, pages = await run_in_threadpool(handouts.ingest, title, data)
    # Preserve legacy TXT/MD uploads. Raw page images require explicit sharing.
    if private is None:
        private = kind != "text"
    with DB.begin() as db:
        if kind == "text" and not private:
            row = Material(lesson_id=lesson, title=title, content=pages[0]["text"])
        else:
            row = Handout(
                lesson_id=lesson,
                title=title,
                kind=kind,
                pages=pages,
                private=private,
                original=data,
            )
        db.add(row)
        db.flush()
        return row.as_dict()


def page_record(db, key, number, me, lesson=None):
    doc = db.get(Handout, key)
    require(
        doc
        and (not doc.private or me == "teacher")
        and (lesson is None or doc.lesson_id == lesson)
        and doc.kind != "text"
        and 1 <= number <= len(doc.pages),
        "找不到指定原页",
    )
    return doc


def page_bytes(key, number, me, branch=None):
    with DB() as db:
        lesson = owned(db, Branch, branch, me).lesson_id if branch else None
        doc = page_record(db, key, number, me, lesson)
        kind, data = doc.kind, doc.original
    return handouts.render(kind, data, number)


@app.get("/api/materials/{key}/pages/{number}")
def preview_page(key: str, number: int, me=Depends(identity)):
    return Response(page_bytes(key, number, me), media_type="image/jpeg")


@app.post("/api/materials/{key}/pages/{number}/recognize")
async def recognize_page(key: str, number: int, me=Depends(teacher)):
    data = await run_in_threadpool(page_bytes, key, number, me)
    return {"text": await handouts.recognize(data)}


class PageEdit(Input):
    text: str = Field(min_length=1, max_length=handouts.MAX_CHARS)
    revision: int = Field(ge=1)


@app.put("/api/materials/{key}/pages/{number}")
def save_page(key: str, number: int, body: PageEdit, me=Depends(teacher)):
    with DB.begin() as db:
        doc = page_record(db, key, number, me)
        pages = list(doc.pages)
        require("\x00" not in body.text, "文字包含无效字符", 422)
        pages[number - 1] = {"text": body.text, "checked": True}
        handouts.check_size(pages)
        saved = db.execute(
            update(Handout)
            .where(Handout.id == key, Handout.revision == body.revision)
            .values(pages=pages, revision=body.revision + 1)
        )
        require(saved.rowcount == 1, "资料已被更新，请重新打开后再校对", 409)
        return doc.as_dict()


@app.post("/api/lessons/{lesson}/branches")
def new_conversation(lesson: str, me=Depends(student)):
    with DB.begin() as db:
        require(db.get(Lesson, lesson))
        row = Branch(owner=me, lesson_id=lesson, title="新会话")
        db.add(row)
        db.flush()
        return row.as_dict()


@app.get("/api/branches/{key}")
def route(key: str, me=Depends(student)):
    with DB() as db:
        branch = owned(db, Branch, key, me)
        return dict(
            branch=branch.as_dict(),
            messages=studio.attach(db, [m.as_dict() for m in path(db, branch)]),
        )


@app.patch("/api/branches/{key}")
def options(key: str, body: Options, me=Depends(student)):
    with DB.begin() as db:
        row = owned(db, Branch, key, me)
        for k, v in body.model_dump(exclude_none=True).items():
            setattr(row, k, v)
        return row.as_dict()


@app.post("/api/branches/{key}/fork")
def fork(key: str, body: Fork, me=Depends(student)):
    with DB.begin() as db:
        parent = owned(db, Branch, key, me)
        require(
            any(m.id == body.message for m in path(db, parent)),
            "请选择本分支上的消息",
            422,
        )
        row = Branch(
            owner=me,
            lesson_id=parent.lesson_id,
            conversation=parent.conversation,
            title=body.title,
            head=body.message,
            forked_from=body.message,
            parent_branch=key,
            read_memory=parent.read_memory,
            write_memory=parent.write_memory,
        )
        db.add(row)
        db.flush()
        return row.as_dict()


@app.get("/api/preferences")
def get_prefs(me=Depends(student)):
    with DB() as db:
        return [p.as_dict() for p in preferences(db, me)]


@app.post("/api/preferences")
def remember(body: Memory, me=Depends(student)):
    with DB.begin() as db:
        if body.branch:
            b = owned(db, Branch, body.branch, me)
            require(b.write_memory, "本分支已关闭记忆写入", 403)
            if body.source:
                require(any(m.id == body.source and m.role == "user" for m in path(db, b)))
        else:
            require(not body.source)
        existing = preferences(db, me)
        require(len(existing) < 10, "请先整理已有的 10 条记忆", 409)
        require(
            not any(p.scope == body.scope and p.value == body.value for p in existing),
            "这条记忆已经保存过了",
            409,
        )
        row = Preference(owner=me, scope=body.scope, value=body.value, source=body.source)
        db.add(row)
        db.flush()
        return row.as_dict()


@app.put("/api/preferences/{key}")
def revise(key: str, body: Memory, me=Depends(student)):
    with DB.begin() as db:
        owned(db, Preference, key, me)
        count = db.execute(
            update(Preference)
            .where(
                Preference.id == key,
                Preference.revision == body.revision,
                Preference.owner == me,
            )
            .values(
                revision=body.revision + 1,
                updated=now(),
                scope=body.scope,
                value=body.value,
            )
        ).rowcount
        require(count == 1, "记忆已在另一窗口更新，请重新打开", 409)
        return {"ok": True}


@app.delete("/api/preferences/{key}")
def forget(key: str, me=Depends(student)):
    with DB.begin() as db:
        db.delete(owned(db, Preference, key, me))
        return {"ok": True}


@app.patch("/api/messages/{key}")
def feedback(key: str, body: Feedback, me=Depends(student)):
    with DB.begin() as db:
        m = owned(db, Message, key, me)
        require(m.role == "assistant" and m.status == "done")
        if body.vote is not None:
            m.vote = body.vote
        if body.shared is not None:
            m.shared = body.shared
        return m.as_dict()


@app.get("/api/lessons/{lesson}/report")
def report(lesson: str, me=Depends(teacher)):
    with DB() as db:
        require(db.get(Lesson, lesson))
        rows = list(
            db.scalars(
                select(Message).where(Message.lesson_id == lesson).order_by(Message.created.desc())
            )
        )
        questions = {m.id: m for m in rows if m.role == "user"}
        groups = defaultdict(set)
        for q in questions.values():
            groups[q.topic].add(q.owner)
        replies = [
            dict(
                id=m.id,
                question=questions[m.parent_id].content,
                answer=m.content,
                topic=questions[m.parent_id].topic,
                note=m.note,
                engine=m.engine,
            )
            for m in rows
            if m.shared and m.role == "assistant" and m.parent_id in questions
        ]
        return dict(
            questions=len(questions),
            students=len({q.owner for q in questions.values()}),
            topics=sorted(
                [dict(name=t, count=len(ids)) for t, ids in groups.items()],
                key=lambda d: -d["count"],
            ),
            shared=studio.attach(db, replies),
        )


@app.put("/api/messages/{key}/note")
def review(key: str, body: Note, me=Depends(teacher)):
    with DB.begin() as db:
        msg = db.get(Message, key)
        require(msg and msg.role == "assistant" and msg.shared, "学生未分享或已撤回")
        msg.note = body.text
        return {"ok": True}


def sse(kind, **data):
    return "data: " + json.dumps(dict(type=kind, **data), ensure_ascii=False) + "\n\n"


def append(db, branch, **fields):
    """Optimistic head comparison prevents overwriting another window's messages."""
    result = Message(
        id=uid(),
        parent_id=branch.head,
        lesson_id=branch.lesson_id,
        conversation=branch.conversation,
        owner=branch.owner,
        **fields,
    )
    db.add(result)
    db.flush()
    applied = db.execute(
        update(Branch)
        .where(Branch.id == branch.id, Branch.head == result.parent_id)
        .values(head=result.id, updated=now())
    ).rowcount
    require(applied == 1, "当前对话已更新，请刷新后再发送", 409)
    return result


@app.post("/api/branches/{key}/chat")
async def chat(key: str, body: Ask, me=Depends(student)):
    image = None
    if body.material_page:
        require(body.material, "请选择资料", 422)
        data = await run_in_threadpool(page_bytes, body.material, body.material_page, me, key)
        require(llm.settings()[0], "原页提问需要配置 DeepSeek，可改用已校对的资料文字", 409)
        image = handouts.image_block(data)
    with DB.begin() as db:
        b = owned(db, Branch, key, me)
        require(b.head == body.head, "对话已更新，请刷新后再发送", 409)
        course = db.get(Lesson, b.lesson_id)
        files = course_materials(db, course.id)
        require(
            not body.material or any(m.id == body.material for m in files),
            "找不到所选资料",
        )
        if not b.head and b.title == "新会话":
            b.title = body.text.replace("\n", " ")[:24]
        q = append(
            db,
            b,
            role="user",
            content=body.text,
            topic=agent.classify(course, body.text),
        )
        history = path(db, b)
        clarifications = set(
            db.scalars(
                select(TeachingRecord.message_id)
                .join(Message, Message.id == TeachingRecord.message_id)
                .where(
                    Message.conversation == b.conversation,
                    Message.owner == me,
                    TeachingRecord.clarification.is_(True),
                )
            )
        )
        focus = lesson_flow.track(history, course.title, clarifications)
        run = diagnostics.Run(focus.unresolved)
        run.outcome.update(version=pedagogy.VERSION, intent=body.intent)
        candidates = (
            [m.id for m in history if m.role == "assistant" and m.id == body.demo_message]
            if body.demo_message
            else [m.id for m in history[focus.start :][-7:] if m.role == "assistant"]
        )
        by_id = studio.scene_map(db, candidates)
        if body.demo_message:
            require(body.demo_message in by_id, "本分支没有这个演示", 422)
        previous = (
            by_id.get(body.demo_message)
            if body.demo_message
            else next(
                (by_id[m.id] for m in reversed(history[focus.start :][-7:]) if m.id in by_id), None
            )
        )
        messages, sources = agent.build_context(
            course,
            b,
            history,
            preferences(db, me),
            files,
            body.material,
            focus=focus,
            run=run,
            page_number=body.material_page,
        )
        citations = []
        for entry in run.outcome["retrieval"]["used"]:
            if "document" in entry:
                citation = {field: entry[field] for field in ("document", "title", "page")}
                if citation not in citations:
                    citations.append(citation)
        if image:
            title = next(f.title for f in files if f.id == body.material)
            sources = [title]
            citations = [dict(document=body.material, title=title, page=body.material_page)]
            run.outcome["retrieval"]["image"] = citations[0]
            context = json.loads(messages[1]["content"])
            context["original_page"] = dict(title=title, page=body.material_page)
            messages[1]["content"] = json.dumps(context, ensure_ascii=False)
        if (
            previous
            and focus.kind == "methane"
            and not body.demo_message
            and ("氯" in previous.get("guide", "") or previous.get("lab") == "evidence")
        ):
            previous = None
        if previous:
            context = json.loads(messages[1]["content"])
            context["last_model"] = {
                k: previous[k]
                for k in ("title", "guide", "note", "controls", "readings")
                if k in previous
            }
            context["last_model"]["操作"] = scenes.capabilities(previous)
            messages[1]["content"] = json.dumps(context, ensure_ascii=False)
        question = q.as_dict()

    async def stream():
        chunks, provider, error = [], "", ""
        raw = None
        yield sse("question", item=question)
        token = diagnostics.current.set(run)
        try:
            async for event in agent.graph.astream(
                {
                    "messages": messages,
                    "intent": body.intent,
                    "previous": previous,
                    "page_image": image,
                },
                stream_mode="custom",
            ):
                if event["type"] == "scene":
                    raw = event["raw"]
                    continue
                if event["type"] == "model":
                    provider = event["engine"]
                if event["type"] == "text":
                    chunks.append(event["text"])
                yield sse(event["type"], **{k: v for k, v in event.items() if k != "type"})
        except llm.ModelError as exc:
            error = str(exc)
        except Exception:
            error = "未能取得完整回答，你的问题已保存。"
        finally:
            diagnostics.current.reset(token)
        # No open DB transaction during network I/O. A late response cannot overwrite a new head.
        try:
            with DB.begin() as db:
                target = owned(db, Branch, key, me)
                require(
                    target.head == question["id"],
                    "另一个窗口已继续对话，未写入过时回答",
                    409,
                )
                answer = append(
                    db,
                    target,
                    role="assistant",
                    content=error or "".join(chunks),
                    status="error" if error else "done",
                    engine=provider,
                    sources=" | ".join(sources),
                )
                run.outcome.update(status=answer.status, engine=provider)
                db.add(
                    TeachingRecord(
                        message_id=answer.id,
                        summary=json.dumps(run.record(), ensure_ascii=False),
                        clarification=run.outcome.get("plan", {}).get("response_depth")
                        == "clarify",
                    )
                )
                if citations and not error:
                    answer.references = PageReferences(items=citations)
                item = answer.as_dict()
                if raw and not error:
                    db.add(
                        studio.demonstration(
                            raw,
                            lesson_id=answer.lesson_id,
                            message_id=answer.id,
                            engine=provider,
                        )
                    )
                    item["scene"] = scenes.compile_scene(raw)
            yield sse("done", item=item)
        except HTTPException as exc:
            yield sse("error", detail=exc.detail)

    if trial.active and not getattr(trial.active, "streaming", False):
        # Quick Tunnels do not support SSE. Send one completed JSON transaction.
        events = [json.loads(line[6:]) async for line in stream()]
        return JSONResponse(
            [e for e in events if e["type"] in ("question", "model", "done", "error")]
        )
    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


DIST = ROOT / "ui" / "dist"


@app.get("/favicon.ico")
def icon():
    return FileResponse(ROOT / "ui" / "bulb.svg", media_type="image/svg+xml")


@app.get("/")
def index():
    return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/assets", StaticFiles(directory=DIST / "assets", check_dir=False), name="assets")
