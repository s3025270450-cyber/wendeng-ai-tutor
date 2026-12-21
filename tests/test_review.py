"""Exercise the real planning graph, substituting only the model transport."""

import asyncio
import json

import pytest

import llm
import review
import trial


def test_comparison(monkeypatch, tmp_path):
    monkeypatch.setattr(review, "REVIEWS", tmp_path)
    monkeypatch.setattr(llm, "settings", lambda: ("test-only-key", "same-model"))
    calls = []

    async def fake(messages, key, model, mode):
        assert trial.charge()
        assert key == "test-only-key" and model == "same-model"
        calls.append((mode, messages))
        if mode == "plan":
            yield json.dumps(
                dict(
                    confusion_clear=True,
                    response_depth="guided",
                    teaching_goal="不公开的教学计划",
                    teaching_strategy="引导",
                ),
                ensure_ascii=False,
            )
        elif mode == "baseline":
            yield "直接"
            yield "答疑"
        else:
            yield "你接下来会怎么做？后面这句不显示。"

    monkeypatch.setattr(llm, "complete", fake)
    batch = asyncio.run(review.generate())
    assert trial.active is None
    assert batch["requests"] == 12 and batch["limit"] == 20
    public = review.public_data(batch)
    assert [r["side"] for r in batch["rows"]].count("A") == 2
    for i, item in enumerate(public["items"]):
        baseline, plan, reply = calls[i * 3 : i * 3 + 3]
        assert baseline[1][1:] == plan[1][1:]
        assert baseline[1][2:] == reply[1][2:]
        assert item["style"] in baseline[1][0]["content"]
        assert batch["cases"][i]["focus"] not in json.dumps(calls, ensure_ascii=False)
        side = batch["rows"][i]["side"]
        assert item["B" if side == "A" else "A"]["text"] == "直接答疑"
        assert item[side]["text"].endswith("？") == (item["style"] != "直接讲解")
    assert public["items"][1]["history"] != public["items"][3]["history"]
    assert public["items"][1]["question"] == public["items"][3]["question"]
    assert calls[0][1][1:] == calls[6][1][1:]
    text = json.dumps(public, ensure_ascii=False)
    for secret in [
        "不公开的教学计划",
        "same-model",
        "test-only-key",
        '"side"',
        '"depth"',
        '"focus"',
    ]:
        assert secret not in text
    assert "test-only-key" not in (tmp_path / batch["id"] / "private.json").read_text(
        encoding="utf8"
    )


def test_preview_offline_and_live_fails_closed(monkeypatch, tmp_path):
    monkeypatch.setattr(review, "REVIEWS", tmp_path)
    monkeypatch.setattr(llm, "settings", lambda: pytest.fail("离线练习不读取密钥"))
    batch = asyncio.run(review.generate(preview=True))
    assert batch["requests"] == 0 and review.public_data(batch)["preview"]
    monkeypatch.setattr(llm, "settings", lambda: ("", "fake"))
    with pytest.raises(llm.ModelError):
        asyncio.run(review.generate())
    batch["rows"] = []
    with pytest.raises(ValueError):
        review.public_data(batch)


def test_partial_batch_is_private(monkeypatch, tmp_path):
    monkeypatch.setattr(review, "REVIEWS", tmp_path)
    monkeypatch.setattr(llm, "settings", lambda: ("fake", "fake"))

    async def fail(*args):
        assert trial.charge()
        raise llm.ModelError("中断")
        yield

    monkeypatch.setattr(llm, "complete", fail)
    with pytest.raises(llm.ModelError):
        asyncio.run(review.generate())
    assert trial.active is None
    saved = review.read(next(tmp_path.glob("*/private.json")))
    assert not saved["rows"] and saved["requests"] == 1
    with pytest.raises(ValueError):
        review.public_data(saved)


def sample_batch():
    bank = review.read(review.CASES)
    rows = [
        review.make_row(
            case,
            review.inputs(case, bank["lessons"]),
            "A" if i % 2 == 0 else "B",
            review.preview_pair(),
        )
        for i, case in enumerate(bank["cases"][:4])
    ]
    batch = dict(
        id="a" * 16, preview=False, rows=rows, total=4, requests=12, model="fake", version="test"
    )
    data = dict(
        id=batch["id"],
        marks=[
            {"A": ["未见问题"], "B": ["缺少依据"], "choice": "A", "note": "可沿着想法推"},
            {"A": ["学科错误"], "B": ["未见问题"], "choice": "B", "note": ""},
            {"A": ["未见问题"], "B": ["未见问题"], "choice": "both", "note": ""},
            {"A": ["待核实"], "B": ["学科错误"], "choice": "neither", "note": ""},
        ],
    )
    return batch, data


def test_report_deblinds_by_case(monkeypatch, tmp_path):
    monkeypatch.setattr(review, "REVIEWS", tmp_path)
    batch, data = sample_batch()
    folder = review.directory(batch["id"])
    folder.mkdir()
    review.save(folder / "private.json", batch)
    path = tmp_path / "feedback.json"
    review.save(path, data)
    result = review.report(path).read_text(encoding="utf-8-sig")
    assert "问灯 2　单次答疑 0　都可以 1　都需修改 1" in result
    assert "第 2 组　A（单次答疑）　学科错误" in result
    assert "第 4 组　B（问灯）　学科错误" in result
    assert "可沿着想法推" in result
    batch["rows"][1]["public"]["B"]["scene"] = {"title": "有演示"}
    summary = review.summarize(batch, data)
    assert "文字比较　3 组" in summary and "演示相关单列　第 2 组（问灯）" in summary


@pytest.mark.parametrize(
    "bad",
    [
        {"id": "../"},
        {"marks": []},
        {"A": []},
        {"A": ["未见问题", "学科错误"]},
        {"B": ["未知"]},
        {"choice": "C"},
        {"note": "长" * 601},
    ],
)
def test_bad_feedback_rejected(bad):
    batch, data = sample_batch()
    if "id" in bad or "marks" in bad:
        data.update(bad)
    else:
        data["marks"][0].update(bad)
    with pytest.raises(ValueError):
        review.summarize(batch, data)
    with pytest.raises(ValueError):
        review.directory("../")


def test_every_case_builds_and_positions_balance():
    bank = review.read(review.CASES)
    for case in bank["cases"]:
        assert case["intent"] in review.STYLES
        messages = review.inputs(case, bank["lessons"])
        assert messages[-1]["content"] == case["question"]
        assert case["focus"] not in json.dumps(messages, ensure_ascii=False)
    for n in range(1, 12):
        sides = review.positions(n)
        assert len(sides) == n and abs(sides.count("A") - sides.count("B")) <= 1


def test_published_and_mobile_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(review, "REVIEWS", tmp_path)
    batch, data = sample_batch()
    batch["version"] = review.pedagogy.VERSION
    folder = review.directory(batch["id"])
    folder.mkdir()
    review.save(folder / "private.json", batch)
    page = folder / "化学答疑评审.html"
    page.write_text('<script type="application/json" id="batch">{}</script>', encoding="utf8")
    with pytest.raises(ValueError):
        review.published_review(batch["id"])
    public = review.public_data(batch)
    page.write_text(
        '<script type="application/json" id="batch">' + json.dumps(public) + "</script>",
        encoding="utf8",
    )
    assert review.published_review(batch["id"]) == public
    data["marks"][1]["choice"] = "unsure"
    result = review.report_data(json.loads(json.dumps(data)))
    assert "暂难判断 1" in result.read_text(encoding="utf-8-sig")
