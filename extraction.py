"""Single-worker trial service. Keep pending drafts in the DB, never in student payloads."""

import asyncio
from dataclasses import dataclass, field

from fastapi import HTTPException
from sqlalchemy import update
from starlette.concurrency import run_in_threadpool

import handouts
import llm
import trial
from storage import DB, Handout, RecognitionDrafts


@dataclass
class Job:
    current: int = 0
    stopping: bool = False
    errors: dict[int, str] = field(default_factory=dict)
    task: asyncio.Task | None = None


# Accessed only from the ASGI loop. The trial runs one Uvicorn process.
jobs: dict[str, Job] = {}


def running(key):
    return key in jobs and jobs[key].task is not None


def ensure_idle(key):
    if running(key):
        raise HTTPException(409, "整份识别进行中，请先停止或等待完成")


def visual(db, key):
    doc = db.get(Handout, key)
    if not doc or doc.kind == "text":
        raise HTTPException(404, "找不到可识别的资料")
    return doc


def page_source(db, doc, number):
    if doc.kind != "album":
        return doc.kind, doc.original
    if number == 1:
        return "photo", doc.original
    from hubdb import sql

    image = sql(
        db, "SELECT original FROM study_images WHERE document=:k AND page=:n", k=doc.id, n=number
    ).scalar()
    if not image:
        raise HTTPException(404, "找不到图片原页")
    return "photo", image


def store(db, doc, pages, revision):
    handouts.check_size(pages)
    if sum(max(len(p["text"]), len(p.get("draft", ""))) for p in pages) > handouts.MAX_CHARS:
        raise HTTPException(413, "识别稿超出 16 万字，请拆分资料")
    drafts = {
        str(n): p["draft"] for n, p in enumerate(pages, 1) if p.get("draft") and not p["checked"]
    }
    published = [{"text": p["text"], "checked": p["checked"]} for p in pages]
    saved = db.execute(
        update(Handout)
        .where(Handout.id == doc.id, Handout.revision == revision)
        .values(pages=published, revision=revision + 1)
    )
    if saved.rowcount != 1:
        raise HTTPException(409, "资料已被更新，请重新打开后再操作")
    if not drafts:
        doc.drafts = None
    elif doc.drafts:
        doc.drafts.items = drafts
    else:
        doc.drafts = RecognitionDrafts(items=drafts)


def pending(doc):
    return [i for i, p in enumerate(doc.review_pages, 1) if not p["checked"] and not p.get("draft")]


def status(doc, revision=None):
    job = jobs.get(doc.id, Job())
    return dict(
        running=running(doc.id),
        stopping=job.stopping,
        current=job.current,
        errors=job.errors,
        file=doc.as_dict(teacher=True) if doc.revision != revision else None,
    )


async def process(key, job, numbers):
    try:
        for number in numbers:
            if job.stopping:
                break
            job.current = number
            try:
                with DB() as db:
                    doc = visual(db, key)
                    if number not in pending(doc):
                        continue
                    kind, data = page_source(db, doc, number)
                    revision = doc.revision
                image = await run_in_threadpool(handouts.render, kind, data, number)
                if job.stopping:
                    break
                text = await handouts.recognize(image)
                with DB.begin() as db:
                    doc = visual(db, key)
                    pages = doc.review_pages
                    pages[number - 1] = {**pages[number - 1], "draft": text}
                    store(db, doc, pages, revision)
            except HTTPException as exc:
                job.errors[number] = exc.detail
                # A bad page need not block other pages. Stop on service/credit errors.
                if exc.status_code != 422:
                    break
            except Exception:
                job.errors[number] = "处理失败，已保留其他页，请稍后继续"
                break
    finally:
        job.current = 0
        job.stopping = False
        job.task = None


def start(doc, revision):
    if running(doc.id):
        return
    if doc.revision != revision:
        raise HTTPException(409, "资料已更新，请重新打开再识别")
    if any(running(k) for k in jobs):
        raise HTTPException(409, "另一份资料正在识别，请稍后再试")
    if not llm.settings()[0]:
        raise HTTPException(409, "请先配置 DeepSeek")
    numbers = pending(doc)
    if numbers:
        if room := trial.guest.get():
            if room.closed:
                raise HTTPException(401, "访客体验已结束")
            room.extractions.add(doc.id)
        job = jobs[doc.id] = Job()
        job.task = asyncio.create_task(process(doc.id, job, numbers))


async def shutdown():
    tasks = [j.task for j in jobs.values() if j.task]
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    jobs.clear()
