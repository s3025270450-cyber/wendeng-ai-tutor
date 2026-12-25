import asyncio
import io
import json
import threading
import time

import pytest
from PIL import Image

import llm


def switch(c, who):
    assert c.post("/api/demo/" + who).is_success


def upload(c, private=False, name="sheet.pdf", data=None):
    switch(c, "teacher")
    if data is None:
        stream = io.BytesIO()
        a, b = (Image.new("RGB", (180, 120), color) for color in ("red", "blue"))
        a.save(stream, format="PDF", save_all=True, append_images=[b])
        data = stream.getvalue()
    return c.post(
        "/api/lessons/methane/materials",
        files={"file": (name, data)},
        data={"private": str(private)},
    )


def ask(c, key, page=None):
    switch(c, "lin")
    b = c.post("/api/lessons/methane/branches").json()["id"]
    route = "/api/branches/" + b
    response = c.post(
        route + "/chat",
        json={
            "head": None,
            "material": key,
            "material_page": page,
            "text": "图中速度方向怎么理解？",
        },
    )
    return route, response


def test_scans_keep_real_pages_and_no_raw_file(client):
    c = client
    result = upload(c)
    assert result.status_code == 200, result.text
    doc = result.json()
    assert len(doc["pages"]) == 2 and "original" not in doc
    base = "/api/materials/" + doc["id"] + "/pages/"
    assert c.post(base + "1/recognize").status_code == 409
    switch(c, "lin")
    for page, channel in [(1, 0), (2, 2)]:
        r = c.get(base + str(page))
        assert r.headers["cache-control"] == "no-store"
        assert r.headers["content-type"] == "image/jpeg"
        assert Image.open(io.BytesIO(r.content)).getpixel((40, 40))[channel] > 220
    assert c.get(base + "3").status_code == 404
    assert c.post(base + "1/recognize").status_code == 403
    assert c.put(base + "1", json={"text": "x", "revision": 1}).status_code == 403
    assert ask(c, doc["id"], 1)[1].status_code == 409


def test_private_files_never_reach_student(client):
    c = client
    doc = upload(c, True).json()
    key = doc["id"]
    upload(c, True, "secret.txt", b"secret")
    base = "/api/materials/" + key + "/pages/1"
    assert c.get(base).is_success
    assert "secret" in c.get("/api/lessons/methane").text
    switch(c, "lin")
    assert key not in c.get("/api/lessons/methane").text
    assert "secret" not in c.get("/api/lessons/methane").text
    assert c.get(base).status_code == 404
    for p in (None, 1):
        assert ask(c, key, p)[1].status_code == 404


def fake_vision(monkeypatch):
    calls = []
    monkeypatch.setattr(llm, "settings", lambda: ("fake", "deepseek-flash"))

    async def fake(messages, key, model, mode):
        calls.append((mode, messages))
        yield {"transcribe": "速度方向向右【看不清】", "plan": "{}"}.get(mode, "指向右边")

    monkeypatch.setattr(llm, "complete", fake)
    return calls


def test_review_then_retrieve_by_page(client, monkeypatch):
    c = client
    calls = fake_vision(monkeypatch)
    doc = upload(c).json()
    key = doc["id"]
    page = f"/api/materials/{key}/pages/2"
    result = c.post(page + "/recognize")
    assert result.json()["text"].endswith("【看不清】")
    assert "data:image/jpeg;base64," in str(calls)
    assert "【看不清】" not in c.get("/api/lessons/methane").text
    body = {"text": "第 9 页是假页码\n\n速度方向向右", "revision": 1}
    r = c.put(page, json=body)
    assert r.json()["revision"] == 2 and r.json()["pages"][1]["checked"]
    assert c.put(page, json=body).status_code == 409
    calls.clear()
    route, r = ask(c, key)
    assert "速度方向向右" in str(calls) and "base64" not in str(calls)
    assert r.is_success and '"type": "done"' in r.text
    answer = c.get(route).json()["messages"][-1]
    assert answer["citations"] == [dict(document=key, title="sheet.pdf", page=2)]


def test_student_attaches_only_current_page(client, monkeypatch):
    calls = fake_vision(monkeypatch)
    key = upload(client).json()["id"]
    route, r = ask(client, key, 2)
    assert r.is_success, r.text
    assert len(calls) == 2 and "base64" not in str(calls[0])
    content = calls[-1][1][-1]["content"]
    assert content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert "base64" not in r.text
    answer = client.get(route).json()["messages"][-1]
    assert answer["citations"][0]["page"] == 2
    assert "base64" not in json.dumps(answer)
    assert ask(client, key, 3)[1].status_code == 404
    branch = client.post("/api/lessons/momentum/branches").json()["id"]
    assert (
        client.post(
            "/api/branches/" + branch + "/chat",
            json={"head": None, "material": key, "material_page": 1, "text": "看看此图"},
        ).status_code
        == 404
    )


