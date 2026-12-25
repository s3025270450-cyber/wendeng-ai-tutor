"""0.4 release checks. Synthetic branch data and mock transports only."""

import itertools
import json
import math
from types import SimpleNamespace

import httpx
import pytest
from test_classroom import branch, change, send
from test_studio import NEW, decision
from test_teaching_flow import ask, scripted

import diagnostics
import lesson_flow
import llm
import scenes
import science
import storage
import studio

KEY = "local-test-only-" * 3
AUTH = {"X-Wendeng-Diagnostics": KEY}


def trace(c, row):
    res = c.get("/api/messages/" + row["id"] + "/decision", headers=AUTH)
    assert res.is_success
    return res.json()


def focus(*items):
    history = []
    for i, text in enumerate(items):
        if i % 2 == 0:
            history.append(SimpleNamespace(role="user", content=text, status="done"))
        else:
            history.append(
                SimpleNamespace(
                    role="assistant",
                    content="",
                    status="error" if text is None else "done",
                    vote=text,
                )
            )
    return lesson_flow.track(history, "甲烷的结构与性质")


@pytest.mark.parametrize(
    "text",
    [
        "这次我没听懂",
        "这节课我没听懂",
        "我还是不太理解",
        "我没跟上",
        "我不知道怎么问",
        "我听不懂",
        "我也说不清楚",
    ],
)
def test_vague(text):
    assert focus(text).listen
    assert focus(text, 0, "还是不知道").scaffold
    assert not focus(text, 0, "什么是动量我还是没太理解").listen


def test_streak_requires_distinct_successful_answers():
    q = "为什么甲烷是正四面体？"
    assert focus(q, 0, "没听懂", 0, "还是不懂").unresolved == 2
    assert focus(q, -1, "再说一次", -1, "换个例子").unresolved == 2
    for end in ("那为什么呢？", "我明白了", "换题，什么是动量？", "怎么计算导数？", "继续", q):
        assert focus(q, 0, "没听懂", 0, end).unresolved == 0
    assert focus(q, 0, "没懂", 1, "还是不懂").unresolved == 0
    assert focus(q, 0, "不懂", None, "没理解").unresolved == 1
    assert focus(q, None, "没懂", 0, "还是不懂").unresolved == 1
    assert focus("没听懂", -1, "不知道", -1, "还是没懂").unresolved == 0
    assert focus(q, 0, "两种，一个相邻一个对角", 0, "出一个模型演示一下让我加深理解").goal == q
    assert not focus("一点" * 1900 + "数学题").listen


def test_flash_effort_and_trace_are_request_scoped(client, monkeypatch):
    monkeypatch.setenv("WENDENG_DIAGNOSTICS_KEY", KEY)
    llm.ENV_FILE.write_text("DEEPSEEK_API_KEY=test\nDEEPSEEK_MODEL=ignored", encoding="utf8")
    calls = []
    real = httpx.AsyncClient

    def transport(request):
        data = json.loads(request.content)
        calls.append(data)
        content = (
            decision(teaching_goal="内部目标") if "response_format" in data else "先试着想一想。"
        )
        packets = [
            {"choices": [{"delta": {"reasoning_content": "never-log-this"}}]},
            {"model": "deepseek-flash", "choices": [{"delta": {"content": content}}]},
            {
                "choices": [],
                "usage": {
                    "total_tokens": 53,
                    "prompt_tokens": 31,
                    "completion_tokens": 22,
                    "completion_tokens_details": {
                        "reasoning_tokens": 17,
                        "other": "never-log-this",
                    },
                },
            },
        ]
        return httpx.Response(
            200,
            text="".join("data: " + json.dumps(p) + "\n\n" for p in packets) + "data: [DONE]\n\n",
        )

    monkeypatch.setattr(
        llm.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(transport))
    )
    b = branch(client)
    _, first = send(client, b, "为什么甲烷是正四面体？")
    _, second = send(client, b, "我还是不懂")
    raw, third = ask(client, b, "还是没弄明白")
    assert len(calls) == 6
    assert all(
        c["model"] == "deepseek-flash" and c["thinking"] == {"type": "enabled"} for c in calls
    )
    assert all(c["stream_options"]["include_usage"] for c in calls)
    assert all("reasoning_effort" not in c for c in calls[:4])
    assert all(c["reasoning_effort"] == "max" for c in calls[4:])
    assert trace(client, first)["effort"] == "default"
    assert trace(client, second)["unresolved"] == 1
    info = trace(client, third)
    assert info["effort"] == "max" and info["unresolved"] == 2 and info["focus"]["attempts"] == 2
    assert all(c["total_tokens"] == 53 and c["reasoning_tokens"] == 17 for c in info["calls"])
    assert "never-log-this" not in json.dumps(info) + raw and "内部目标" not in raw
    sibling = client.post(
        f"/api/branches/{b}/fork", json={"message": first["id"], "title": "另一路"}
    ).json()["id"]
    _, other = send(client, sibling, "还是没懂")
    assert trace(client, other)["unresolved"] == 1
    _, other = send(client, b, "换个问题，什么是动量？")
    assert trace(client, other)["effort"] == "default"
    assert all("reasoning_effort" not in c for c in calls[6:])
    assert diagnostics.current.get() is None


