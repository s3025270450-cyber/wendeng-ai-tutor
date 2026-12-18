import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

import app as web
import llm
import storage


@pytest.fixture()
def client(monkeypatch, tmp_path):
    test_engine = create_engine("sqlite:///" + (tmp_path / "test.db").as_posix())
    original = storage.DB.kw.get("bind")
    monkeypatch.setattr(storage, "engine", test_engine)
    storage.DB.configure(bind=test_engine)
    monkeypatch.setattr(llm, "ENV_FILE", tmp_path / "isolated.env")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setattr(llm, "ENDPOINT", "https://example.invalid/chat/completions")
    try:
        with TestClient(web.app) as client:
            yield client
    finally:
        storage.DB.configure(bind=original)
        test_engine.dispose()