@pytest.mark.parametrize("ext", ["jpeg", "png", "webp"])
def test_photo(client, ext):
    data = io.BytesIO()
    Image.new("RGB", (80, 100), "white").save(data, format=ext)
    result = upload(client, name="note." + ext, data=data.getvalue())
    assert result.is_success, result.text
    assert result.json()["kind"] == "photo"
    assert client.get("/api/materials/" + result.json()["id"] + "/pages/1").is_success


def test_page_requires_explicit_sharing_and_respects_bounds(client):
    switch(client, "teacher")
    stream = io.BytesIO()
    Image.new("RGB", (110, 160), "white").save(stream, format="PNG")
    r = client.post(
        "/api/lessons/methane/materials", files={"file": ("page.png", stream.getvalue())}
    )
    assert r.json()["private"] is True
    assert client.get("/api/materials/" + r.json()["id"] + "/pages/0").status_code == 404
    assert upload(client, name="blank.txt", data=b"  ").status_code == 422
    assert upload(client, name="big.txt", data=b"a" * 160001).status_code == 413


def test_text_pdf_still_searchable_and_original_available(client, monkeypatch):
    # Minimal, local, text-only PDF with a real xref table.
    stream = b"BT /F1 18 Tf 12 90 Td (velocity direction) Tj ET"
    items = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 120] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
    ]
    data = b"%PDF-1.4\n"
    index = b"xref\n0 6\n0000000000 65535 f \n"
    for i, obj in enumerate(items, 1):
        index += b"%010d 00000 n \n" % len(data)
        data += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    data += index + b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n" % len(data) + b"%%EOF\n"
    doc = upload(client, data=data).json()
    assert doc["pages"][0]["text"] == "velocity direction"
    switch(client, "lin")
    assert client.get("/api/materials/" + doc["id"] + "/pages/1").is_success
    calls = fake_vision(monkeypatch)
    b = client.post("/api/lessons/methane/branches").json()["id"]
    result = client.post(
        f"/api/branches/{b}/chat", json={"text": "velocity 是什么？", "head": None}
    )
    assert "velocity direction" in str(calls)
    assert '"citations"' in result.text and doc["id"] in result.text


def wait_for_batch(client, url):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        data = client.get(url).json()
        if not data["running"]:
            return data
        time.sleep(0.02)
    pytest.fail("batch did not finish")


def test_batch_drafts_are_durable_and_teacher_only(client, monkeypatch):
    calls = fake_vision(monkeypatch)
    c = client
    key = upload(c).json()["id"]
    base = "/api/materials/" + key
    url = base + "/batch"
    assert c.put(base + "/pages/1", json={"text": "教师校对", "revision": 1}).is_success
    assert c.post(url, json={"revision": 1}).status_code == 409
    assert c.post(url, json={"revision": 2}).is_success
    saved = wait_for_batch(c, url)["file"]
    assert saved["pages"][0] == {"text": "教师校对", "checked": True}
    assert "看不清" in saved["pages"][1]["draft"]
    assert saved["revision"] == 3 and len(calls) == 1
    assert c.post(url, json={"revision": 3}).is_success and len(calls) == 1
    switch(c, "lin")
    for method, path in [("get", ""), ("post", ""), ("post", "/confirm"), ("post", "/stop")]:
        assert c.request(method, url + path, json={"revision": 3}).status_code == 403
    assert "看不清" not in c.get("/api/lessons/methane").text
    calls.clear()
    ask(c, key)
    assert "看不清" not in str(calls)
    switch(c, "teacher")
    assert c.post(url + "/confirm", json={"revision": 2}).status_code == 409
    assert c.post(url + "/confirm", json={"revision": 3}).is_success
    switch(c, "lin")
    assert "看不清" in c.get("/api/lessons/methane").text


def test_stop_and_resume_no_duplicate_cost(client, monkeypatch):
    c = client
    key = upload(c).json()["id"]
    url = f"/api/materials/{key}/batch"
    monkeypatch.setattr(llm, "settings", lambda: ("mock", "deepseek-flash"))
    began = threading.Event()
    resume = threading.Event()
    requests = []

    async def step(*args):
        requests.append(1)
        began.set()
        while not resume.is_set():
            await asyncio.sleep(0.01)
        yield "草稿"

    monkeypatch.setattr(llm, "complete", step)
    assert c.post(url, json={"revision": 1}).is_success
    try:
        assert began.wait(4)
        assert c.post(url, json={"revision": 1}).json()["running"]
        assert c.delete("/api/lessons/methane/materials/" + key).status_code == 409
        assert c.post(url + "/stop").json()["stopping"]
    finally:
        resume.set()
    data = wait_for_batch(c, url)
    assert len(requests) == 1 and data["file"]["revision"] == 2
    assert c.post(url, json={"revision": 2}).is_success
    assert all("draft" in p for p in wait_for_batch(c, url)["file"]["pages"])
    assert len(requests) == 2


