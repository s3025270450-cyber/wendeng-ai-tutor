import io
import json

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
