"""PostgreSQL application schema. Migrations run once, in one transaction."""

import os
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import Session

from storage import Base, Lesson, Material, engine, uid

principal = ContextVar("principal", default=None)
CN = timezone(timedelta(hours=8))


def today():
    return datetime.now(CN).date()


def sql(db, query, **params):
    return db.execute(text(query), params)


def one(db, query, **params):
    return sql(db, query, **params).mappings().first()


def scope(db, space):
    sql(db, "SELECT set_config('wendeng.space',:s,true)", s=space)


@event.listens_for(Session, "after_begin")
def restrict(session, tx, connection):
    if connection.dialect.name == "postgresql":
        who = principal.get()
        scope(connection, who["space"] if who else "")


SCHEMA = """
CREATE TABLE accounts (
 id text PRIMARY KEY, username text UNIQUE NOT NULL, nickname text NOT NULL,
 password_hash text NOT NULL, recovery text, email text UNIQUE,
 admin boolean NOT NULL DEFAULT false, disabled boolean NOT NULL DEFAULT false,
 daily_limit integer NOT NULL DEFAULT 15, plan text NOT NULL DEFAULT 'free',
 plan_until date, created timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE spaces (
 id text PRIMARY KEY, kind text NOT NULL, expires timestamptz,
 created timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE members (
 account text REFERENCES accounts ON DELETE CASCADE, space text REFERENCES spaces ON DELETE CASCADE,
 role text NOT NULL, PRIMARY KEY(account,space)
);
CREATE TABLE logins (
 token text PRIMARY KEY, account text REFERENCES accounts ON DELETE CASCADE,
 space text NOT NULL REFERENCES spaces ON DELETE CASCADE,
 device text NOT NULL, created timestamptz DEFAULT now(), expires timestamptz NOT NULL
);
CREATE TABLE counters (
 day date NOT NULL, subject text NOT NULL, item text NOT NULL, used bigint NOT NULL,
 PRIMARY KEY(day,subject,item)
);
CREATE TABLE audit_log (
 created timestamptz DEFAULT now(), event text NOT NULL, actor text, target text
);
CREATE TABLE mail_codes (
 account text PRIMARY KEY REFERENCES accounts ON DELETE CASCADE, email text NOT NULL, code text NOT NULL,
 expires timestamptz NOT NULL
);
CREATE TABLE limits (
 id integer PRIMARY KEY, calls integer NOT NULL, spare integer NOT NULL,
 guest_questions integer NOT NULL, registration boolean NOT NULL DEFAULT true
);
CREATE TABLE call_log (
 id text PRIMARY KEY, day date NOT NULL, stage text NOT NULL, status text DEFAULT 'pending',
 elapsed integer, input_tokens integer, output_tokens integer, created timestamptz DEFAULT now()
);
CREATE INDEX call_log_day ON call_log(day);
CREATE INDEX expiry ON spaces(expires);
CREATE INDEX login_account ON logins(account);
"""


