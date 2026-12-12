"""مرآة JSON لكل مستخدم: data/users/<user_id>.json

SQLite هو المصدر الحقيقي، والملف ده نسخة مقروءة بتتحدث كل مرة الكارت بيظهر
أو رتبته بتتغير. لو الملفات مش قابلة للكتابة (سيرفر read-only) البوت بيكمل
شغله عادي ويسجل في اللوج بس.
"""
from __future__ import annotations

import json
import logging
import os

import db
from config import cfg

log = logging.getLogger(__name__)


def users_dir() -> str:
    base = os.path.dirname(os.path.abspath(cfg.db_path)) or "data"
    return os.path.join(base, "users")


def path_for(user_id: int) -> str:
    return os.path.join(users_dir(), f"{int(user_id)}.json")


def write(user_id: int, data: dict) -> bool:
    """بيكتب في الداتابيز (لو Postgres) وفي الملف لو المكان قابل للكتابة."""
    text = json.dumps(data, ensure_ascii=False, indent=2)
    ok_db = False
    if db.is_postgres():
        try:
            db.save_user_json(int(user_id), text)
            ok_db = True
        except Exception as exc:  # noqa: BLE001
            log.warning("user json db write failed for %s: %s", user_id, exc)
    return _write_file(user_id, text) or ok_db


def _write_file(user_id: int, text: str) -> bool:
    path = path_for(user_id)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = f"{path}.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
        return True
    except OSError as exc:
        log.warning("user json write failed for %s: %s", user_id, exc)
        return False


def read(user_id: int) -> dict | None:
    try:
        with open(path_for(user_id), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        pass
    if db.is_postgres():
        try:
            text = db.load_user_json(int(user_id))
            if text:
                return json.loads(text)
        except Exception as exc:  # noqa: BLE001
            log.warning("user json db read failed for %s: %s", user_id, exc)
    return None


def refresh(chat_id: int, user_id: int, **extra) -> bool:
    """تحديث الملف من الداتابيز (من غير أي شبكة)."""
    old = read(user_id) or {}
    row = db.one("SELECT first_name, username FROM users WHERE user_id=?",
                 (user_id,))
    rank = db.rank_of(chat_id, user_id)
    data = {
        "id": int(user_id),
        "full_name": (row["first_name"] if row else "") or old.get("full_name", ""),
        "username": (row["username"] if row else "") or old.get("username", ""),
        "chat_id": int(chat_id),
        "rank": rank,
        "rank_label": old.get("rank_label", ""),
        "messages": db.messages_count(chat_id, user_id),
        "photos": old.get("photos", 0),
        "updated_at": _now(),
    }
    data.update(extra)
    return write(user_id, data)


def _now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat(timespec="seconds")
