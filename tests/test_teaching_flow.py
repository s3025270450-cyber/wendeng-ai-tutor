"""Exercise live-style planning with synthetic, streamed model responses only."""

import json

import pytest
from test_classroom import branch, change, send
from test_studio import NEW, decision

import llm
import trial


def ask(client, b, text, intent="auto"):
    route = f"/api/branches/{b}"
    head = client.get(route).json()["branch"]["head"]
    res = client.post(route + "/chat", json={"head": head, "text": text, "intent": intent})
    assert res.is_success
    events = [json.loads(line[6:]) for line in res.text.splitlines() if line.startswith("data: ")]
    assert events[-1]["type"] == "done"
    return res.text, events[-1]["item"]


def scripted(monkeypatch, replies):
    calls = []

    async def fake(messages, key, model, mode):
        calls.append((mode, messages))
        reply = replies[len(calls) - 1]
        yield reply[:8]
        yield reply[8:]

    monkeypatch.setattr(llm, "settings", lambda: ("fake", "test-model"))
    monkeypatch.setattr(llm, "complete", fake)
    return calls


@pytest.mark.parametrize("intent", ["auto", "hint", "guided", "explain"])
def test_unclear_overrides_style_with_one_question(client, monkeypatch, intent):
    calls = scripted(
        monkeypatch,
        [
            decision(confusion_clear=False, demo_goal="不应执行", teaching_goal="不应展示的计划"),
            "你画出来的四个氢是什么样的？我这就公布答案。",
        ],
    )
    raw, answer = ask(client, branch(client), "我没听懂", intent)
    assert [mode for mode, _ in calls] == ["plan", "clarify"]
    assert f"本轮界面选择为 {intent}" in calls[0][1][0]["content"]
    assert "公布答案" not in raw and "不应展示的计划" not in raw
    assert "四个氢" not in raw and "想法" in answer["content"]
    assert answer["content"].count("？") == 1
    assert "scene" not in answer


def test_plan_context_and_stop_are_private_to_one_turn(client, monkeypatch):
    calls = scripted(
        monkeypatch,
        [
            decision("guided", stop_at="内部目标甲", avoid_revealing="内部目标乙"),
            "可以先固定第一个氯。试试第二个氯有哪些位置？答案是两种。",
            decision("explain"),
            "相邻和相对是两种位置关系。",
        ],
    )
    b = branch(client)
    client.post("/api/preferences", json={"scope": "化学", "value": "从自己的假设入手"})
    raw, first = ask(client, b, "四个氢放在正方形上也等价吧？")
    assert "答案是两种" not in raw and first["content"].endswith("？")
    assert "内部目标" not in raw
    _, second = ask(client, b, "这一步我没懂，直接讲吧")
    assert second["content"] == "相邻和相对是两种位置关系。"
    assert [mode for mode, _ in calls] == ["plan", "guided", "plan", "explain"]
    context = json.loads(calls[0][1][1]["content"])
    assert context["preferences"] == ["从自己的假设入手"] and context["excerpts"]
    assert calls[2][1][-2]["content"] == first["content"]
    assert "内部目标甲" in calls[1][1][1]["content"]
    assert "内部目标" not in json.dumps(calls[2:], ensure_ascii=False)
    assert "内部目标" not in client.get("/api/branches/" + b).text
    assert len(client.get("/api/preferences").json()) == 1
    client.patch("/api/messages/" + first["id"], json={"shared": True})
    change(client, "teacher")
    assert "内部目标" not in client.get("/api/lessons/methane/report").text


@pytest.mark.parametrize(
    "intent,depth", [("hint", "hint"), ("guided", "guided"), ("explain", "explain")]
)
def test_explicit_depth_is_applied_for_one_message(client, monkeypatch, intent, depth):
    contrary = "explain" if depth != "explain" else "guided"
    calls = scripted(
        monkeypatch,
        [
            decision(contrary, stop_at="已经不适用的边界"),
            "先看一个顶点。第二句。",
            decision("explore"),
            "我们可以讨论这个设想。",
        ],
    )
    b = branch(client)
    _, answer = ask(client, b, "甲烷的排列有什么特点？", intent)
    if intent == "hint":
        assert answer["content"] == "先看一个顶点。"
    ask(client, b, "我有个新的想法")
    assert [m for m, _ in calls] == ["plan", depth, "plan", "explore"]
    assert "已经不适用的边界" not in calls[1][1][1]["content"]
    assert "本轮界面选择为 auto" in calls[2][1][0]["content"]


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "not JSON",
        '{"demo_goal":"画一张图"}',
        decision("pause"),
        decision(confusion_clear="true"),
        decision(unknown_field=True),
    ],
)
def test_bad_plan_no_tool_or_silent_turn(client, monkeypatch, bad):
    calls = scripted(monkeypatch, [bad, "先固定一个点。其他点都一样远吗？"])
    raw, answer = ask(client, branch(client), "帮我画一个三维模型，我想自己推")
    assert [m for m, _ in calls] == ["plan", "guided"]
    assert "其他点" in answer["content"] and "demo_goal" not in raw


