import importlib
import json
from hashlib import sha256
from io import StringIO
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from test_classroom import branch, change, send

import app as web
import invite
import llm
import pedagogy
import scenes
import studio
import trial

NEW = {
    "title": "带阻尼的摆",
    "guide": "改变初始角度，观察末端振幅。",
    "dimension": 2,
    "controls": [{"id": "a", "label": "初始角度", "min": 0, "max": 1, "value": 0.5}],
    "shapes": [
        {
            "kind": "line",
            "points": [[0, 1], ["3*sin(a*cos(t)*exp(-t/5))", "1-3*cos(a*cos(t)*exp(-t/5))"]],
        }
    ],
}


@pytest.mark.parametrize(
    "case",
    json.loads((pedagogy.DIR / "evaluations/teaching_cases.json").read_text(encoding="utf8")),
)
def test_local_strategy(case):
    plan = pedagogy.fallback_plan(case["text"], case.get("intent", "auto"), offline=True)
    assert ("demo" if plan.demo_goal else plan.response_depth) == case["mode"]


def decision(depth="explain", **fields):
    return json.dumps(
        {
            "confusion_clear": True,
            "response_depth": depth,
            "teaching_strategy": "根据本轮目标选择观察方法",
            "teaching_goal": "观察摆的变化",
            **fields,
        },
        ensure_ascii=False,
    )


@pytest.mark.parametrize(
    "bad", ["a.foo", "foo(a)", "unknown", "a[0]", "sin(0,1)", "u", "'bad'", "1e900", "a" * 250]
)
def test_reject_formula(bad):
    with pytest.raises(ValueError):
        scenes.expression(bad, {"a", "pi", "t", "p"})


def test_preset_and_control_validation():
    for raw in scenes.PRESETS.values():
        assert scenes.compile_scene(raw)["shapes"]
    assert scenes.expression("2*sin(pi*t)^2", {"pi", "t"}) == [
        "*",
        2,
        ["^", ["sin", ["*", "pi", "t"]], 2],
    ]
    with pytest.raises(ValueError):
        scenes.encode({**NEW, "html": "unexpected"})
    with pytest.raises(ValueError):
        scenes.encode({**NEW, "controls": NEW["controls"] * 2})


def test_local_scene_revision_matches_only_exact_source(tmp_path, monkeypatch):
    monkeypatch.setattr(studio, "REVISIONS", tmp_path)
    source = scenes.encode(NEW)
    revision = tmp_path / (sha256(source.encode("utf-8")).hexdigest() + ".json")
    fixed = {**NEW, "title": "几何校订版"}
    revision.write_text(scenes.encode(fixed), encoding="utf-8")
    demo = SimpleNamespace(id="sample", engine="offline", scene=source)
    assert studio.saved(demo)["scene"] == scenes.compile_scene(fixed)
    assert demo.scene == source
    changed = {**NEW, "duration": 10}
    assert studio.scene_source(scenes.encode(changed)) == changed
    revision.write_text('{"shapes":[]}', encoding="utf-8")
    assert studio.scene_source(source) == NEW
    revision.unlink()
    assert studio.scene_source(source) == NEW


def test_guidance_and_one_step_no_answer_in_stream(client, monkeypatch):
    calls = []

    async def fake(messages, key, model, mode):
        calls.append(mode)
        if mode == "plan":
            yield decision("guided", stop_at="只问一个位置关系", avoid_revealing="内部标记")
        elif mode == "guided":
            yield "先假设它是正方形。固定第一个顶点，其他位置都一样吗？"
            yield "最后答案是一整段结论。"
        else:
            yield "你先看看图里相邻的位置。"
            yield "最后答案是一整段结论。"

    monkeypatch.setattr(llm, "complete", fake)
    monkeypatch.setattr(llm, "settings", lambda: ("fake", "model"))
    b = branch(client)
    _, guided = send(client, b, "我觉得平面正方形也能满足四个氢等价")
    assert guided["content"] == "先假设它是正方形。固定第一个顶点，其他位置都一样吗？"
    assert calls == ["plan", "guided"]
    res = client.post(
        "/api/branches/" + b + "/chat",
        json={"head": guided["id"], "text": "一个新问题", "intent": "hint"},
    )
    assert "最后答案" not in res.text and "相邻的位置" in res.text
    assert "内部标记" not in res.text and calls[-2:] == ["plan", "hint"]
    head = client.get("/api/branches/" + b).json()["branch"]["head"]
    full = client.post(
        "/api/branches/" + b + "/chat",
        json={"head": head, "text": "直接讲吧", "intent": "explain"},
    )
    assert "最后答案" in full.text and calls[-2:] == ["plan", "explain"]


def test_student_demonstration_branch_and_sharing(client):
    c = client
    b = branch(c)
    q, a = send(c, b, "演示甲烷为什么是正四面体")
    assert a["scene"]["dimension"] == 3
    assert c.get("/api/branches/" + b).json()["messages"][-1]["scene"] == a["scene"]
    fork = c.post(f"/api/branches/{b}/fork", json={"message": q["id"], "title": "独立"}).json()[
        "id"
    ]
    assert (
        c.post(
            "/api/branches/" + fork + "/chat",
            json={"head": q["id"], "text": "这个", "demo_message": a["id"]},
        ).status_code
        == 422
    )
    assert c.get("/api/lessons/methane/demos").status_code == 403
    change(c, "teacher")
    assert not c.get("/api/lessons/methane/report").json()["shared"]
    change(c, "lin")
    c.patch("/api/messages/" + a["id"], json={"shared": True})
    change(c, "teacher")
    assert c.get("/api/lessons/methane/report").json()["shared"][0]["scene"] == a["scene"]
    assert c.get("/api/lessons/methane/demos").json()["saved"] == []
    change(c, "lin")
    c.patch("/api/messages/" + a["id"], json={"shared": False})
    change(c, "teacher")
    assert not c.get("/api/lessons/methane/report").json()["shared"]


