"""Run entirely with temporary data and no real credentials."""

import json

import httpx

import llm


def branch(c, course="methane"):
    return c.post(f"/api/lessons/{course}/branches").json()["id"]


def send(c, b, q, doc=None):
    route = c.get("/api/branches/" + b).json()
    raw = c.post(
        f"/api/branches/{b}/chat",
        json={"head": route["branch"]["head"], "text": q, "material": doc},
    )
    assert raw.status_code == 200, raw.text
    events = [json.loads(r[6:]) for r in raw.text.splitlines() if r.startswith("data: ")]
    assert events[0]["type"] == "question" and events[-1]["type"] == "done"
    return events[0]["item"], events[-1]["item"]


def change(c, person):
    assert c.post("/api/demo/" + person).status_code == 200


def test_tree_has_no_future_or_sibling_messages(client, monkeypatch):
    c = client
    requests = []

    async def record(messages, *args):
        requests.append(messages)
        yield "已收到"

    monkeypatch.setattr(llm, "complete", record)
    parent = branch(c)
    first, ans = send(c, parent, "共同前缀")
    later, _ = send(c, parent, "只在原来的会话中")
    child = c.post(
        f"/api/branches/{parent}/fork", json={"title": "分支", "message": ans["id"]}
    ).json()["id"]
    send(c, child, "假定甲烷是平面正方形")
    assert [m["content"] for m in requests[-1][2:]] == [
        "共同前缀",
        "已收到",
        "假定甲烷是平面正方形",
    ]
    assert len(c.get(f"/api/branches/{parent}").json()["messages"]) == 4
    assert (
        c.post(
            f"/api/branches/{child}/fork",
            json={"message": later["id"], "title": "不合法"},
        ).status_code
        == 422
    )
    assert c.get("/api/preferences").json() == []
    fresh = branch(c)
    send(c, fresh, "不同的题目")
    assert len(requests[-1]) == 3
    assert (
        c.post(
            f"/api/branches/{parent}/chat",
            json={"text": "晚到的请求", "head": first["id"]},
        ).status_code
        == 409
    )
    change(c, "teacher")
    report = c.get("/api/lessons/methane/report").json()
    assert report["questions"] == 4 and report["students"] == 1 and not report["shared"]


def test_prefs_scope_optout_revision_and_forget(client, monkeypatch):
    c = client
    seen = []

    async def record(messages, *args):
        seen.append(json.loads(messages[1]["content"])["preferences"])
        yield "ok"

    monkeypatch.setattr(llm, "complete", record)
    b = branch(c)
    m = c.post("/api/preferences", json={"scope": "化学", "value": "先给我个例子"}).json()
    p = "/api/preferences/" + m["id"]
    send(c, b, "化学")
    assert seen[-1] == ["先给我个例子"]
    send(c, branch(c, "derivative"), "数学")
    assert not seen[-1]
    c.patch("/api/branches/" + b, json={"read_memory": False, "write_memory": False})
    assert (
        c.post(
            "/api/preferences", json={"scope": "化学", "value": "分支偏好", "branch": b}
        ).status_code
        == 403
    )
    send(c, b, "停用记忆")
    assert not seen[-1]
    c.patch("/api/branches/" + b, json={"read_memory": True})
    new = {"scope": "化学", "value": "优先推导", "revision": 1}
    assert c.put(p, json=new).status_code == 200
    assert c.put(p, json=new).status_code == 409
    send(c, b, "修改已生效")
    assert seen[-1] == ["优先推导"]
    change(c, "xu")
    assert c.delete(p).status_code == 404 and c.get("/api/preferences").json() == []
    change(c, "lin")
    assert c.delete(p).status_code == 200
    send(c, b, "删除已生效")
    assert not seen[-1]


