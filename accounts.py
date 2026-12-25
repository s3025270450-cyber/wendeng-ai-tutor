"""0.5.5 account and platform endpoints. Only loaded for the PostgreSQL service."""

import asyncio
import hashlib
import hmac
import os
import re
import secrets
import smtplib
import ssl
import time
from collections import OrderedDict
from datetime import date
from email.message import EmailMessage
from pathlib import Path
from threading import BoundedSemaphore
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from hubdb import (
    allowance,
    clean,
    count,
    engine,
    one,
    principal,
    scope,
    seed,
    sql,
    today,
    uid,
    usage,
)

router = APIRouter(prefix="/api")
OPEN = {
    "/api/auth/guest",
    "/api/auth/register",
    "/api/auth/login",
    "/api/auth/reset",
    "/api/auth/info",
}
key = os.environ["WD_SECRET"]
if len(key) < 40:
    raise RuntimeError("请配置独立会话密钥")
mail = bool(os.getenv("WD_SMTP_HOST") and os.getenv("WD_SMTP_FROM"))
slots = BoundedSemaphore(2)


def digest(value):
    return hmac.digest(key.encode(), value.encode(), "sha256").hex()


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    if not slots.acquire(False):
        raise HTTPException(429, "登录繁忙，请稍后重试")
    try:
        result = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600000).hex()
        return "pbkdf2:" + salt + ":" + result
    finally:
        slots.release()


def check(password, stored):
    candidate = hash_password(password, stored.split(":")[1] if stored else None)
    if not stored or not hmac.compare_digest(candidate, stored):
        raise HTTPException(403, "用户名或密码不正确")


def new_password(value):
    if len(value.strip()) < 10 or len(set(value)) < 4:
        raise HTTPException(422, "密码至少 10 位，请避免简单重复")
    return hash_password(value)


def ip_id(request):
    ip = request.headers.get("x-forwarded-for", "").split(",")[-1].strip() or request.client.host
    return "net:" + digest(str(today()) + "|" + ip)[:28]


def throttle(request, item, limit):
    with engine.begin() as db:
        count(db, ip_id(request), item, limit)


def resolve(request):
    raw = request.session.get("sid")
    if not raw:
        return None
    with engine.connect() as db:
        row = one(
            db,
            """SELECT l.token,l.account,l.space,s.kind,a.username,a.nickname,a.email,
            a.admin,a.unlimited,a.daily_limit,a.plan,a.plan_until,c.guest_questions
            FROM logins l JOIN spaces s ON s.id=l.space CROSS JOIN limits c
            LEFT JOIN accounts a ON a.id=l.account
            WHERE l.token=:t AND l.expires>now() AND (s.expires IS NULL OR s.expires>now())
            AND ((l.account IS NULL AND s.kind='guest') OR (NOT a.disabled AND EXISTS
            (SELECT 1 FROM members m WHERE m.account=l.account AND m.space=l.space)))""",
            t=digest(raw),
        )
        if row:
            return dict(row, subject=row["account"] or ip_id(request))


# One process behind Caddy. Do not retain raw client addresses in the rate window.
bursts = OrderedDict()
heavy = asyncio.Semaphore(2)


async def guard(request, call_next):
    path = request.url.path
    if not path.startswith("/api/"):
        return await call_next(request)
    if path == "/api/enter":
        return JSONResponse({"detail": "请使用账号登录"}, 404)
    peer = ip_id(request)
    now = time.monotonic()
    started, attempts = bursts.pop(peer, (now, 0))
    if now - started >= 10:
        started, attempts = now, 0
    bursts[peer] = (started, attempts + 1)
    if len(bursts) > 4096:
        bursts.popitem(last=False)
    if attempts >= 90:
        return JSONResponse({"detail": "请求太频繁，请稍后再试"}, 429)
    who = await run_in_threadpool(resolve, request)
    if not who and path not in OPEN:
        return JSONResponse(
            {"detail": "请选择体验或登录", "platform": True},
            401,
            headers={"Cache-Control": "no-store"},
        )
    token = principal.set(who)
    try:
        if "/materials" in path:
            async with heavy:
                return await call_next(request)
        return await call_next(request)
    finally:
        principal.reset(token)


def audit(db, event, actor, target=None):
    sql(
        db, "INSERT INTO audit_log(event,actor,target) VALUES(:e,:a,:t)", e=event, a=actor, t=target
    )


def actor(admin=False):
    who = principal.get()
    if not who or not who["account"] or (admin and not who["admin"]):
        raise HTTPException(403, "无访问权限")
    return who


def personal():
    who = principal.get()
    return who and who["kind"] != "archive"


def guest():
    who = principal.get()
    return who and not who["account"]