def test_nonpreset_and_revision(client, monkeypatch):
    requests = []

    async def fake(messages, key, model, mode):
        requests.append((messages, mode))
        if mode == "plan":
            yield decision(demo_goal="让学生观察摆长", reuse_demo="再加" in messages[-1]["content"])
        elif mode != "scene":
            yield "试着调整摆长。"
        elif len(requests) == 1:
            yield '{"title":"invalid"}'
        else:
            yield json.dumps(NEW)

    monkeypatch.setattr(llm, "complete", fake)
    monkeypatch.setattr(llm, "settings", lambda: ("fake", "model"))
    c = client
    change(c, "teacher")
    url = "/api/lessons/methane/demos"
    result = c.post(url, json={"text": "阻尼摆动画"}).json()
    assert len(requests) == 2 and result["scene"]["title"] == NEW["title"]
    i = result["id"]
    assert c.get(url).json()["saved"][0]["id"] == i
    assert (
        c.post(
            "/api/lessons/derivative/demos", json={"text": "调整摆长", "previous": i}
        ).status_code
        == 404
    )
    assert c.post(url, json={"text": "再加个球", "previous": i}).is_success
    assert json.loads(requests[-1][0][1]["content"])["previous"] == NEW
    assert c.delete(url + "/" + i).is_success
    assert len(c.get(url).json()["saved"]) == 1
    change(c, "lin")
    b = branch(c)
    _, ans = send(c, b, "帮我做一个阻尼摆动画")
    assert ans["scene"]["title"] == NEW["title"]
    send(c, b, "再加一条水平参考线")
    assert requests[-2][1] == "scene"
    assert json.loads(requests[-2][0][1]["content"])["previous"] == NEW


def test_real_adapter_plan_scene_and_answer(client, monkeypatch):
    requests = []

    def delta(part):
        return "data: " + json.dumps({"choices": [{"delta": part}]}) + "\n\n"

    real = httpx.AsyncClient

    def transport(request):
        data = json.loads(request.content)
        requests.append(data)
        if len(requests) == 1:
            assert data["response_format"] == {"type": "json_object"}
            raw = decision("guided", demo_goal="观察衰减", stop_at="先比较两次摆动")
            parts = [{"content": raw[:15]}, {"content": raw[15:]}]
        elif len(requests) == 2:
            assert data["response_format"] == {"type": "json_object"}
            context = json.loads(data["messages"][-1]["content"])["context"]
            assert context["teaching_plan"]["demo_goal"] == "观察衰减"
            assert context["teaching_plan"]["stop_at"] == "先比较两次摆动"
            parts = [{"content": json.dumps(NEW)}]
        else:
            assert "response_format" not in data and "tools" not in data
            context = json.loads(data["messages"][1]["content"])
            assert context["generated_demo"]["title"] == NEW["title"]
            parts = [{"content": "对比两次摆动。"}, {"content": "高度有变化吗？"}]
        return httpx.Response(200, text="".join(delta(p) for p in parts) + "data: [DONE]\n\n")

    monkeypatch.setattr(llm, "settings", lambda: ("fake", "test-model"))
    monkeypatch.setattr(
        llm.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(transport))
    )
    _, a = send(client, branch(client), "我想象不出摆的运动")
    assert len(requests) == 3 and a["scene"]["title"] == NEW["title"]
    assert a["content"] == "对比两次摆动。高度有变化吗？"


def test_invitation_gate_and_quota(client, monkeypatch):
    local = trial.Trial("trial.example", "DEMO123", limit=2)
    monkeypatch.setattr(trial, "active", local)
    importlib.reload(web)
    try:
        with TestClient(
            web.app, base_url="https://trial.example", headers={"origin": "https://trial.example"}
        ) as c:
            assert c.get("/api/home").status_code == 401
            assert c.post("/api/demo/lin").status_code == 401
            assert c.post("/api/enter", json={"code": "invalid"}).status_code == 403
            ok = c.post("/api/enter", json={"code": "DEMO123"})
            assert ok.status_code == 200 and "secure" in ok.headers["set-cookie"].lower()
            assert c.get("/api/home").json()["me"] == "teacher"
            assert (
                c.post("/api/demo/lin", headers={"origin": "https://other.example"}).status_code
                == 403
            )
            change(c, "lin")
            pref = c.post("/api/preferences", json={"scope": "数学", "value": "从直观入手"}).json()
            assert c.delete("/api/preferences/" + pref["id"]).is_success
            data = c.post(
                "/api/branches/" + branch(c) + "/chat",
                json={"text": "演示两列波相遇", "head": None},
            ).json()
            assert data[-1]["item"]["scene"]["title"] == "两列波相遇时"
            assert trial.charge() and trial.charge() and not trial.charge()
            assert c.post("/api/leave").is_success
            assert c.get("/api/home").status_code == 401
            local.end = 0
            assert c.post("/api/enter", json={"code": "DEMO123"}).status_code == 403
        assert (
            invite.read_url(
                SimpleNamespace(stdout=StringIO(" | https://some-new-link.trycloudflare.com  |\n"))
            )
            == "some-new-link.trycloudflare.com"
        )
    finally:
        monkeypatch.setattr(trial, "active", None)
        importlib.reload(web)