def test_private_decision_endpoint_and_missing_legacy(client, monkeypatch):
    monkeypatch.delenv("WENDENG_DIAGNOSTICS_KEY", raising=False)
    b = branch(client)
    _, a = send(client, b, "为什么甲烷是正四面体？")
    url = "/api/messages/" + a["id"] + "/decision"
    assert client.get(url, headers=AUTH).status_code == 403
    monkeypatch.setenv("WENDENG_DIAGNOSTICS_KEY", KEY)
    assert client.get(url).status_code == 403
    assert client.get(url, headers={"X-Wendeng-Diagnostics": "wrong"}).status_code == 403
    info = trace(client, a)
    assert info["version"] == "0.7.2" and info["lab"] == "methane"
    assert info["retrieval"]["used"] and info["retrieval"]["excluded"]
    assert "text" not in info["retrieval"]["used"][0] and not info["calls"]
    assert "teaching_strategy" not in client.get("/api/branches/" + b).text
    assert client.patch("/api/messages/" + a["id"], json={"shared": True}).is_success
    change(client, "teacher")
    assert client.get(url, headers=AUTH).status_code == 403
    assert "teaching_strategy" not in client.get("/api/lessons/methane/report").text
    change(client, "xu")
    assert client.get(url, headers=AUTH).status_code == 404
    change(client, "lin")
    with storage.DB.begin() as db:
        db.delete(db.get(storage.TeachingRecord, a["id"]))
    assert client.get(url, headers=AUTH).status_code == 404
    assert client.get("/api/branches/" + b).json()["messages"][-1]["content"] == a["content"]


def test_listen_scaffold_then_define(client):
    b = branch(client, "momentum")
    _, a = send(client, b, "这节课我没听懂")
    assert "想法" in a["content"] and "碰撞" not in a["content"] and not a["sources"]
    _, a = send(client, b, "我也说不清楚")
    assert "购物车" in a["content"] and not a["sources"]
    _, a = send(client, b, "什么是动量我还是没太理解")
    assert "p=mv" in a["content"] and "碰撞" not in a["content"] and "scene" not in a


def test_refocus_before_and_after_generation(client, monkeypatch):
    calls = scripted(
        monkeypatch,
        [
            decision(teaching_goal="讲讲二氯甲烷", demo_goal="取代反应"),
            "先看二氯甲烷的结构。",
            decision(),
            "用四个气球模拟互相推开。",
            decision(),
            "请旋转模型。",
        ],
    )
    b = branch(client)
    raw, a = ask(client, b, "为什么甲烷是正四面体？")
    assert "氯" not in raw and "价层电子对互斥" in a["content"]
    assert a["scene"]["lab"] == "methane"
    _, a = ask(client, b, "再解释一下")
    assert "scene" not in a
    _, a = ask(client, b, "出一个模型演示一下让我加深理解")
    assert a["scene"]["lab"] == "methane"
    for _, messages in calls:
        context = json.loads(messages[1]["content"])
        assert context["focus"]["goal"] == "为什么甲烷是正四面体？"
        assert "氯" not in messages[1]["content"] and "取代反应" not in messages[1]["content"]


