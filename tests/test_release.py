"""Exercise release bookkeeping without Docker, credentials or real databases."""

import json
from pathlib import Path

import pytest

from deploy import release


@pytest.fixture
def transitions(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    release.STATE.mkdir()
    release.CONFIG.write_text("    image: wendeng-trial:old\n")
    monkeypatch.setattr(release, "running", lambda: ("old", Path("volume")))
    monkeypatch.setattr(release, "run", lambda *args: "127.0.0.1")
    monkeypatch.setattr(
        release, "pin", lambda image: {"id": image, "tag": "wendeng-trial:" + image}
    )
    steps = []
    monkeypatch.setattr(release, "snapshot", lambda *args: steps.append("backup"))
    monkeypatch.setattr(release, "activate", lambda config, target, ip: steps.append(target["id"]))
    return steps


def test_release_and_noop_preserve_the_actual_previous_image(transitions):
    release.switch("new")
    assert transitions == ["backup", "new"]
    release.switch("old")
    assert transitions == ["backup", "new"]
    assert json.loads(release.PREVIOUS.read_text())["id"] == "old"


def test_failed_backup_never_restarts_the_app(transitions, monkeypatch):
    def failed(*args):
        raise RuntimeError("backup failed")

    monkeypatch.setattr(release, "snapshot", failed)
    with pytest.raises(RuntimeError, match="backup failed"):
        release.switch("new")
    assert not transitions and not release.PREVIOUS.exists()


def test_failed_release_switches_back_without_restoring_data(transitions, monkeypatch):
    release.PREVIOUS.write_text('{"id":"older"}')

    def fail_first(config, target, ip, *, stop_timeout=90):
        transitions.append(target["id"])
        if target["id"] == "new":
            raise RuntimeError("unhealthy")
        assert stop_timeout == 10

    monkeypatch.setattr(release, "activate", fail_first)
    with pytest.raises(RuntimeError, match="unhealthy"):
        release.switch("new")
    assert transitions == ["backup", "new", "old"]
    assert json.loads(release.PREVIOUS.read_text())["id"] == "older"
