"""Offline tests for the single-teacher deployment. No provider key or network."""

import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import server
from server import ServerTrial

CODE = "0123456789ABCDEF"


@pytest.mark.parametrize(
    "host",
    ["", "localhost", "127.0.0.1", "10.0.0.1", "8.8.8.8:80", "https://example.com", "224.0.0.1"],
)
def test_server_requires_bare_public_ip(host):
    with pytest.raises(ValueError):
        server.public_ip(host)


def test_window_comes_from_env(monkeypatch):
    monkeypatch.delenv("WENDENG_DAYS", raising=False)
    monkeypatch.delenv("WENDENG_LIMIT", raising=False)
    assert server.window() == (30, 300)
    monkeypatch.setenv("WENDENG_DAYS", "7")
    monkeypatch.setenv("WENDENG_LIMIT", "80")
    assert server.window() == (7, 80)
    for bad in ("0", "366", "abc", "-1", "1.5"):
        monkeypatch.setenv("WENDENG_DAYS", bad)
        with pytest.raises(ValueError):
            server.window()
    monkeypatch.setenv("WENDENG_DAYS", "7")
    monkeypatch.setenv("WENDENG_LIMIT", "2001")
    with pytest.raises(ValueError):
        server.window()


def test_invite_is_not_reset_when_restarted_or_changing_code(tmp_path):
    with pytest.raises(ValueError):
        ServerTrial("example.test", "", tmp_path)
    original = ServerTrial("example.test", CODE, tmp_path, lifetime=30, limit=2)
    assert original.reserve()
    restarted = ServerTrial("example.test", "A" * 16, tmp_path)
    assert abs(restarted.end - original.end) < 1
    assert restarted.remaining == 1
    assert restarted.reserve()
    assert not original.reserve() and not restarted.reserve()


def test_concurrent_requests_share_one_limit(tmp_path):
    sessions = [ServerTrial("example.test", CODE, tmp_path, limit=6) for _ in range(3)]
    with ThreadPoolExecutor(max_workers=5) as pool:
        assert sum(pool.map(lambda i: sessions[i % 3].reserve(), range(16))) == 6


def test_expiration_survives_restart(tmp_path, monkeypatch):
    ServerTrial("example.test", CODE, tmp_path)
    tomorrow = time.time() + 86401
    monkeypatch.setattr(server.time, "time", lambda: tomorrow)
    restarted = ServerTrial("example.test", CODE, tmp_path)
    assert restarted.end < time.monotonic()
    assert not restarted.reserve()


def test_server_entry_with_review(tmp_path):
    # Mirror production import order, isolated from the local app and DB test fixtures.
    script = """
import os, sys, time
from pathlib import Path
from fastapi.testclient import TestClient
import server
import llm
root = Path(sys.argv[1])
server.ROOT = root
server.REVIEW = root
llm.ENV_FILE = root / "empty.env"
os.environ.pop('DEEPSEEK_API_KEY', None)
os.environ['WENDENG_HOST'] = '8.8.8.8'
os.environ['WENDENG_CODE'] = '0123456789ABCDEF'
os.environ['WENDENG_DAYS'] = '3'
os.environ['WENDENG_GUEST_CODE'] = '123456'
os.environ['WENDENG_LIMIT'] = '5'
for suffix in ('html','js'):
    (root / ('review.' + suffix)).write_text('fixture')
origin = 'https://8.8.8.8'
with TestClient(server.create_app(), base_url=origin, headers={'origin':origin}) as c:
    import trial
    assert trial.active.remaining == 5
    assert 3 * 86400 - 10 < trial.active.end - time.monotonic() <= 3 * 86400
    assert c.get('/api/home').status_code == 401
    assert c.get('/api/review/index.html').status_code == 401
    assert c.get('/api/review/review.js').status_code == 401
    assert c.post('/api/enter', json={'code':os.environ['WENDENG_CODE']}).is_success
    assert c.get('/api/home').json()['review_available']
    assert c.get('/api/home').json()['me'] == 'teacher'
    assert c.get('/api/review/index.html').text == 'fixture'
    assert c.get('/api/review/review.js').headers['cache-control'] == 'no-store'
    assert c.post('/api/demo/lin').is_success
    branch = c.post('/api/lessons/methane/branches').json()['id']
    response = c.post('/api/branches/'+branch+'/chat', json={'text':'我没懂', 'head':None})
    assert 'text/event-stream' in response.headers['content-type'] and 'done' in response.text
    assert c.post('/api/leave').is_success
    assert c.get('/api/review/index.html').status_code == 401
    assert c.post('/api/enter', json={'code':'123456'}).is_success
    guest = c.get('/api/home').json()
    assert guest['guest'] and guest['me'] == 'lin' and not guest['review_available']
    assert c.get('/api/review/index.html').status_code == 403
    assert c.get('/api/branches/'+branch).status_code == 404
    assert c.post('/api/preferences', json={'scope':'math','value':'isolated'}).is_success
    assert c.get('/api/preferences').json()[0]['value'] == 'isolated'
    guestbranch = c.post('/api/lessons/methane/branches').json()['id']
    answer = c.post('/api/branches/'+guestbranch+'/chat', json={'text':'hello', 'head':None})
    assert 'done' in answer.text and c.get('/api/branches/'+guestbranch).is_success
    assert c.post('/api/demo/teacher').is_success
    created = c.post('/api/lessons', json={'title':'demo','subject':'math','day':'2026-12-10'}).json()['id']
    assert c.get('/api/lessons/'+created).is_success
    saved = dict(c.cookies)
    c.cookies.clear()
    assert c.post('/api/enter', json={'code':'123456'}).is_success
    assert c.get('/api/preferences').json() == []
    assert c.get('/api/lessons/'+created).status_code == 404
    assert c.get('/api/branches/'+guestbranch).status_code == 404
    assert c.post('/api/leave').is_success
    assert len(trial.active.rooms) == 1
    c.cookies.update(saved)
    assert c.get('/api/lessons/'+created).is_success
    assert c.post('/api/leave').is_success
    assert not trial.active.rooms
    c.cookies.clear()
    c.cookies.update(saved)
    assert c.get('/api/home').status_code == 401
    c.cookies.clear()
    assert c.post('/api/enter', json={'code':os.environ['WENDENG_CODE']}).is_success
    assert not c.get('/api/home').json()['guest']
    assert c.post('/api/demo/lin').is_success
    assert c.get('/api/branches/'+branch).is_success
    assert c.get('/api/branches/'+guestbranch).status_code == 404
    assert c.get('/api/preferences').json() == []
    assert c.get('/api/lessons/'+created).status_code == 404
assert (root / 'data/trial.db').exists()
"""
    subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        cwd=Path(__file__).resolve().parents[1],
        check=True,
        timeout=45,
    )


def test_guest_budget_is_shared_and_durable(tmp_path):
    import trial

    owner = ServerTrial("example.test", CODE, tmp_path, limit=150)
    assert not owner.login("123456") and not owner.login("")
    guest = ServerTrial("example.test", CODE, tmp_path, guest_code="123456")
    from types import SimpleNamespace

    token = trial.guest.set(SimpleNamespace(closed=False))
    try:
        assert all(guest.reserve() for _ in range(100))
        restarted = ServerTrial("example.test", CODE, tmp_path, guest_code="123456")
        assert not restarted.reserve() and restarted.remaining == 50
    finally:
        trial.guest.reset(token)
    assert restarted.reserve() and restarted.remaining == 49
