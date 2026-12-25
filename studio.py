"""Private teacher preparation and attachment of student-chosen scene messages."""

import json
from hashlib import sha256

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

import agent
import lesson_flow
import llm
import pedagogy
import scenes
import science
import trial
from storage import DATA, DB, Demonstration, Lesson, SceneExtension, course_materials

REVISIONS = DATA / "scene-revisions"


def demonstration(raw, **fields):
    """Keep the base scene playable if the server switches back to 0.3."""
    scenes.compile_scene(raw)
    base = raw.copy()
    extra = {k: base.pop(k) for k in ("lab", "conceal") if k in base}
    if any("options" in knob for knob in raw.get("controls", [])):
        extra["controls"] = raw["controls"]
        base["controls"] = [
            {k: v for k, v in knob.items() if k != "options"} for knob in raw["controls"]
        ]
    if extra.get("conceal") and "readings" in base:
        extra["readings"] = base.pop("readings")
    demo = Demonstration(scene=scenes.encode(base), version=pedagogy.VERSION, **fields)
    if extra:
        demo.extension = SceneExtension(fields=json.dumps(extra, ensure_ascii=False))
    return demo


def demo_source(demo):
    source = demo.scene
    if extension := getattr(demo, "extension", None):
        source = scenes.encode({**json.loads(source), **json.loads(extension.fields)})
    return scene_source(source)


def scene_source(source: str):
    """Apply a local correction only to the exact saved scene, keeping history intact."""
    revision = REVISIONS / (sha256(source.encode("utf-8")).hexdigest() + ".json")
    if trial.guest.get() is None and revision.is_file():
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
        s.message_id: demo_source(s)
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
        "scene": scenes.compile_scene(demo_source(demo)),
    }


def example(identity):
    lab = {"methane": "methane", "momentum": "collision", "derivative": "slope"}.get(identity)
    return scenes.laboratory(lab) if lab else scenes.PRESETS[identity]


def router(teacher):
    api = APIRouter(prefix="/api/lessons/{lesson}/demos", dependencies=[Depends(teacher)])

    def lookup(db, lesson, identity):
        if identity in scenes.PRESETS:
            return example(identity)
        demo = db.get(Demonstration, identity)
        if not demo or demo.lesson_id != lesson or demo.message_id is not None:
            raise HTTPException(404, "找不到教师演示")
        return demo_source(demo)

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
                    {"id": k, "engine": "内置示例", "scene": scenes.compile_scene(example(k))}
                    for k in scenes.PRESETS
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
            files = course_materials(db, lesson)
            context = dict(
                subject=course.subject,
                lesson=course.title,
                topics=course.topics,
                excerpts=agent.relevant_materials(files, body.text, None),
            )
        key, model = llm.settings()
        lab = science.request_kind(body.text) if not previous else ""
        if not key and not lab:
            tag = scenes.match_preset(body.text)
            if not tag or previous or lesson_flow.topic(body.text, "") in science.GUIDES:
                raise HTTPException(
                    422, "本地模式可以直接打开内置示例，生成或修改新演示需要配置 DeepSeek。"
                )
            return {
                "id": tag,
                "engine": "内置示例",
                "scene": scenes.compile_scene(example(tag)),
            }
        try:
            if lab:
                raw = scenes.laboratory(lab)
                model = "学科计算"
            else:
                raw = await scenes.generate(body.text, context, key, model, previous)
        except llm.ModelError as exc:
            raise HTTPException(422, str(exc)) from None
        with DB.begin() as db:
            demo = demonstration(raw, lesson_id=lesson, engine=model)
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