def test_teacher_sees_only_shared_pair_and_withdrawal(client, monkeypatch):
    c = client

    async def fake(*args):
        yield "一条答复"

    monkeypatch.setattr(llm, "complete", fake)
    b = branch(c)
    send(c, b, "二氯甲烷，私有原文")
    _, answer = send(c, b, "二氯甲烷的构型")
    url = "/api/messages/" + answer["id"]
    change(c, "xu")
    assert c.get("/api/branches/" + b).status_code == 404
    assert c.patch(url, json={"shared": True}).status_code == 404
    send(c, branch(c), "二氯甲烷另一问题")
    change(c, "lin")
    c.patch(url, json={"shared": True, "vote": 1})
    change(c, "teacher")
    assert c.get("/api/preferences").status_code == 403
    assert c.get("/api/branches/" + b).status_code == 403
    r = c.get("/api/lessons/methane/report").json()
    assert len(r["shared"]) == 1 and "私有原文" not in str(r)
    assert r["topics"] == [{"name": "二氯甲烷", "count": 2}]
    assert c.put(url + "/note", json={"text": "老师补充"}).is_success
    change(c, "lin")
    assert c.get("/api/branches/" + b).json()["messages"][-1]["note"] == "老师补充"
    c.patch(url, json={"shared": False})
    change(c, "teacher")
    assert not c.get("/api/lessons/methane/report").json()["shared"]
    assert c.put(url + "/note", json={"text": "撤回后不能批注"}).status_code == 404


def test_materials_in_course_and_invalid_upload(client):
    c = client
    fields = {
        "day": "2026-12-17",
        "title": "曲线",
        "subject": "数学",
        "topics": ["切线"],
        "notes": "课堂讲义",
    }
    assert c.post("/api/lessons", json=fields).status_code == 403
    change(c, "teacher")
    lid = c.post("/api/lessons", json=fields).json()["id"]
    url = f"/api/lessons/{lid}/materials"
    doc = c.post(url, files={"file": ("exercise.md", "练习：证明".encode())}).json()
    assert doc["content"] == "练习：证明"
    assert c.post(url, files={"file": ("bad.png", b"abc")}).status_code == 415
    assert c.post(url, files={"file": ("bad.pdf", b"abc")}).status_code == 422
    change(c, "lin")
    b = branch(c)
    assert (
        c.post(
            "/api/branches/" + b + "/chat",
            json={"text": "问题", "material": doc["id"], "head": None},
        ).status_code
        == 404
    )
    _, a = send(c, branch(c, lid), "问题", doc["id"])
    assert a["sources"] == "exercise.md"


def test_deepseek_offline_then_hot_read_and_stream(client, monkeypatch):
    c = client
    b = branch(c)
    _, ans = send(c, b, "取代反应为什么需要光照？")
    assert "引发" in ans["content"] and ans["engine"] == "本地演示"
    llm.ENV_FILE.write_text(
        "DEEPSEEK_API_KEY=test-only-sentinel\nDEEPSEEK_MODEL=deepseek-flash\n",
        encoding="utf8",
    )
    real = httpx.AsyncClient

    def transport(request):
        data = json.loads(request.content)
        assert request.headers.get("authorization") == "Bearer test-only-sentinel"
        assert data["stream"] and data["model"] == "deepseek-flash"
        assert data["messages"][-1]["content"] == "继续"
        return httpx.Response(
            200,
            text='data: {"choices":[{"delta":{"reasoning_content":"not for UI"}}]}\n\ndata: {"choices":[{"delta":{"content":"正常流式回复"}}]}\n\ndata: [DONE]\n\n',
        )

    monkeypatch.setattr(
        llm.httpx,
        "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(transport), **kw),
    )
    _, reply = send(c, b, "继续")
    assert reply["content"] == "正常流式回复" and reply["engine"] == "deepseek-flash"
    assert "sentinel" not in c.get("/api/home").text
    assert c.get("/.env").status_code == 404
    assert c.get("/llm.py").status_code == 404


def test_bad_key_safe_error_keeps_question(client, monkeypatch):
    c = client
    b = branch(c)
    llm.ENV_FILE.write_text("DEEPSEEK_API_KEY=demo-key", encoding="utf8")
    real = httpx.AsyncClient
    mock = httpx.MockTransport(lambda req: httpx.Response(401, text="private provider output"))
    monkeypatch.setattr(llm.httpx, "AsyncClient", lambda **kw: real(transport=mock, **kw))
    _, reply = send(c, b, "问题需要保存")
    assert reply["status"] == "error" and "密钥验证失败" in reply["content"]
    assert "private provider" not in reply["content"]
    assert c.get(f"/api/branches/{b}").json()["messages"][0]["content"] == "问题需要保存"
