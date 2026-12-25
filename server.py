"""Single-teacher trial, served behind the deployment's HTTPS reverse proxy."""

import asyncio
import ipaddress
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import uvicorn
from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse

import trial

ROOT = Path(__file__).resolve().parent
REVIEW = ROOT / "ui" / "review"


def public_ip(host):
    try:
        ip = ipaddress.IPv4Address(host)
        if ip.is_global and not ip.is_multicast:
            return str(ip)
    except ValueError:
        pass
    raise ValueError("请填写这台轻量服务器的公网 IPv4 地址，不要填写协议或端口。")


def _int_env(name, default, low, high):
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    if not raw.isdigit() or not low <= int(raw) <= high:
        raise ValueError(f"{name} 需为 {low}–{high} 的整数。")
    return int(raw)


def window():
    """有效天数与模型请求上限，首次启动时写入体验额度。"""
    return _int_env("WENDENG_DAYS", 30, 1, 365), _int_env("WENDENG_LIMIT", 300, 1, 2000)


class ServerTrial(trial.Trial):
    streaming = True

    def __init__(self, host, code, folder, lifetime=86400, limit=60, guest_code=""):
        if not re.fullmatch("[A-F0-9]{16}", code):
            raise ValueError("体验码未配置，请运行 setup.sh。")
        if guest_code and not re.fullmatch("[0-9]{6}", guest_code):
            raise ValueError("访客体验码需为六位数字。")
        self.rooms = {}
        folder.mkdir(exist_ok=True, parents=True)
        self.db = folder / "quota.sqlite"
        self.review_available = all((REVIEW / f"review.{ext}").is_file() for ext in ("js", "html"))
        # One durable budget per classroom volume. Restarts and code edits never renew it.
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS quota (id INTEGER PRIMARY KEY, expires REAL, remaining INT)"
            )
            db.execute(
                "INSERT OR IGNORE INTO quota VALUES (1, ?, ?)", (time.time() + lifetime, limit)
            )
            if guest_code:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS guest_budget (id INTEGER PRIMARY KEY, used INTEGER)"
                )
                db.execute("INSERT OR IGNORE INTO guest_budget VALUES (1, 0)")
            expires, remaining = db.execute(
                "SELECT expires, remaining FROM quota WHERE id=1"
            ).fetchone()
        super().__init__(host, code, lifetime=expires - time.time(), limit=remaining)

        self.guest_code = guest_code

    def open_room(self):
        from storage import GuestRoom

        if len(self.rooms) >= 8:
            raise HTTPException(429, "访客体验班已满，请稍后再试")
        key = secrets.token_hex(16)
        room = GuestRoom()
        room.timer = asyncio.get_running_loop().call_later(7200, self.close_room, key)
        self.rooms[key] = room
        return key

    def close_room(self, key):
        if room := self.rooms.pop(key, None):
            import extraction

            room.timer.cancel()
            for doc in room.extractions:
                job = extraction.jobs.pop(doc, None)
                if job and job.task:
                    job.task.cancel()
            room.close()

    def reserve(self):
        with self.lock, closing(sqlite3.connect(self.db)) as db, db:
            if time.monotonic() >= self.end:
                return False
            if trial.guest.get() is not None:
                if trial.guest.get().closed:
                    return False
                if (
                    not self.guest_code
                    or not db.execute(
                        "UPDATE guest_budget SET used=used+1 WHERE id=1 AND used<100"
                    ).rowcount
                ):
                    return False
            row = db.execute(
                "UPDATE quota SET remaining=remaining-1 WHERE id=1 AND remaining>0 AND expires>? RETURNING remaining",
                (time.time(),),
            ).fetchone()
            if row is None:
                db.rollback()
                return False
            self.remaining = row[0]
            return True


def create_app():
    # Select the invited mode before app builds its host and cookie middleware.
    host = public_ip(os.getenv("WENDENG_HOST", ""))
    if os.environ.get("WENDENG_PLATFORM") == "1":
        from types import SimpleNamespace

        if not os.environ.get("WENDENG_DATABASE_URL", "").startswith("postgresql+psycopg://"):
            raise RuntimeError("公开服务需要 PostgreSQL")
        trial.active = SimpleNamespace(
            host=host, streaming=True, platform=True, lifetime=604800, end=float("inf")
        )
        from app import app

        return app
    days, limit = window()
    folder = ROOT / "data"
    os.environ["WENDENG_DATABASE_URL"] = f"sqlite:///{(folder / 'trial.db').as_posix()}"
    trial.active = ServerTrial(
        host,
        os.getenv("WENDENG_CODE", ""),
        folder,
        lifetime=days * 86400,
        limit=limit,
        guest_code=os.getenv("WENDENG_GUEST_CODE", "").strip(),
    )
    from app import app, identity

    if trial.active.review_available:

        @app.get("/api/review/index.html", dependencies=[Depends(identity)])
        def review_page():
            return FileResponse(REVIEW / "review.html")

        @app.get("/api/review/review.js", dependencies=[Depends(identity)])
        def review_script():
            return FileResponse(REVIEW / "review.js", media_type="text/javascript")

    return app


if __name__ == "__main__":
    uvicorn.run(
        create_app(),
        host="0.0.0.0",
        port=8765,
        access_log=False,
        proxy_headers=False,
        log_level="warning",
    )
