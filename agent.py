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
    previous: dict | None
    teaching_plan: pedagogy.TeachingPlan
    scene: dict | None
    answer: str


def prompt_for(state: Turn, mode: str):
    """Keep a single copy of the current question, plus separate, bounded reference data."""
    messages = state["messages"]
    context = json.loads(messages[1]["content"])
    if mode != "plan":
        context["selected_style"] = state["intent"]
        context["teaching_plan"] = state["teaching_plan"].model_dump()
        if scene := state.get("scene"):
            context["generated_demo"] = {
                k: scene[k]
                for k in ("title", "guide", "note", "controls", "readings")
                if k in scene
            }
        elif state["teaching_plan"].demo_goal:
            context["demo_unavailable"] = True
    return [
        {"role": "system", "content": pedagogy.instructions(mode, state["intent"])},
        {"role": "system", "content": json.dumps(context, ensure_ascii=False)},
        *messages[2:],
    ]


async def plan(state: Turn):
    question = state["messages"][-1]["content"]
    intent = state["intent"]
    has_demo = bool(state.get("previous"))
    key, model = llm.settings()
    if not key:
        return {"teaching_plan": pedagogy.fallback_plan(question, intent, has_demo, offline=True)}

    write = get_stream_writer()
    write({"type": "progress", "text": "正在结合课堂和前面的讨论理解你的问题…"})
    raw = "".join([v async for v in llm.complete(prompt_for(state, "plan"), key, model, "plan")])
    try:
        decision = pedagogy.TeachingPlan.model_validate_json(raw)
    except ValueError:
        # A malformed decision must never be shown, reused as instructions or trigger a tool.
        decision = pedagogy.fallback_plan(question, intent, has_demo)
    else:
        decision = pedagogy.constrain(decision, intent, question, has_demo)
    return {"teaching_plan": decision}


async def illustrate(state: Turn):
    """Only the validated observation goal authorizes the scene tool."""
    write = get_stream_writer()
    key, model = llm.settings()
    messages = state["messages"]
    decision = state["teaching_plan"]
    context = json.loads(messages[1]["content"])
    question = messages[-1]["content"]
    if not key:
        tag = scenes.match_preset(question, context["lesson"])
        if not tag:
            raise llm.ModelError("本地演示没有这个示例。配置 DeepSeek 后可生成新的动画或模型。")
        return {"scene": scenes.PRESETS[tag]}

    write({"type": "progress", "text": "正在设计演示并校验公式…"})
    context["dialogue"] = messages[2:-1][-6:]
    context["teaching_plan"] = decision.model_dump()
    previous = state.get("previous") if decision.reuse_demo else None
    try:
        raw = await scenes.generate(question, context, key, model, previous)
    except scenes.SceneUnavailable:
        # Do not replace the entire answer with a tool failure, or echo raw tool output.
        return {"scene": None}
    if decision.leave_thinking_space:
        raw["guide"] = pedagogy.small_step(raw["guide"], "guided")
    return {"scene": raw}


async def teach(state: Turn):
    write = get_stream_writer()
    key, model = llm.settings()
    decision = state["teaching_plan"]
    mode = decision.response_depth
    scene = state.get("scene")
    engine = model if key else ("内置示例" if scene else "本地演示")
    write({"type": "model", "engine": engine})
    if scene:
        write({"type": "scene", "raw": scene})
    if not key and scene:
        write({"type": "text", "text": scene["guide"]})
        return {"answer": scene["guide"]}

    write({"type": "progress", "text": "正在组织回复…"})
    chunks = []
    async for value in llm.complete(prompt_for(state, mode), key, model, mode):
        chunks.append(value)
        if not decision.leave_thinking_space:
            write({"type": "text", "text": value})
    answer = "".join(chunks)
    if not answer.strip():
        raise llm.ModelError("没有收到可显示的内容，请重试。")
    if decision.leave_thinking_space:
        # Never stream the unfiltered draft, even if the model adds an answer after a question.
        answer = pedagogy.small_step(answer, mode)
        write({"type": "text", "text": answer})
    return {"answer": answer}


builder = StateGraph(Turn)
builder.add_node("plan", plan)
builder.add_node("illustrate", illustrate)
builder.add_node("teach", teach)
builder.add_edge(START, "plan")
builder.add_conditional_edges(
    "plan",
    lambda s: "illustrate" if s["teaching_plan"].demo_goal else "teach",
    ["illustrate", "teach"],
)
builder.add_edge("illustrate", "teach")
builder.add_edge("teach", END)
graph = builder.compile()