def profile():
    who = principal.get()
    u = usage(who)
    return dict(
        username=who["username"],
        nickname=who["nickname"] or "临时访客",
        admin=bool(who["admin"]),
        email=who["email"],
        mail=mail,
        limit=allowance(who),
        unlimited=bool(who["account"] and who["unlimited"]),
        used=u.get("question", 0),
        ocr=u.get("ocr", 0),
        plan=who["plan"],
        until=who["plan_until"],
    )


def retire(db, request, keep=False):
    who = principal.get()
    request.session.clear()
    if who:
        sql(db, "DELETE FROM logins WHERE token=:t", t=who["token"])
        if guest() and not keep:
            sql(db, "DELETE FROM spaces WHERE id=:s AND kind='guest'", s=who["space"])


def logout(request):
    with engine.begin() as db:
        retire(db, request)


def issue(db, request, account, space, keep=False):
    retire(db, request, keep)
    raw = secrets.token_urlsafe(32)
    device = request.headers.get("user-agent", "")[:180]
    sql(
        db,
        """INSERT INTO logins(token,account,space,device,expires)
        VALUES(:t,:a,:s,:d,now()+cast(:ttl as interval))""",
        t=digest(raw),
        a=account,
        s=space,
        d=device,
        ttl="7 days" if account else "2 hours",
    )
    request.session["sid"] = raw
    request.session["person"] = (
        "teacher"
        if account and sql(db, "SELECT admin FROM accounts WHERE id=:a", a=account).scalar()
        else "lin"
    )
    count(db, "total", "visits")
    audit(db, "login" if account else "guest", account)


def new_space(db, temporary):
    s = uid()
    sql(
        db,
        "INSERT INTO spaces(id,kind,expires) VALUES(:s,:kind,CASE WHEN :temp THEN now()+interval '2 hours' END)",
        s=s,
        kind="guest" if temporary else "personal",
        temp=temporary,
    )
    scope(db, s)
    seed(db)
    return s


class Data(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Credentials(Data):
    username: str = Field(min_length=2, max_length=28)
    password: str = Field(max_length=128)


class Register(Credentials):
    keep: bool = False


class Reset(Credentials):
    recovery: str = Field(max_length=128)


class Change(Data):
    password: str = Field(max_length=128)
    new: str = Field(default="", max_length=128)


class Profile(Data):
    nickname: str = Field(min_length=1, max_length=24)


class Email(Change):
    email: str = Field(max_length=150, pattern=r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")
    code: str = Field(default="", max_length=12)


@router.get("/auth/info")
def info():
    return {"platform": True, "mail": mail}


@router.post("/auth/guest")
def visitor(request: Request):
    if principal.get():
        raise HTTPException(409, "已进入问灯，请刷新")
    throttle(request, "guests", 20)
    with engine.begin() as db:
        count(db, "total", "guests", 250)
        issue(db, request, None, new_space(db, True))
    return {"ok": True}


@router.post("/auth/register")
def register(b: Register, request: Request):
    name = b.username.strip().lower()
    if not re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9_-]{2,28}", name) or name in {
        "admin",
        "管理员",
        "问灯",
        "wendeng_admin",
    }:
        raise HTTPException(422, "用户名需 2–28 位中文、字母、数字、短横线或下划线，请避开保留名")
    throttle(request, "signup", 8)
    if principal.get() and not guest():
        raise HTTPException(409, "请先退出当前账号")
    if b.keep and not guest():
        raise HTTPException(409, "临时内容已过期，请取消保留后再注册")
    pwd = new_password(b.password)
    a, backup = uid(), secrets.token_urlsafe(20)
    try:
        with engine.begin() as db:
            if not sql(db, "SELECT registration FROM limits").scalar():
                raise HTTPException(403, "注册暂未开放")
            count(db, "total", "signup", 100)
            sql(
                db,
                "INSERT INTO accounts(id,username,nickname,password_hash,recovery) VALUES(:a,:n,:nickname,:p,:r)",
                a=a,
                n=name,
                nickname=b.username.strip()[:24],
                p=pwd,
                r=digest(backup),
            )
            if b.keep:
                s = principal.get()["space"]
                if not sql(
                    db,
                    "UPDATE spaces SET kind='personal',expires=NULL WHERE id=:s AND kind='guest' AND expires>now()",
                    s=s,
                ).rowcount:
                    raise HTTPException(409, "临时空间已失效")
            else:
                s = new_space(db, False)
            sql(db, "INSERT INTO members VALUES(:a,:s,'owner')", a=a, s=s)
            issue(db, request, a, s, b.keep)
    except IntegrityError:
        raise HTTPException(409, "该用户名不可用，请换一个") from None
    return {"recovery": backup}


