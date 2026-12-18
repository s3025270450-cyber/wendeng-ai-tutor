"""Private teacher preparation and attachment of student-chosen scene messages."""

import json
from hashlib import sha256

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

import agent
import llm
import pedagogy
import scenes
from storage import DATA, DB, Demonstration, Lesson, Material

REVISIONS = DATA / "scene-revisions"


def scene_source(source: str):
    """Apply a local correction only to the exact saved scene, keeping history intact."""
    revision = REVISIONS / (sha256(source.encode("utf-8")).hexdigest() + ".json")
    if revision.is_file():
        try:
            raw = json.loads(revision.read_text(encoding="utf-8"))
            scenes.compile_scene(raw)
            return raw
        except (ValueError, TypeError, RecursionError, OverflowError, OSError):
            # An incomplete local edit must not prevent a whole class from loading.
            pass
    return json.loads(source)


class RequestDemo(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=1400)
    previous: str | None = None


def scene_map(db, ids):
    if not ids:
        return {}
    return {
        s.message_id: scene_source(s.scene)
        for s in db.scalars(select(Demonstration).where(Demonstration.message_id.in_(ids)))
    }


def attach(db, items):
    by_id = scene_map(db, [m["id"] for m in items])
    for m in items:
        if m["id"] in by_id:
            m["scene"] = scenes.compile_scene(by_id[m["id"]])
    return items


def saved(demo):
    return {
        "id": demo.id,
        "engine": demo.engine,
        "scene": scenes.compile_scene(scene_source(demo.scene)),
    }


def router(teacher):
    api = APIRouter(prefix="/api/lessons/{lesson}/demos", dependencies=[Depends(teacher)])

    def lookup(db, lesson, identity):
        if identity in scenes.PRESETS:
            return scenes.PRESETS[identity]
        demo = db.get(Demonstration, identity)
        if not demo or demo.lesson_id != lesson or demo.message_id is not None:
            raise HTTPException(404, "找不到教师演示")
        return scene_source(demo.scene)

    @api.get("")
    def list_demos(lesson: str):
        with DB() as db:
            if not db.get(Lesson, lesson):
                raise HTTPException(404, "课堂不存在")
            records = db.scalars(
                select(Demonstration)
                .where(Demonstration.lesson_id == lesson, Demonstration.message_id.is_(None))
                .order_by(Demonstration.created.desc())
                .limit(60)
            )
            return {
                "examples": [
                    {"id": k, "engine": "内置示例", "scene": scenes.compile_scene(d)}
                    for k, d in scenes.PRESETS.items()
                ],
                "saved": [saved(d) for d in records],
            }

    @api.post("")
    async def create_demo(lesson: str, body: RequestDemo):
        with DB() as db:
            course = db.get(Lesson, lesson)
            if not course:
                raise HTTPException(404, "课堂不存在")
            previous = lookup(db, lesson, body.previous) if body.previous else None
            files = db.scalars(select(Material).where(Material.lesson_id == lesson))
            context = dict(
                subject=course.subject,
                lesson=course.title,
                topics=course.topics,
                excerpts=agent.relevant_materials(files, body.text, None),
            )
        key, model = llm.settings()
        if not key:
            tag = scenes.match_preset(body.text)
            if not tag or previous:
                raise HTTPException(
                    422, "本地模式可以直接打开内置示例，生成或修改新演示需要配置 DeepSeek。"
                )
            return {
                "id": tag,
                "engine": "内置示例",
                "scene": scenes.compile_scene(scenes.PRESETS[tag]),
            }
        try:
            raw = await scenes.generate(body.text, context, key, model, previous)
        except llm.ModelError as exc:
            raise HTTPException(422, str(exc)) from None
        with DB.begin() as db:
            demo = Demonstration(
                lesson_id=lesson, scene=scenes.encode(raw), engine=model, version=pedagogy.VERSION
            )
            db.add(demo)
            db.flush()
            return saved(demo)

    @api.delete("/{identity}")
    def delete_demo(lesson: str, identity: str):
        with DB.begin() as db:
            lookup(db, lesson, identity)
            if identity in scenes.PRESETS:
                raise HTTPException(403, "内置示例不能删除")
            db.delete(db.get(Demonstration, identity))
        return {"ok": True}

    return api