def migrate():
    if engine.dialect.name != "postgresql":
        raise RuntimeError("公开服务需要独立 PostgreSQL 数据库")
    with engine.begin() as db:
        if sql(
            db, "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=current_user"
        ).scalar():
            raise RuntimeError("请用普通数据库角色运行应用")
        sql(db, "SELECT pg_advisory_xact_lock(55001)")
        sql(
            db,
            "CREATE TABLE IF NOT EXISTS wd_versions (version integer PRIMARY KEY, installed timestamptz DEFAULT now())",
        )
        version = sql(db, "SELECT max(version) FROM wd_versions").scalar()
        if version is None:
            if sql(db, "SELECT to_regclass('lessons')").scalar():
                raise RuntimeError("请使用独立空库，不会覆盖已有课堂")
            for statement in SCHEMA.split(";"):
                if statement.strip():
                    sql(db, statement)
            Base.metadata.create_all(db)
            for table in Base.metadata.sorted_tables:
                name = table.name
                sql(
                    db,
                    f"""ALTER TABLE {name} ADD COLUMN workspace text NOT NULL
                    DEFAULT current_setting('wendeng.space',true) REFERENCES spaces ON DELETE CASCADE""",
                )
                sql(db, f"CREATE INDEX {name}_workspace ON {name}(workspace)")
                sql(db, f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
                sql(db, f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
                sql(
                    db,
                    f"""CREATE POLICY isolated ON {name} USING (workspace=current_setting('wendeng.space',true))
                    WITH CHECK (workspace=current_setting('wendeng.space',true))""",
                )
            sql(
                db,
                "INSERT INTO limits VALUES(1,120,:budget,5,true)",
                budget=int(os.environ.get("WD_BUDGET", "1000")),
            )
            sql(db, "INSERT INTO wd_versions(version) VALUES(1)")
        elif version != 1:
            raise RuntimeError("数据库版本不匹配")
        if sql(db, "SELECT count(*) FROM accounts WHERE admin").scalar() == 0:
            password = os.environ.get("WD_BOOTSTRAP_HASH", "")
            if not password.startswith("pbkdf2:"):
                raise RuntimeError("首次启动需要管理员密码摘要")
            owner, s = uid(), uid()
            sql(
                db,
                "INSERT INTO accounts(id,username,nickname,password_hash,admin,daily_limit) VALUES(:a,'wendeng_admin','管理员',:p,true,50)",
                a=owner,
                p=password,
            )
            sql(db, "INSERT INTO spaces(id,kind) VALUES(:s,'archive')", s=s)
            sql(db, "INSERT INTO members VALUES(:a,:s,'owner')", a=owner, s=s)
            scope(db, s)
            old = os.environ.get("WD_IMPORT_DB")
            if old:
                copy_legacy(db, Path(old))
            else:
                seed(db)
        sql(
            db,
            "ALTER TABLE accounts ADD COLUMN IF NOT EXISTS unlimited boolean NOT NULL DEFAULT false",
        )
        import study

        study.install(db)
        for t in Base.metadata.tables:
            if not sql(
                db,
                "SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE oid=to_regclass(:name)",
                name=t,
            ).scalar():
                raise RuntimeError("空间隔离未启用")


def copy_legacy(db, path):
    if not path.is_file():
        raise RuntimeError("原库缺失，取消导入")
    old = create_engine(f"sqlite:///file:{path.as_posix()}?mode=ro&uri=true")
    try:
        with old.connect() as source:
            if (
                source.exec_driver_sql("PRAGMA integrity_check").scalar() != "ok"
                or source.exec_driver_sql("PRAGMA foreign_key_check").first()
            ):
                raise RuntimeError("原库校验失败")
            for t in Base.metadata.sorted_tables:
                query = select(t)
                if t.name == "messages":
                    query = query.order_by(t.c.created)
                count = 0
                for row in source.execute(query).mappings():
                    db.execute(t.insert(), dict(row))
                    count += 1
                if sql(db, f"SELECT count(*) FROM {t.name}").scalar() != count:
                    raise RuntimeError("迁移数量不一致")
    finally:
        old.dispose()


def seed(db):
    from samples import EXAMPLES

    for item in EXAMPLES:
        key = uid()
        db.execute(Lesson.__table__.insert(), {**item["course"], "id": key, "teacher": "问灯示例"})
        db.execute(Material.__table__.insert(), dict(lesson_id=key, **item["source"]))
    db.execute(
        Lesson.__table__.insert(),
        dict(
            id=uid(),
            title="自由提问",
            teacher="问灯",
            theme="general",
            day=today().isoformat(),
            subject="综合",
            topics="",
            prompts="为什么甲烷是正四面体？\n如何理解商品的使用价值？\n导数有什么实际意义？",
        ),
    )


def count(db, subject, item, limit=None, amount=1):
    value = sql(
        db,
        """INSERT INTO counters VALUES(:day,:subject,:item,:amount)
        ON CONFLICT (day,subject,item) DO UPDATE SET used=counters.used+excluded.used RETURNING used""",
        day=today(),
        subject=subject,
        item=item,
        amount=amount,
    ).scalar()
    if limit is not None and value > limit:
        raise HTTPException(429, "今日可用额度不足，明天恢复。已保存的内容仍可查看。")
    return value


def allowance(who):
    if who["account"] is None:
        return who["guest_questions"]
    if who.get("unlimited"):
        return None
    if who["plan"] == "plus" and who["plan_until"] and who["plan_until"] >= today():
        return max(60, who["daily_limit"])
    return who["daily_limit"]


def usage(who):
    with engine.connect() as db:
        return dict(
            sql(
                db,
                "SELECT item,used FROM counters WHERE subject=:s AND day=:day",
                s=who["subject"],
                day=today(),
            ).all()
        )


def meter(item, amount=1):
    who = principal.get()
    if not who:
        return
    guest = who["account"] is None
    caps = {
        "question": allowance(who),
        "upload": 3 if guest else 20,
        "lesson": 3 if guest else 20,
        "branch": 12 if guest else 100,
    }
    with engine.begin() as db:
        if item == "upload":
            count(db, "total", "daily_files", 150)
        if item == "question":
            cfg = one(db, "SELECT calls,spare FROM limits")
            calls = (
                sql(
                    db,
                    "SELECT used FROM counters WHERE day=:d AND subject='total' AND item='model'",
                    d=today(),
                ).scalar()
                or 0
            )
            if not cfg["spare"] or cfg["calls"] <= calls:
                raise HTTPException(429, "平台今日模型额度不足，仍可查看历史记录")
        count(db, who["subject"], item, caps.get(item), amount)
        count(db, "total", item, amount=amount)


def reserve(stage):
    who = principal.get()
    if not who:
        return None
    try:
        with engine.begin() as db:
            if not sql(
                db, "SELECT 1 FROM logins WHERE token=:t AND expires>now()", t=who["token"]
            ).first():
                return False
            cfg = one(db, "UPDATE limits SET spare=spare-1 WHERE id=1 AND spare>0 RETURNING calls")
            if not cfg:
                return False
            count(db, "total", "model", cfg["calls"])
            # Personal exemptions never bypass session checks or the shared budget above.
            cap = allowance(who)
            if stage == "transcribe":
                ocr_cap = 2 if not who["account"] else 25
                count(db, who["subject"], "ocr", None if cap is None else ocr_cap)
            model_cap = None if cap is None else 4 * cap + 25
            count(db, who["subject"], "model", 15 if not who["account"] else model_cap)
            k = uid()
            sql(db, "INSERT INTO call_log(id,day,stage) VALUES(:k,:d,:s)", k=k, d=today(), s=stage)
            return k
    except HTTPException:
        return False


def record(key, call):
    if not key:
        return
    with engine.begin() as db:
        sql(
            db,
            "UPDATE call_log SET status=:status,elapsed=:ms,input_tokens=:i,output_tokens=:o WHERE id=:k",
            status=call["status"],
            ms=call["elapsed_ms"],
            i=call.get("prompt_tokens"),
            o=call.get("completion_tokens"),
            k=key,
        )


def clean(db):
    sql(db, "DELETE FROM logins WHERE expires<=now()")
    sql(db, "DELETE FROM mail_codes WHERE expires<=now()")
    sql(db, "DELETE FROM spaces WHERE expires<=now()")
    sql(db, "DELETE FROM counters WHERE day<:day - 30", day=today())
    sql(db, "DELETE FROM call_log WHERE created<now()-interval '30 days'")
    sql(db, "DELETE FROM audit_log WHERE created<now()-interval '90 days'")