@router.post("/auth/login")
def login(b: Credentials, request: Request):
    throttle(request, "login", 80)
    name = b.username.strip().lower()
    with engine.begin() as db:
        row = one(
            db,
            "SELECT a.*,m.space FROM accounts a JOIN members m ON a.id=m.account WHERE username=:n FOR UPDATE OF a",
            n=name,
        )
        check(b.password, row and row["password_hash"])
        if row["disabled"]:
            raise HTTPException(403, "账号已停用")
        issue(db, request, row["id"], row["space"])
    return {"ok": True}


@router.post("/auth/reset")
def reset(b: Reset, request: Request):
    throttle(request, "reset", 12)
    with engine.begin() as db:
        a = sql(
            db,
            """UPDATE accounts SET password_hash=:p,recovery=NULL WHERE username=:n AND recovery=:r AND NOT disabled
         RETURNING id""",
            n=b.username.strip().lower(),
            p=new_password(b.password),
            r=digest(b.recovery.strip()),
        ).scalar()
        if not a:
            raise HTTPException(403, "用户名或恢复码无效")
        sql(db, "DELETE FROM logins WHERE account=:a", a=a)
        sql(db, "DELETE FROM mail_codes WHERE account=:a", a=a)
        audit(db, "reset", a)
    return {"ok": True}


@router.get("/account")
def details():
    who = actor()
    with engine.connect() as db:
        sessions = [
            dict(r)
            for r in sql(
                db,
                "SELECT left(token,16) AS id,token=:t AS current,device,created,expires FROM logins WHERE account=:a AND expires>now() ORDER BY created DESC",
                t=who["token"],
                a=who["account"],
            ).mappings()
        ]
    return dict(profile(), sessions=sessions)


@router.put("/account")
def change_name(b: Profile):
    name = b.nickname.strip()
    if not name:
        raise HTTPException(422, "昵称不能为空")
    with engine.begin() as db:
        sql(db, "UPDATE accounts SET nickname=:n WHERE id=:a", n=name, a=actor()["account"])
    return {"ok": True}


@router.delete("/account/sessions/{prefix}")
def revoke(prefix: str):
    who = actor()
    with engine.begin() as db:
        sql(
            db,
            "DELETE FROM logins WHERE account=:a AND token<>:t AND left(token,16)=:p",
            a=who["account"],
            t=who["token"],
            p=prefix,
        )
    return {"ok": True}


@router.post("/account/security/{action}")
def security(action: Literal["password", "recovery", "delete"], b: Change, request: Request):
    who = actor()
    a = who["account"]
    throttle(request, "security", 24)
    with engine.begin() as db:
        check(
            b.password,
            sql(db, "SELECT password_hash FROM accounts WHERE id=:a FOR UPDATE", a=a).scalar(),
        )
        audit(db, action, a)
        if action == "delete":
            if who["admin"]:
                raise HTTPException(403, "不能注销平台管理员")
            sql(db, "DELETE FROM spaces WHERE id=:s", s=who["space"])
            sql(db, "DELETE FROM accounts WHERE id=:a", a=a)
            sql(db, "DELETE FROM counters WHERE subject=:a", a=a)
            request.session.clear()
        elif action == "recovery":
            backup = secrets.token_urlsafe(20)
            sql(db, "UPDATE accounts SET recovery=:r WHERE id=:a", a=a, r=digest(backup))
            return {"recovery": backup}
        else:
            sql(
                db,
                "UPDATE accounts SET password_hash=:p,recovery=NULL WHERE id=:a",
                a=a,
                p=new_password(b.new),
            )
            sql(db, "DELETE FROM mail_codes WHERE account=:a", a=a)
            sql(db, "DELETE FROM logins WHERE account=:a", a=a)
            request.session.clear()
    return {"ok": True}


@router.post("/account/email")
def email(b: Email, request: Request):
    a = actor()["account"]
    if not mail:
        raise HTTPException(409, "暂未配置邮件服务，请先保存恢复码")
    throttle(request, "email", 10)
    address = b.email.lower()
    with engine.begin() as db:
        check(b.password, sql(db, "SELECT password_hash FROM accounts WHERE id=:a", a=a).scalar())
        if b.code:
            if not sql(
                db,
                "DELETE FROM mail_codes WHERE account=:a AND email=:e AND code=:c AND expires>now()",
                a=a,
                e=address,
                c=digest(b.code),
            ).rowcount:
                raise HTTPException(403, "验证码无效或已过期")
            try:
                sql(db, "UPDATE accounts SET email=:e WHERE id=:a", e=address, a=a)
            except IntegrityError:
                raise HTTPException(409, "邮箱不可用") from None
        else:
            code = f"{secrets.randbelow(1000000):06}"
            message = EmailMessage()
            message["To"], message["From"], message["Subject"] = (
                address,
                os.environ["WD_SMTP_FROM"],
                "问灯 · 绑定邮箱",
            )
            message.set_content(f"你的问灯绑定验证码为 {code}，10 分钟内有效。如非本人操作请忽略。")
            with smtplib.SMTP_SSL(
                os.environ["WD_SMTP_HOST"],
                int(os.getenv("WD_SMTP_PORT", "465")),
                context=ssl.create_default_context(),
                timeout=8,
            ) as smtp:
                smtp.login(os.environ["WD_SMTP_USER"], os.environ["WD_SMTP_PASSWORD"])
                smtp.send_message(message)
            sql(
                db,
                "INSERT INTO mail_codes VALUES(:a,:e,:c,now()+interval '10 minutes') ON CONFLICT(account) DO UPDATE SET email=excluded.email,code=excluded.code,expires=excluded.expires",
                a=a,
                e=address,
                c=digest(code),
            )
    return {"ok": True}


