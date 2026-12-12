"""الاشتراك الإجباري: قنوات لكل المجموعات + قنوات للبوت في الخاص.

كل القوايم متخزنة في جدول settings بـ chat_id=0 (JSON) عشان تفضل موجودة على
Postgres كمان:

- sub:groups  → قنوات الاشتراك الإجباري في كل المجموعات
- sub:bot     → قنوات الاشتراك الإجباري لاستخدام البوت في الخاص

كل قناة متخزنة كـ {"handle": "@name" أو "-100...", "title": الاسم, "url": اللينك}.
الفحص حقيقي بـ get_chat_member وبيتكاش شوية عشان المجموعات المزدحمة.
"""
from __future__ import annotations

import html
import json
import logging

import cache, db
from config import cfg
from helpers import member_status

log = logging.getLogger(__name__)

KEYS = {"groups": "sub:groups", "bot": "sub:bot"}
SUBSCRIBED = ("member", "administrator", "creator")
MAX_CHANNELS = 10

# نصوص
GROUP_WARN = "مرحبا {mention} يجب عليك الاشتراك في قناة السورس اولا"
PRIVATE_GATE = "عذرآ عزيزي يرجى الاشتراك في قناة السورس اولا لاستخدام البوت"
ASK_CHANNEL = "ارسل قناة الاشتراك الاجباري"
ADDED = "تم اضافة اشتراك اجباري"
NOT_YOURS = "عذرآ عزيزي الامر ليس لك"


# --------------------------------------------------------------- التخزين

def _is_id(handle: str) -> bool:
    return handle.lstrip("-").isdigit()


def normalize(raw: str) -> str:
    """@name أو لينك أو ايدي صيغة موحدة."""
    text = (raw or "").strip()
    if not text:
        return ""
    if text.lstrip("-").isdigit():
        return text
    if "t.me/" in text:
        text = text.split("t.me/", 1)[1]
    text = text.split("/")[0].split("?")[0].strip()
    return "@" + text.lstrip("@")


def link_for(handle: str) -> str:
    return "" if _is_id(handle) else f"https://t.me/{handle.lstrip('@')}"


def load(kind: str) -> list[dict]:
    raw = db.get(0, KEYS[kind], "")
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return []
    out = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        handle = normalize(str(item.get("handle", "")))
        if not handle:
            continue
        out.append({
            "handle": handle,
            "title": str(item.get("title") or handle),
            "url": str(item.get("url") or link_for(handle)),
        })
    return out


def save(kind: str, items: list[dict]) -> None:
    db.set_(0, KEYS[kind], json.dumps(items[:MAX_CHANNELS], ensure_ascii=False))


def add(kind: str, handle: str, title: str = "", url: str = "") -> bool:
    handle = normalize(handle)
    if not handle:
        return False
    items = load(kind)
    if any(i["handle"] == handle for i in items):
        return False
    items.append({"handle": handle, "title": title or handle,
                  "url": url or link_for(handle)})
    save(kind, items)
    return True


def clear(kind: str) -> int:
    n = len(load(kind))
    db.unset(0, KEYS[kind])
    return n


def handles(kind: str) -> list[str]:
    return [i["handle"] for i in load(kind)]


async def resolve(bot, raw: str) -> dict | None:
    """يتأكد إن القناة/المجموعة موجودة ويجيب اسمها ولينكها."""
    handle = normalize(raw)
    if not handle:
        return None
    target = int(handle) if _is_id(handle) else handle
    title = handle
    url = link_for(handle)
    try:
        chat = await bot.get_chat(target)
    except Exception as exc:  # noqa: BLE001
        log.info("forcesub: cannot resolve %s: %s", handle, exc)
        return None
    title = getattr(chat, "title", "") or handle
    username = getattr(chat, "username", "") or ""
    if username:
        url = f"https://t.me/{username}"
    elif not url:
        try:
            url = await bot.export_chat_invite_link(chat.id)
        except Exception:  # noqa: BLE001
            url = ""
    return {"handle": handle, "title": title, "url": url}


# ------------------------------------------------------------------ الفحص

def _target(handle: str):
    return int(handle) if _is_id(handle) else handle


async def is_member(bot, handle: str, user_id: int) -> bool:
    """عضو مشترك فعلاً؟ الفحص متكاش، وبيفتح لو البوت مش قادر يشوف."""
    key = f"submember:{handle}:{user_id}"

    async def fetch() -> bool:
        try:
            member = await bot.get_chat_member(_target(handle), user_id)
        except Exception as exc:  # noqa: BLE001
            text = str(exc).lower()
            if "user not found" in text or "participant" in text:
                return False        # مش عضو أصلاً
            log.warning(
                "تحذير: مش قادر أتحقق من اشتراك %s في %s — لازم البوت يكون "
                "أدمن في القناة عشان بوابة الاشتراك تشتغل، وكمان أدمن في "
                "المجموعة عشان يمسح رسايل اللي مش مشترك. (%s)",
                user_id, handle, exc)
            return True             # فشل حقيقي: بنسيب العضو يعدي
        return member_status(member) in SUBSCRIBED

    return bool(await cache.get_async(key, fetch))


async def missing(bot, kind_or_handles, user_id: int) -> list[str]:
    """القنوات اللي المستخدم مش مشترك فيها."""
    items = (load(kind_or_handles) if isinstance(kind_or_handles, str)
             else kind_or_handles)
    out = []
    for item in items:
        handle = item["handle"] if isinstance(item, dict) else str(item)
        if not await is_member(bot, handle, user_id):
            out.append(handle)
    return out


def forget(user_id: int) -> None:
    """يمسح كاش الفحص لمستخدم (بعد ما يشترك)."""
    cache.invalidate_prefix(f"submember:")
    for handle in handles("groups") + handles("bot"):
        cache.invalidate(f"submember:{handle}:{user_id}")


# --------------------------------------------------------------- الكيبوردات

def join_buttons(kind: str, only: list[str] | None = None):
    """أزرار القنوات (اسم كل قناة) + زرار تحقق."""
    from aiogram.types import InlineKeyboardButton

    items = load(kind)
    if only:
        items = [i for i in items if i["handle"] in only] or items
    buttons = []
    for item in items:
        url = item.get("url") or link_for(item["handle"])
        if not url:
            continue
        buttons.append(InlineKeyboardButton(
            text=item.get("title") or item["handle"], url=url))
    return buttons


def has_channels(kind: str) -> bool:
    return bool(load(kind))