def test_reference_existing_demo_without_regenerating(client, monkeypatch):
    b = branch(client)
    send(client, b, "演示甲烷为什么是正四面体")
    calls = scripted(
        monkeypatch,
        [
            decision(),
            "图上的折起过程只是几何示意。",
            decision(demo_goal="再创建一个动画"),
            "我们只讨论纸上的图。",
            decision("hint", demo_goal="不应该执行"),
            "先检查一个条件。",
        ],
    )
    ask(client, b, "这个三维模型有什么错误？")
    ask(client, b, "不要再做动画，只用文字解释")
    ask(client, b, "能演示吗？", "hint")
    assert [m for m, _ in calls] == ["plan", "explain", "plan", "explain", "plan", "hint"]
    assert "last_model" in json.loads(calls[0][1][1]["content"])


def test_explicit_text_limits_do_not_require_using_the_dropdown(client, monkeypatch):
    calls = scripted(
        monkeypatch,
        [
            decision("explain", demo_goal="画出完整答案"),
            "先标上一个顶点。再把第二个顶点标上。",
        ],
    )
    raw, answer = ask(client, branch(client), "为什么不能排成正方形？只给我一点提示")
    assert [m for m, _ in calls] == ["plan", "hint"]
    assert "第二个顶点" not in raw and answer["content"] == "先标上一个顶点。"


def test_local_example_follows_the_current_branch(client):
    b = branch(client)
    _, first = ask(client, b, "甲烷为什么不能是正方形？", "guided")
    assert "氯" not in first["content"] and "109" not in first["content"]
    assert first["scene"]["lab"] == "methane" and first["scene"]["conceal"]
    other = client.post(
        f"/api/branches/{b}/fork", json={"message": first["id"], "title": "另一种尝试"}
    ).json()["id"]
    _, hint = ask(client, other, "我没听懂", "hint")
    assert "成键电子" in hint["content"] and "scene" not in hint
    _, next_step = ask(client, b, "用二氯甲烷怎么验证？", "guided")
    assert "第一个氯" in next_step["content"] and next_step["content"].endswith("？")
    assert next_step["scene"]["lab"] == "evidence"
    _, full = ask(client, b, "直接讲吧", "explain")
    assert "排除平面正方形" in full["content"]
    _, other_answer = ask(client, other, "直接讲吧", "explain")
    assert "109.47" in other_answer["content"] and "氯" not in other_answer["content"]


def test_invalid_scene_uses_text_instead_of_failing_turn(client, monkeypatch):
    calls = scripted(
        monkeypatch,
        [
            decision("guided", demo_goal="观察运动"),
            "{}",
            "{}",
            "演示没能生成。你能画出摆的两个端点吗？不能先说的部分。",
        ],
    )
    raw, answer = ask(client, branch(client), "我想象不出摆的运动")
    assert [m for m, _ in calls] == ["plan", "scene", "scene", "guided"]
    context = json.loads(calls[-1][1][1]["content"])
    assert context["demo_unavailable"] and "generated_demo" not in context
    assert answer["status"] == "done" and "scene" not in answer
    assert "不能先说的部分" not in raw


def test_new_demo_is_independent_of_last_scene(client, monkeypatch):
    b = branch(client)
    send(client, b, "演示甲烷为什么是正四面体")
    calls = scripted(
        monkeypatch,
        [
            decision("explain", demo_goal="比较摆的振幅"),
            json.dumps(NEW),
            "摆幅逐渐减小。",
        ],
    )
    _, answer = ask(client, b, "能看一下摆的运动吗？", "explain")
    assert "摆幅" in answer["content"] and answer["scene"]["title"] == NEW["title"]
    assert json.loads(calls[1][1][1]["content"])["previous"] is None


def test_quota_exhaustion_never_streams_plan(client, monkeypatch):
    import httpx

    current = trial.Trial("testserver", "TEST", limit=1)
    monkeypatch.setattr(trial, "active", current)
    client.headers["origin"] = "https://testserver"
    assert client.post("/api/enter", json={"code": "test"}).is_success
    change(client, "lin")
    monkeypatch.setattr(llm, "settings", lambda: ("fake", "test-model"))
    real = httpx.AsyncClient
    data = json.dumps({"choices": [{"delta": {"content": decision("guided")}}]})
    mock = httpx.MockTransport(
        lambda req: httpx.Response(200, text="data: " + data + "\n\ndata: [DONE]\n\n")
    )
    monkeypatch.setattr(llm.httpx, "AsyncClient", lambda **kw: real(transport=mock))
    b = branch(client)
    res = client.post(f"/api/branches/{b}/chat", json={"text": "甲烷是什么？", "head": None})
    assert "额度" in res.text and "teaching_goal" not in res.text
    assert current.remaining == 0