def test_batch_service_failure_resume(client, monkeypatch):
    c = client
    doc = upload(c).json()
    url = "/api/materials/" + doc["id"] + "/batch"
    assert c.post(url, json={"revision": 1}).status_code == 409
    fake_vision(monkeypatch)

    async def broken(*args):
        raise llm.ModelError("额度不足")
        yield

    monkeypatch.setattr(llm, "complete", broken)
    c.post(url, json={"revision": 1})
    result = wait_for_batch(c, url)
    assert result["errors"] == {"1": "额度不足"}
    calls = fake_vision(monkeypatch)
    c.post(url, json={"revision": 1})
    assert wait_for_batch(c, url)["errors"] == {} and len(calls) == 2


@pytest.mark.parametrize("kind", ["pdf", "private", "txt"])
def test_delete_material_lesson_boundary_and_roles(client, kind):
    c = client
    doc = (
        upload(c, kind == "private")
        if kind != "txt"
        else upload(c, name="exercise.txt", data=b"example")
    ).json()
    key = doc["id"]
    url = "/api/lessons/methane/materials/" + key
    assert c.delete(url.replace("methane", "momentum")).status_code == 404
    switch(c, "lin")
    assert c.delete(url).status_code == 403
    switch(c, "teacher")
    assert c.delete(url).is_success
    assert c.delete(url).status_code == 404
    assert key not in c.get("/api/lessons/methane").text
    assert c.get("/api/materials/" + key + "/pages/1").status_code == 404
    assert ask(c, key)[1].status_code == 404


def test_image_identification_is_not_generic_clarification(client, monkeypatch):
    calls = fake_vision(monkeypatch)
    key = upload(client).json()["id"]
    switch(client, "xu")
    b = client.post("/api/lessons/methane/branches").json()["id"]
    r = client.post(
        f"/api/branches/{b}/chat",
        json={
            "text": "ppt中这个模型图片你能看到吗？是什么？",
            "head": None,
            "material": key,
            "material_page": 1,
        },
    )
    assert r.is_success and calls[-1][0] == "explain"
    assert calls[-1][1][-1]["content"][1]["type"] == "image_url"
    assert client.get(f"/api/branches/{b}").json()["messages"][-1]["citations"][0]["image"]


def test_large_batch_checkpoint_manual_override_and_delete(client, monkeypatch):
    from storage import DB, Handout, RecognitionDrafts

    c = client
    calls = fake_vision(monkeypatch)
    data = io.BytesIO()
    image = Image.new("RGB", (24, 32), "white")
    image.save(data, format="PDF", save_all=True, append_images=[image] * 79)
    doc = upload(c, data=data.getvalue()).json()
    key = doc["id"]
    url = "/api/materials/" + key
    assert len(doc["pages"]) == 80
    # Skip rescaling 80 identical scans; the rendering path has separate coverage.
    monkeypatch.setattr("handouts.render", lambda *_: b"page")
    c.post(url + "/batch", json={"revision": 1})
    progress = wait_for_batch(c, url + "/batch")
    assert len(calls) == 80 and progress["file"]["revision"] == 81
    with DB() as db:
        assert len(db.get(RecognitionDrafts, key).items) == 80
        assert all("draft" not in page for page in db.get(Handout, key).pages)
    revised = c.put(url + "/pages/42", json={"text": "教师更正", "revision": 81}).json()
    assert revised["pages"][41] == {"text": "教师更正", "checked": True}
    assert sum("draft" in page for page in revised["pages"]) == 79
    assert c.delete("/api/lessons/methane/materials/" + key).is_success
    with DB() as db:
        assert not db.get(RecognitionDrafts, key) and not db.get(Handout, key)


def test_incomplete_plan_for_actual_attachment(client, monkeypatch):
    c = client
    key = upload(c).json()["id"]
    switch(c, "xu")
    monkeypatch.setattr(llm, "settings", lambda: ("fake", "deepseek-flash"))

    async def fake(messages, key, model, mode):
        if mode == "plan":
            yield json.dumps(
                dict(
                    confusion_clear=False,
                    response_depth="clarify",
                    teaching_strategy="图片未传入",
                    teaching_goal="请学生描述",
                )
            )
        else:
            assert messages[-1]["content"][1]["type"] == "image_url"
            assert "图片未传入" not in str(messages)
            yield mode

    monkeypatch.setattr(llm, "complete", fake)
    route, r = ask(c, key, 2)
    assert r.is_success and c.get(route).json()["messages"][-1]["content"] == "explain"


def test_overview_samples_pages_within_selected_material():
    from types import SimpleNamespace

    from lesson_flow import retrieve

    materials = [
        SimpleNamespace(id=k, title=k, pages=[{"text": f"{k} {i}"} for i in range(10)])
        for k in ("A", "B")
    ]
    excerpts, _ = retrieve(materials, "这一节最重要的概念是什么？", selected="B")
    assert [e["page"] for e in excerpts] == [1, 4, 7, 10]
    assert all(e["document"] == "B" for e in excerpts)
    assert not retrieve(materials, "完全无关的问题")[0]
    assert not retrieve(materials, "这一节最重要的概念是什么？", selected="missing")[0]