@pytest.mark.parametrize(
    "intent,suffix", [("hint", ""), ("auto", "纯文字"), ("explain", "，不用画图")]
)
def test_no_demo_overrides(client, monkeypatch, intent, suffix):
    scripted(monkeypatch, [decision(demo_goal="能看见四个方向"), "看看碳周围。"])
    _, a = ask(client, branch(client), "为什么甲烷是正四面体？" + suffix, intent)
    assert "scene" not in a


@pytest.mark.parametrize(
    "question,course,lab",
    [
        ("两辆小车碰撞后，动量为什么守恒？", "momentum", "collision"),
        ("导数的几何意义是什么？", "derivative", "slope"),
        ("甲烷的空间结构是什么？", "methane", "methane"),
    ],
)
def test_student_and_teacher_specialist_paths(client, question, course, lab):
    _, answer = send(client, branch(client, course), question)
    assert answer["scene"]["lab"] == lab and answer["content"] != answer["scene"]["guide"]
    change(client, "teacher")
    url = f"/api/lessons/{course}/demos"
    created = client.post(url, json={"text": question})
    assert created.json()["scene"]["lab"] == lab and created.json()["engine"] == "学科计算"
    assert client.get(url).json()["saved"][0]["id"] == created.json()["id"]


@pytest.mark.parametrize("kind", list(science.GUIDES))
def test_rollback_keeps_old_scene_format_and_new_player_fields(client, kind):
    raw = scenes.laboratory(kind, conceal=True)
    with storage.DB.begin() as db:
        demo = studio.demonstration(raw, lesson_id="methane", engine="test")
        db.add(demo)
        db.flush()
        key = demo.id
    with storage.DB.begin() as db:
        demo = db.get(storage.Demonstration, key)
        base = json.loads(demo.scene)
        assert not {"lab", "conceal", "readings"}.intersection(base)
        assert all("options" not in knob for knob in base.get("controls", []))
        assert scenes.compile_scene(base)["shapes"]
        assert studio.demo_source(demo) == raw
        db.delete(demo)
    with storage.DB() as db:
        assert db.get(storage.SceneExtension, key) is None


def test_generic_scene_rollback(client):
    raw = {
        **NEW,
        "controls": [{**NEW["controls"][0], "value": 0, "step": 1, "options": ["甲", "乙"]}],
    }
    demo = studio.demonstration(raw, lesson_id="methane", engine="test")
    assert studio.demo_source(demo) == raw
    assert "options" not in json.loads(demo.scene)["controls"][0]
    old = storage.Demonstration(scene=scenes.encode(NEW))
    assert studio.demo_source(old) == NEW


def test_numeric_models_and_all_pairs():
    s = scenes.compile_scene(scenes.laboratory("methane"))
    for model, pair in itertools.product(range(2), range(6)):
        shapes, readings = science.sample(s, dict(model=model, pair=pair), 0)
        balls = [
            (s["shapes"][i], xyz[0]) for i, xyz, _ in shapes if s["shapes"][i]["kind"] == "ball"
        ]
        selected = [(o["text"], p) for o, p in balls if o["color"] == "gold"]
        assert (
            tuple(t for t, _ in selected)
            == list(itertools.combinations(("H1", "H2", "H3", "H4"), 2))[pair]
        )
        a, b = [v for _, v in selected]
        assert math.dist(a, b) == pytest.approx(
            4.4 * math.sin(math.radians(readings[0] / 2)), abs=0.0001
        )
        if not model:
            assert readings[0] == pytest.approx(109.471, abs=0.001)
    s = scenes.compile_scene(scenes.laboratory("collision"))
    for m, e, p in itertools.product(
        (0.5, 1, 1.5, 2, 2.5, 3), (0, 0.25, 0.5, 0.75, 1), (0.59, 0.6, 0.61, 1)
    ):
        values = dict(m=m, e=e)
        frame = science.sample(s, values, p)
        science.check_lab(s, values, p, frame)
        assert frame[1][-1] <= m / 2 + 0.001
    s = scenes.compile_scene(scenes.laboratory("slope"))
    for a in (-1.6, 0, 0.25, 1):
        _, (sec, tan) = science.sample(s, dict(a=a, b=1), 1)
        assert tan == 2 * a and sec - tan == pytest.approx(0.01)


