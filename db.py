"""طبقة التخزين — SQLite محلي، أو Postgres تلقائي لو DATABASE_URL متظبط.

كل شيء في قاعدة واحدة: المجموعات، الإعدادات (الأقفال والتبديلات)، الرتب،
القوائم (محظورين/مكتومين/مقيدين)، الردود، الأوامر المضافة، الأعضاء، الإحصائيات.

- من غير DATABASE_URL: SQLite في cfg.db_path (زي الأول بالظبط).
- مع DATABASE_URL: نفس الجداول على Postgres، ومفيش أي ملفات محتاجة volume.
"""
from __future__ import annotations

import os
import sqlite3
import threading
from typing import Any, Iterable

from config import cfg

_lock = threading.RLock()
_backend: "_Backend | None" = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS groups (
    chat_id       INTEGER PRIMARY KEY,
    title         TEXT    DEFAULT '',
    added         INTEGER DEFAULT 0,
    welcome_text  TEXT    DEFAULT '',
    welcome_on    INTEGER DEFAULT 0,
    rules_text    TEXT    DEFAULT '',
    created_at    TEXT    DEFAULT CURRENT_TIMESTAMP,
    seen_at       TEXT    DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS settings (
    chat_id INTEGER NOT NULL,
    key     TEXT    NOT NULL,
    value   TEXT    NOT NULL DEFAULT '',
    PRIMARY KEY (chat_id, key)
);

CREATE TABLE IF NOT EXISTS ranks (
    chat_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    rank    TEXT    NOT NULL,
    set_by  INTEGER DEFAULT 0,
    set_at  TEXT    DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (chat_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_ranks_rank ON ranks (chat_id, rank);

CREATE TABLE IF NOT EXISTS lists (
    chat_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    kind    TEXT    NOT NULL,          -- banned | muted | restricted | blocklist
    reason  TEXT    DEFAULT '',
    since   TEXT    DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (chat_id, user_id, kind)
);

CREATE TABLE IF NOT EXISTS replies (
    chat_id  INTEGER NOT NULL,          -- 0 = رد عام لكل المجموعات
    trigger  TEXT    NOT NULL,
    response TEXT    NOT NULL,
    PRIMARY KEY (chat_id, trigger)
);

CREATE TABLE IF NOT EXISTS aliases (
    chat_id    INTEGER NOT NULL,        -- المجموعة
    alias      TEXT    NOT NULL,        -- الكلمة الجديدة اللي بيكتبها العضو
    target     TEXT    NOT NULL,        -- الأمر الأصلي اللي بتتنفذ
    created_by INTEGER DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (chat_id, alias)
);

CREATE TABLE IF NOT EXISTS custom_commands (
    chat_id  INTEGER NOT NULL,
    trigger  TEXT    NOT NULL,
    response TEXT    NOT NULL,
    PRIMARY KEY (chat_id, trigger)
);

CREATE TABLE IF NOT EXISTS users (
    user_id    INTEGER PRIMARY KEY,
    first_name TEXT DEFAULT '',
    username   TEXT DEFAULT '',
    seen_at    TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS members (
    chat_id      INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,
    messages     INTEGER DEFAULT 0,
    last_message TEXT    DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (chat_id, user_id)
);

CREATE TABLE IF NOT EXISTS counters (
    chat_id INTEGER NOT NULL,
    name    TEXT    NOT NULL,
    value   INTEGER DEFAULT 0,
    PRIMARY KEY (chat_id, name)
);

CREATE TABLE IF NOT EXISTS reactions (
    chat_id   INTEGER NOT NULL,
    target_id INTEGER NOT NULL,
    count     INTEGER DEFAULT 0,
    PRIMARY KEY (chat_id, target_id)
);

CREATE TABLE IF NOT EXISTS reaction_votes (
    chat_id    INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    user_id    INTEGER NOT NULL,
    target_id  INTEGER NOT NULL,
    PRIMARY KEY (chat_id, message_id, user_id)
);

CREATE TABLE IF NOT EXISTS reaction_members (
    chat_id    INTEGER NOT NULL,
    user_id    INTEGER NOT NULL,
    target_id  INTEGER NOT NULL,
    message_id INTEGER DEFAULT 0,
    at         TEXT    DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (chat_id, user_id)
);

INSERT INTO reaction_members (chat_id, user_id, target_id, message_id)
SELECT chat_id, user_id, target_id, message_id FROM reaction_votes
WHERE 1=1
ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS users_json (
    user_id    INTEGER PRIMARY KEY,
    data       TEXT    NOT NULL,
    updated_at TEXT    DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS logs (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER DEFAULT 0,
    action  TEXT    NOT NULL,
    actor   INTEGER DEFAULT 0,
    target  INTEGER DEFAULT 0,
    detail  TEXT    DEFAULT '',
    at      TEXT    DEFAULT CURRENT_TIMESTAMP
);
"""

# ------------------------------------------------------------ الطبقة نفسها

class Row(dict):
    """صف بيتقرا بالاسم زي sqlite3.Row وكمان بالرقم."""

    def __init__(self, names, values):
        super().__init__(zip(names, values))
        self._values = tuple(values)

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


def to_pg(sql: str) -> str:
    """علامات الاستفهام -> %s (مفيش ? جوه نصوص SQL بتاعتنا)."""
    return sql.replace("?", "%s")


def pg_schema() -> str:
    """نفس الـSCHEMA بصيغة Postgres."""
    return SCHEMA.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")


class _SQLiteBackend:
    name = "sqlite"

    def __init__(self, path: str) -> None:
        parent = os.path.dirname(os.path.abspath(path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def execute(self, sql: str, params: Iterable[Any] = ()) -> None:
        self.conn.execute(sql, tuple(params))
        self.conn.commit()

    def query(self, sql: str, params: Iterable[Any] = ()) -> list:
        return list(self.conn.execute(sql, tuple(params)).fetchall())

    def close(self) -> None:
        self.conn.close()


class _PostgresBackend:
    name = "postgres"

    def __init__(self, url: str) -> None:
        try:
            import psycopg
        except ImportError as exc:  # المكتبة مش متسطبة
            raise RuntimeError(
                "DATABASE_URL متظبط بس مكتبة psycopg مش متسطبة. "
                "شغل: pip install 'psycopg[binary]' / "
                "DATABASE_URL is set but psycopg is not installed."
            ) from exc
        try:
            self.conn = psycopg.connect(url, autocommit=True, connect_timeout=15)
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                "مش قادر أوصل لقاعدة البيانات على DATABASE_URL. "
                "اتأكد إن Postgres شغال والرابط صح — البوت مش هيشتغل بملفات "
                "محلية عشان البيانات متضيعش. / "
                f"Cannot reach DATABASE_URL: {exc}"
            ) from exc
        with self.conn.cursor() as cur:
            cur.execute(pg_schema())

    def execute(self, sql: str, params: Iterable[Any] = ()) -> None:
        args = tuple(params)
        with self.conn.cursor() as cur:
            cur.execute(to_pg(sql), args or None)

    def query(self, sql: str, params: Iterable[Any] = ()) -> list:
        args = tuple(params)
        with self.conn.cursor() as cur:
            cur.execute(to_pg(sql), args or None)
            if cur.description is None:
                return []
            names = [d.name for d in cur.description]
            return [Row(names, row) for row in cur.fetchall()]

    def close(self) -> None:
        self.conn.close()


def _make_backend() -> "_Backend":
    url = (getattr(cfg, "database_url", "") or "").strip()
    if url:
        return _PostgresBackend(url)
    return _SQLiteBackend(cfg.db_path)


def backend() -> "_Backend":
    global _backend
    if _backend is None:
        with _lock:
            if _backend is None:
                _backend = _make_backend()
    return _backend


def init() -> None:
    backend()


def is_postgres() -> bool:
    return backend().name == "postgres"


def q(sql: str, params: Iterable[Any] = ()) -> list:
    with _lock:
        return backend().query(sql, params)


def one(sql: str, params: Iterable[Any] = ()):
    with _lock:
        rows = backend().query(sql, params)
        return rows[0] if rows else None


def scalar(sql: str, params: Iterable[Any] = (), default: Any = None) -> Any:
    row = one(sql, params)
    if row is None:
        return default
    value = row[0]
    return default if value is None else value


def execute(sql: str, params: Iterable[Any] = ()) -> None:
    with _lock:
        backend().execute(sql, params)


def reset_backend() -> None:
    """للاختبارات: يقفل الاتصال عشان يتبني من جديد."""
    global _backend
    with _lock:
        if _backend is not None:
            try:
                _backend.close()
            except Exception:  # noqa: BLE001
                pass
        _backend = None


# ---------------------------------------------------------------- groups

def touch_group(chat_id: int, title: str = "") -> None:
    execute(
        "INSERT INTO groups (chat_id, title) VALUES (?, ?) "
        "ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title, seen_at=CURRENT_TIMESTAMP",
        (chat_id, title),
    )


def get_group(chat_id: int) -> dict[str, Any]:
    row = one("SELECT * FROM groups WHERE chat_id=?", (chat_id,))
    if row is None:
        return {"chat_id": chat_id, "title": "", "added": 0, "welcome_text": "",
                "welcome_on": 0, "rules_text": ""}
    return dict(row)


def is_active(chat_id: int) -> bool:
    return bool(scalar("SELECT added FROM groups WHERE chat_id=?", (chat_id,), 0))


def activate(chat_id: int, title: str = "") -> None:
    touch_group(chat_id, title)
    execute("UPDATE groups SET added=1 WHERE chat_id=?", (chat_id,))


def deactivate(chat_id: int) -> None:
    execute("UPDATE groups SET added=0 WHERE chat_id=?", (chat_id,))


def set_group_field(chat_id: int, field: str, value: Any) -> None:
    allowed = {"title", "welcome_text", "welcome_on", "rules_text", "added"}
    if field not in allowed:
        raise ValueError(field)
    touch_group(chat_id)
    execute(f"UPDATE groups SET {field}=? WHERE chat_id=?", (value, chat_id))


def all_groups() -> list[sqlite3.Row]:
    return q("SELECT * FROM groups ORDER BY chat_id")


def active_groups() -> list[sqlite3.Row]:
    return q("SELECT * FROM groups WHERE added=1 ORDER BY chat_id")


# -------------------------------------------------------------- settings

def get(chat_id: int, key: str, default: str = "") -> str:
    row = one("SELECT value FROM settings WHERE chat_id=? AND key=?", (chat_id, key))
    return default if row is None else str(row["value"])


def set_(chat_id: int, key: str, value: str) -> None:
    execute(
        "INSERT INTO settings (chat_id, key, value) VALUES (?, ?, ?) "
        "ON CONFLICT(chat_id, key) DO UPDATE SET value=excluded.value",
        (chat_id, key, str(value)),
    )


def unset(chat_id: int, key: str) -> None:
    execute("DELETE FROM settings WHERE chat_id=? AND key=?", (chat_id, key))


def all_settings(chat_id: int) -> dict[str, str]:
    return {r["key"]: r["value"] for r in q(
        "SELECT key, value FROM settings WHERE chat_id=?", (chat_id,))}


def flag(chat_id: int, key: str) -> bool:
    return get(chat_id, key, "0") == "1"


def toggle(chat_id: int, key: str) -> bool:
    new = "0" if flag(chat_id, key) else "1"
    set_(chat_id, key, new)
    return new == "1"


# ----------------------------------------------------------------- ranks

def rank_of(chat_id: int, user_id: int) -> str:
    row = one("SELECT rank FROM ranks WHERE chat_id=? AND user_id=?", (chat_id, user_id))
    return "" if row is None else str(row["rank"])


def set_rank(chat_id: int, user_id: int, rank: str, by: int = 0) -> None:
    if rank in ("", "member"):
        execute("DELETE FROM ranks WHERE chat_id=? AND user_id=?", (chat_id, user_id))
        return
    execute(
        "INSERT INTO ranks (chat_id, user_id, rank, set_by) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(chat_id, user_id) DO UPDATE SET rank=excluded.rank, "
        "set_by=excluded.set_by, set_at=CURRENT_TIMESTAMP",
        (chat_id, user_id, rank, by),
    )


def rank_list(chat_id: int, rank: str) -> list[int]:
    return [int(r["user_id"]) for r in q(
        "SELECT user_id FROM ranks WHERE chat_id=? AND rank=? ORDER BY set_at",
        (chat_id, rank))]


def clear_rank(chat_id: int, rank: str) -> int:
    n = len(rank_list(chat_id, rank))
    execute("DELETE FROM ranks WHERE chat_id=? AND rank=?", (chat_id, rank))
    return n


def user_ranks(chat_id: int, user_id: int) -> list[str]:
    return [str(r["rank"]) for r in q(
        "SELECT rank FROM ranks WHERE chat_id=? AND user_id=?", (chat_id, user_id))]


# ----------------------------------------------------------------- lists

def add_to_list(chat_id: int, user_id: int, kind: str, reason: str = "") -> None:
    execute(
        "INSERT INTO lists (chat_id, user_id, kind, reason) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(chat_id, user_id, kind) DO UPDATE SET reason=excluded.reason",
        (chat_id, user_id, kind, reason),
    )


def remove_from_list(chat_id: int, user_id: int, kind: str) -> bool:
    existed = one("SELECT 1 FROM lists WHERE chat_id=? AND user_id=? AND kind=?",
                  (chat_id, user_id, kind)) is not None
    execute("DELETE FROM lists WHERE chat_id=? AND user_id=? AND kind=?",
            (chat_id, user_id, kind))
    return existed


def add_mute(chat_id: int, user_id: int, minutes: int = 0) -> None:
    """كتم: العضو يتحط في قايمة المكتومين، ورسايله بتتحذف فورًا.

    minutes=0 يعني كتم دايم، وغير كده بينتهي لوحده بعد المدة.
    """
    import time as _time

    until = int(_time.time()) + int(minutes) * 60 if minutes and minutes > 0 else 0
    add_to_list(chat_id, user_id, "muted", f"mute:{until}")


def is_muted(chat_id: int, user_id: int) -> bool:
    """هل العضو مكتوم دلوقتي؟ الكتم المنتهي بيتشال لوحده أول ما يتسأل."""
    import time as _time

    row = one("SELECT reason FROM lists WHERE chat_id=? AND user_id=? AND kind='muted'",
              (chat_id, user_id))
    if row is None:
        return False
    reason = str(row["reason"] or "")
    until = 0
    if reason.startswith("mute:"):
        try:
            until = int((reason.split(":", 1)[1] or "0").strip() or 0)
        except ValueError:
            until = 0
    if until and int(_time.time()) >= until:
        execute("DELETE FROM lists WHERE chat_id=? AND user_id=? AND kind='muted'",
                (chat_id, user_id))
        return False
    return True


def in_list(chat_id: int, user_id: int, kind: str) -> bool:
    return one("SELECT 1 FROM lists WHERE chat_id=? AND user_id=? AND kind=?",
               (chat_id, user_id, kind)) is not None


def get_list(chat_id: int, kind: str) -> list[int]:
    return [int(r["user_id"]) for r in q(
        "SELECT user_id FROM lists WHERE chat_id=? AND kind=? ORDER BY since", (chat_id, kind))]


def clear_list(chat_id: int, kind: str) -> int:
    n = len(get_list(chat_id, kind))
    execute("DELETE FROM lists WHERE chat_id=? AND kind=?", (chat_id, kind))
    return n


# --------------------------------------------------------------- replies

def add_reply(chat_id: int, trigger: str, response: str) -> None:
    execute(
        "INSERT INTO replies (chat_id, trigger, response) VALUES (?, ?, ?) "
        "ON CONFLICT(chat_id, trigger) DO UPDATE SET response=excluded.response",
        (chat_id, trigger, response),
    )


def del_reply(chat_id: int, trigger: str) -> bool:
    existed = find_reply(chat_id, trigger) is not None
    execute("DELETE FROM replies WHERE chat_id=? AND trigger=?", (chat_id, trigger))
    return existed


def find_reply(chat_id: int, trigger: str) -> str | None:
    row = one("SELECT response FROM replies WHERE chat_id=? AND trigger=?",
              (chat_id, trigger))
    if row is not None:
        return str(row["response"])
    row = one("SELECT response FROM replies WHERE chat_id=0 AND trigger=?", (trigger,))
    return None if row is None else str(row["response"])


def list_replies(chat_id: int, general: bool = False) -> list[sqlite3.Row]:
    target = 0 if general else chat_id
    return q("SELECT trigger, response FROM replies WHERE chat_id=? ORDER BY trigger",
             (target,))


def clear_replies(chat_id: int, general: bool = False) -> int:
    rows = list_replies(chat_id, general)
    execute("DELETE FROM replies WHERE chat_id=?", (0 if general else chat_id,))
    return len(rows)


def add_command(chat_id: int, trigger: str, response: str) -> None:
    execute(
        "INSERT INTO custom_commands (chat_id, trigger, response) VALUES (?, ?, ?) "
        "ON CONFLICT(chat_id, trigger) DO UPDATE SET response=excluded.response",
        (chat_id, trigger, response),
    )


def del_command(chat_id: int, trigger: str) -> bool:
    existed = find_command(chat_id, trigger) is not None
    execute("DELETE FROM custom_commands WHERE chat_id=? AND trigger=?",
            (chat_id, trigger))
    return existed


def find_command(chat_id: int, trigger: str) -> str | None:
    row = one("SELECT response FROM custom_commands WHERE chat_id=? AND trigger=?",
              (chat_id, trigger))
    return None if row is None else str(row["response"])


def list_commands(chat_id: int) -> list[sqlite3.Row]:
    return q("SELECT trigger, response FROM custom_commands WHERE chat_id=? "
             "ORDER BY trigger", (chat_id,))


# --------------------------------------------------- أسماء بديلة للأوامر

def add_alias(chat_id: int, alias: str, target: str, by: int = 0) -> None:
    execute(
        "INSERT INTO aliases (chat_id, alias, target, created_by) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(chat_id, alias) DO UPDATE SET target=excluded.target, "
        "created_by=excluded.created_by",
        (chat_id, alias, target, by),
    )


def del_alias(chat_id: int, alias: str) -> bool:
    existed = get_alias(chat_id, alias) is not None
    execute("DELETE FROM aliases WHERE chat_id=? AND alias=?", (chat_id, alias))
    return existed


def get_alias(chat_id: int, alias: str) -> str | None:
    row = one("SELECT target FROM aliases WHERE chat_id=? AND alias=?",
              (chat_id, alias))
    return None if row is None else str(row["target"])


def list_aliases(chat_id: int) -> list[sqlite3.Row]:
    return q("SELECT alias, target FROM aliases WHERE chat_id=? ORDER BY alias",
             (chat_id,))


def clear_aliases(chat_id: int) -> int:
    rows = list_aliases(chat_id)
    execute("DELETE FROM aliases WHERE chat_id=?", (chat_id,))
    return len(rows)


# ------------------------------------------------- مرآة JSON داخل الداتابيز

def save_user_json(user_id: int, data: str) -> None:
    execute(
        "INSERT INTO users_json (user_id, data) VALUES (?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET data=excluded.data, "
        "updated_at=CURRENT_TIMESTAMP",
        (int(user_id), data),
    )


def load_user_json(user_id: int) -> str | None:
    row = one("SELECT data FROM users_json WHERE user_id=?", (int(user_id),))
    return None if row is None else str(row["data"])


# ---------------------------------------------------------- users/members

def save_user(user_id: int, first_name: str = "", username: str = "") -> None:
    execute(
        "INSERT INTO users (user_id, first_name, username) VALUES (?, ?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET first_name=excluded.first_name, "
        "username=excluded.username, seen_at=CURRENT_TIMESTAMP",
        (user_id, first_name, username),
    )


def bump_member(chat_id: int, user_id: int, amount: int = 1) -> None:
    execute(
        "INSERT INTO members (chat_id, user_id, messages) VALUES (?, ?, ?) "
        "ON CONFLICT(chat_id, user_id) DO UPDATE SET "
        "messages=members.messages+excluded.messages, last_message=CURRENT_TIMESTAMP",
        (chat_id, user_id, amount),
    )


def bump_counter(chat_id: int, name: str, amount: int = 1) -> None:
    execute(
        "INSERT INTO counters (chat_id, name, value) VALUES (?, ?, ?) "
        "ON CONFLICT(chat_id, name) DO UPDATE SET value=counters.value+excluded.value",
        (chat_id, name, amount),
    )


def bump_counter_get(chat_id: int, name: str, amount: int = 1) -> int:
    """يزود العدّاد ويَرجّع القيمة الجديدة — عملية واحدة تحت قفل."""
    with _lock:
        execute(
            "INSERT INTO counters (chat_id, name, value) VALUES (?, ?, ?) "
            "ON CONFLICT(chat_id, name) DO UPDATE SET value=counters.value+excluded.value",
            (chat_id, name, amount),
        )
        return int(scalar("SELECT value FROM counters WHERE chat_id=? AND name=?",
                          (chat_id, name), 0))


def counter(chat_id: int, name: str) -> int:
    return int(scalar("SELECT value FROM counters WHERE chat_id=? AND name=?",
                      (chat_id, name), 0))


def messages_count(chat_id: int, user_id: int) -> int:
    return int(scalar("SELECT messages FROM members WHERE chat_id=? AND user_id=?",
                      (chat_id, user_id), 0))


def bump_reaction(chat_id: int, target_id: int) -> int:
    """يزود عدّاد التفاعل ويَرجّع القيمة الجديدة — تحت قفل واحد."""
    with _lock:
        execute(
            "INSERT INTO reactions (chat_id, target_id, count) VALUES (?, ?, 1) "
            "ON CONFLICT(chat_id, target_id) DO UPDATE SET count=count+1",
            (chat_id, target_id),
        )
        row = one("SELECT count FROM reactions WHERE chat_id=? AND target_id=?",
                  (chat_id, target_id))
        return int(row[0]) if row else 1


def add_reaction(chat_id: int, message_id: int, user_id: int,
                 target_id: int) -> tuple[bool, int]:
    """تفاعل واحد لكل عضو في المجموعة نهائيًا، حتى لو اتعمل كارت جديد.

    المفتاح (المجموعة + العضو) مش (الرسالة + العضو). بيرجع (جديد؟, العدد الحالي).
    """
    with _lock:
        seen = one("SELECT 1 AS x FROM reaction_members "
                   "WHERE chat_id=? AND user_id=?", (chat_id, user_id))
        if seen:
            return False, reaction_count(chat_id, target_id)
        execute("INSERT INTO reaction_members "
                "(chat_id, user_id, target_id, message_id) VALUES (?, ?, ?, ?) "
                "ON CONFLICT DO NOTHING",
                (chat_id, user_id, target_id, message_id))
        return True, bump_reaction(chat_id, target_id)


def reaction_count(chat_id: int, target_id: int) -> int:
    return int(scalar(
        "SELECT count FROM reactions WHERE chat_id=? AND target_id=?",
        (chat_id, target_id), 0))


def log(chat_id: int, action: str, actor: int = 0, target: int = 0,
        detail: str = "") -> None:
    execute("INSERT INTO logs (chat_id, action, actor, target, detail) "
            "VALUES (?, ?, ?, ?, ?)", (chat_id, action, actor, target, detail))
