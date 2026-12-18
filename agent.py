"""Stateless per-turn LangGraph. The application owns history and permissions."""

import json
import re
from typing import TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

import llm
import pedagogy
import scenes


def classify(lesson, question):
    # Transparent keyword grouping, not mastery or automatic diagnosis.
    aliases = {
        "二氯甲烷": ["二氯", "两种结构"],
        "取代反应": ["光照", "取代", "氯气"],
        "空间结构": ["四面体", "空间", "正方形"],
        "键角": ["109", "夹角"],
        "碰撞": ["撞"],
        "切线": ["极值", "导数"],
        "变化率": ["瞬时"],
    }
    choices = [s.strip() for s in lesson.topics.split("|") if s.strip()]
    scores = [
        (max([len(w) for w in [c, *aliases.get(c, [])] if w in question] or [0]), c)
        for c in choices
    ]
    score, label = max(scores, default=(0, ""))
    return label if score else "其他问题"


def relevant_materials(materials, question, selected):
    """Direct course scope, deterministic paragraph matching. Never search other lessons."""
    terms = set(re.findall(r"[A-Za-z0-9]{2,}", question.lower()))
    for word in re.findall(r"[\u4e00-\u9fff]+", question):
        terms.update(word[i : i + 2] for i in range(len(word) - 1))
    ranked = []
    for material in materials:
        if selected and material.id != selected:
            continue
        offset = 0
        for paragraph in re.split(r"\n\s*\n", material.content):
            for i in range(0, len(paragraph), 1300):
                text = paragraph[i : i + 1400].strip()
                if text:
                    ranked.append(
                        (
                            sum(t in text.lower() for t in terms),
                            material.id,
                            offset,
                            material.title,
                            text,
                        )
                    )
                    offset += 1
    chosen = sorted(ranked, key=lambda v: -v[0])[:6]
    return [
        {"title": title, "text": text}
        for _, _, _, title, text in sorted(chosen, key=lambda v: (v[1], v[2]))
    ]


def build_context(lesson, branch, history, prefs, materials, selected=None):
    """Only ancestors are passed here. Rebuild older excerpts on the active path."""
    user = history[-1]
    question = user.content
    recent, budget = [], 14000
    for msg in reversed(history[:-1]):
        if msg.status != "done":
            continue
        if len(msg.content) > budget:
            break
        recent.append(msg)
        budget -= len(msg.content)
    recent.reverse()
    while recent and recent[0].role == "assistant":
        recent.pop(0)
    seen = {m.id for m in recent}
    earlier = [
        m.content[:120]
        for m in history[:-1]
        if m.role == "user" and m.id not in seen and m.status == "done"
    ]
    search = (
        question
        if len(question) > 14
        else question + " " + " ".join(m.content[:120] for m in recent[-4:] if m.role == "user")
    )
    excerpts = relevant_materials(materials, search, selected)
    personal = (
        [p.value for p in prefs if p.scope in ("全部学科", lesson.subject)][:10]
        if branch.read_memory
        else []
    )
    context = dict(
        lesson=lesson.title,
        subject=lesson.subject,
        topics=lesson.topics.split("|"),
        preferences=personal,
        earlier_student_excerpts=earlier[-8:],
        excerpts=excerpts,
    )
    messages = [
        {
            "role": "system",
            "content": pedagogy.CORE,
        },
        {"role": "system", "content": json.dumps(context, ensure_ascii=False)},
    ]
    messages.extend({"role": m.role, "content": m.content} for m in [*recent, user])
    return messages, list(dict.fromkeys(t["title"] for t in excerpts))


class Turn(TypedDict, total=False):
    messages: list[dict]
    intent: str
    mode: str
    previous: dict | None
    goal: str
    answer: str


def plan(state: Turn):
    q = state["messages"][-1]["content"]
    mode = pedagogy.choose(q, state.get("intent", "auto"), bool(state.get("previous")))
    return {"mode": mode}


def respond(text, engine, raw=None):
    write = get_stream_writer()
    write({"type": "model", "engine": engine})
    if raw:
        write({"type": "scene", "raw": raw})
    write({"type": "text", "text": text})
    return {"answer": text}


def pause(state: Turn):
    return respond(pedagogy.POLICY["pause"], "自主思考")


async def one_step(state: Turn):
    mode = state["mode"]
    messages = state["messages"]
    key, model = llm.settings()
    meta = json.loads(messages[1]["content"])
    if not key:
        if mode == "clarify":
            q = (
                "看到 CH₄ 时，你脑海里浮现的图形是什么样的？"
                if "甲烷" in meta["lesson"]
                else "听到“" + meta["topics"][0][:30] + "”时，你会怎么用自己的话描述它？"
            )
        else:
            q = (
                "先画出你认为可能的排列，挑两个位置做上标记。"
                if "甲烷" in meta["lesson"]
                else "先圈出问题里已经给出的条件，看看哪一条还没用过。"
            )
        return respond(q, "本地演示")
    prompt = [{"role": "system", "content": pedagogy.instructions(mode)}, *messages[1:]]
    value = "".join([s async for s in llm.complete(prompt, key, model, mode)])
    return respond(pedagogy.small_step(value, mode), model)


async def illustrate(state: Turn):
    key, model = llm.settings()
    messages = state["messages"]
    context = json.loads(messages[1]["content"])
    context["dialogue"] = messages[2:-1][-6:]
    q = messages[-1]["content"]
    if not key:
        tag = scenes.match_preset(q, context["lesson"])
        if not tag:
            raise llm.ModelError("本地演示没有这个示例。配置 DeepSeek 后可生成新的动画或模型。")
        raw = scenes.PRESETS[tag]
        model = "内置示例"
    else:
        get_stream_writer()({"type": "progress", "text": "正在设计演示并校验公式…"})
        if state.get("goal"):
            context["observation"] = state["goal"]
        raw = await scenes.generate(q, context, key, model, state.get("previous"))
    return respond(raw["guide"], model, raw)


async def teach(state: Turn):
    write = get_stream_writer()
    key, model = llm.settings()
    write({"type": "model", "engine": model if key else "本地演示"})
    chunks = []
    mode = state["mode"]
    messages = [{"role": "system", "content": pedagogy.instructions(mode)}, *state["messages"][1:]]
    try:
        async for value in llm.complete(messages, key, model, mode):
            chunks.append(value)
            write({"type": "text", "text": value})
    except llm.DemoCall as call:
        write({"type": "reset"})
        return {"goal": str(call)}
    if not "".join(chunks).strip():
        raise llm.ModelError("没有收到可显示的内容，请重试。")
    return {"answer": "".join(chunks)}


builder = StateGraph(Turn)
for name, fn in [
    ("plan", plan),
    ("pause", pause),
    ("one_step", one_step),
    ("illustrate", illustrate),
    ("teach", teach),
]:
    builder.add_node(name, fn)
builder.add_edge(START, "plan")
builder.add_conditional_edges(
    "plan",
    lambda s: s["mode"],
    {
        "pause": "pause",
        "clarify": "one_step",
        "hint": "one_step",
        "demo": "illustrate",
        "explain": "teach",
        "explore": "teach",
        "discuss": "teach",
    },
)
builder.add_conditional_edges("teach", lambda s: "illustrate" if s.get("goal") else END)
for end in ("pause", "one_step", "illustrate"):
    builder.add_edge(end, END)
graph = builder.compile()