def test_invalid_numeric_control_and_angle():
    bad = {**NEW, "shapes": [{"kind": "ball", "points": [["a-a", 0]]}]}
    with pytest.raises(ValueError, match="未改变"):
        science.verify(scenes.compile_scene(bad))
    bad["shapes"][0]["points"] = [["1/(a-0.5)", 0]]
    with pytest.raises(ValueError):
        science.verify(scenes.compile_scene(bad))
    wrong = scenes.laboratory("methane")
    wrong["readings"][0]["value"] = 90
    with pytest.raises(ValueError, match="键角"):
        science.verify(scenes.compile_scene(wrong))


def test_source_scope_and_no_zero_score():
    files = [
        SimpleNamespace(id="a", title="甲", content="第 1 页\n\n动量\n\n第 2 页\n\n外力"),
        SimpleNamespace(id="b", title="乙", content="动量"),
    ]
    assert not lesson_flow.retrieve(files, "模型演示")[0]
    assert not lesson_flow.retrieve(files, "动量", "a", listen=True)[0]
    refs, _ = lesson_flow.retrieve(files, "第 2 页", "a")
    assert len(refs) == 1 and refs[0]["title"] == "甲" and "外力" in refs[0]["text"]


def test_correcting_an_unwanted_topic_and_custom_conditions():
    assert lesson_flow.topic("别再讲二氯甲烷，只问甲烷为什么是正四面体", "甲烷") == "methane"
    assert not science.request_kind("画出 y=sin(x) 的切线")
    assert not science.request_kind("二维斜碰撞")
    assert not science.request_kind("甲烷和乙烷的结构比较")
    assert not science.request_kind("圆的切线长")


def test_static_clock_and_extremely_small_model():
    raw = {**NEW, "dimension": 3, "span": 1000}
    assert 1 < science.verify(scenes.compile_scene(raw)) < 12
    still = dict(
        title="静止的球", guide="按播放按钮", shapes=[dict(kind="ball", points=[["t-t", 0]])]
    )
    with pytest.raises(ValueError, match="播放"):
        science.verify(scenes.compile_scene(still))


def test_recorded_clarification_not_a_failed_explanation(client, monkeypatch):
    monkeypatch.setenv("WENDENG_DIAGNOSTICS_KEY", KEY)
    scripted(
        monkeypatch,
        [
            decision("clarify", confusion_clear=False),
            "你记得什么？",
            decision("clarify", confusion_clear=False),
            "比如推车的时候，你的手有什么感觉？",
        ],
    )
    b = branch(client, "momentum")
    _, first = send(client, b, "嗯……")
    client.patch("/api/messages/" + first["id"], json={"vote": -1})
    _, second = send(client, b, "我没听懂")
    record = trace(client, second)
    assert record["focus"]["scaffold"] and record["focus"]["attempts"] == 0
    assert record["unresolved"] == 0


def test_error_has_minimal_record_and_no_private_provider_body(client, monkeypatch):
    monkeypatch.setenv("WENDENG_DIAGNOSTICS_KEY", KEY)
    monkeypatch.setattr(llm, "settings", lambda: ("fake", llm.MODEL))
    real = httpx.AsyncClient
    transport = httpx.MockTransport(lambda _: httpx.Response(401, text="private-provider-body"))
    monkeypatch.setattr(llm.httpx, "AsyncClient", lambda **kw: real(transport=transport))
    _, row = send(client, branch(client), "什么是动量")
    record = trace(client, row)
    assert record["status"] == "error" and record["calls"][0]["status"] == "error"
    assert "private-provider-body" not in json.dumps(record)


def test_explicit_other_subject_ends_streak():
    f = focus("为什么甲烷是正四面体？", 0, "没听懂", 0, "那什么是速度？")
    assert f.kind == "" and f.goal == "那什么是速度？" and f.unresolved == 0
    assert focus("甲烷这节课我没听懂").listen
    assert not focus("什么是动量？这节课我没听懂").listen


def test_clear_question_is_not_forced_to_clarify(client, monkeypatch):
    scripted(monkeypatch, [decision("clarify", confusion_clear=False), "碳周围有四对成键电子。"])
    _, row = send(client, branch(client), "为什么甲烷是正四面体？")
    assert row["scene"]["lab"] == "methane" and "成键电子" in row["content"]