class Limits(Data):
    calls: int = Field(ge=0, le=5000)
    spare: int = Field(ge=0, le=100000)
    guest_questions: int = Field(ge=0, le=30)
    registration: bool
    previous: int


class Grant(Data):
    daily_limit: int = Field(ge=0, le=500)
    disabled: bool
    plan: Literal["free", "plus"]
    plan_until: date | None = None


@router.get("/admin")
def admin(q: str = ""):
    actor(True)
    with engine.connect() as db:
        stats = dict(
            sql(
                db, "SELECT item,used FROM counters WHERE subject='total' AND day=:d", d=today()
            ).all()
        )
        stats.update(
            one(
                db,
                """SELECT count(*) AS calls,coalesce(round(avg(elapsed)),0) AS ms,
          count(*) FILTER (WHERE status NOT IN ('done','pending')) AS failures,
          coalesce(sum(input_tokens),0) AS inputs, coalesce(sum(output_tokens),0) AS outputs,
          count(*) FILTER (WHERE input_tokens IS NULL) AS unpriced FROM call_log WHERE day=:d""",
                d=today(),
            )
        )
        stats["accounts"] = sql(db, "SELECT count(*) FROM accounts WHERE NOT admin").scalar()
        stats["online"] = sql(db, "SELECT count(*) FROM logins WHERE expires>now()").scalar()
        users = sql(
            db,
            """SELECT a.id,a.username,a.unlimited,a.daily_limit,a.plan,a.plan_until,a.disabled,coalesce(c.used,0) AS used
          FROM accounts a LEFT JOIN counters c ON c.subject=a.id AND c.day=:d AND c.item='question'
          WHERE NOT a.admin AND position(:q in username)>0 ORDER BY created DESC LIMIT 30""",
            d=today(),
            q=q.lower()[:28],
        )
        cfg = one(db, "SELECT calls,spare,guest_questions,registration FROM limits")
        failures = sql(
            db,
            "SELECT created,stage,status,elapsed FROM call_log WHERE status NOT IN ('done','pending') ORDER BY created DESC LIMIT 8",
        )
        stats["storage"] = sql(db, "SELECT pg_database_size(current_database())").scalar()
        path = Path("/sys/fs/cgroup/memory.current")
        stats["memory"] = int(path.read_text()) if path.is_file() else None
        return dict(
            stats=stats,
            limits=dict(cfg),
            users=[dict(r) for r in users.mappings()],
            errors=[dict(r) for r in failures.mappings()],
        )


@router.put("/admin/limits")
def limits(b: Limits):
    a = actor(True)["account"]
    with engine.begin() as db:
        if not sql(
            db,
            "UPDATE limits SET calls=:calls,spare=:spare,registration=:registration,guest_questions=:guest_questions WHERE id=1 AND spare=:previous",
            **b.model_dump(),
        ).rowcount:
            raise HTTPException(409, "额度已经变化，请刷新后再设置")
        audit(db, "limits", a)
    return {"ok": True}


@router.put("/admin/users/{user}")
def grant(user: str, b: Grant):
    a = actor(True)["account"]
    if b.plan == "plus" and (not b.plan_until or b.plan_until < today()):
        raise HTTPException(422, "请选择有效的套餐截止日期")
    with engine.begin() as db:
        if not sql(
            db,
            "UPDATE accounts SET disabled=:disabled,plan=:plan,plan_until=:plan_until,daily_limit=:daily_limit WHERE id=:user AND NOT admin",
            user=user,
            **b.model_dump(),
        ).rowcount:
            raise HTTPException(404, "找不到该用户")
        if b.disabled:
            sql(db, "DELETE FROM logins WHERE account=:user", user=user)
        audit(db, "disable" if b.disabled else "grant", a, user)
    return {"ok": True}


async def housekeeping():
    def purge():
        with engine.begin() as db:
            clean(db)

    while True:
        await run_in_threadpool(purge)
        await asyncio.sleep(300)


async def invalid(request, exc):
    return JSONResponse({"detail": "请检查必填项、格式和长度"}, 422)


def install(app):
    app.include_router(router)
    app.add_exception_handler(RequestValidationError, invalid)
