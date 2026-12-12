"""نظام الرتب.

الترتيب: مالك البوت (env) > منشئ المجموعة > مدير > ادمن > مميز > عضو.
الرتبة الأعلى تقدر تتصرف في الأقل، ومحدش يقدر يتصرف في اللي فوقه.
"""
from __future__ import annotations

from dataclasses import dataclass

from aiogram.types import ChatMemberAdministrator, ChatMemberOwner, Message

import db
from config import cfg


@dataclass(frozen=True)
class Rank:
    key: str
    name: str
    level: int
    aliases: tuple[str, ...] = ()


RANKS: tuple[Rank, ...] = (
    Rank("owner", "مالك البوت", 100, ("مالك", "المالك", "مطور اساسي")),
    Rank("developer", "مطور", 90, ("مطور", "المطور", "مطور البوت")),
    Rank("creator_primary", "منشئ اساسي", 85,
         ("منشئ اساسي", "المنشئ الاساسي", "المنشيئن الاساسي", "منشئ رئيسي")),
    Rank("creator", "منشئ", 80, ("منشئ", "المنشئ", "المنشيئن")),
    Rank("manager", "مدير", 60, ("مدير", "المدير", "مشرف", "المشرف")),
    Rank("admin", "ادمن", 40, ("ادمن", "الادمن", "اداري", "ادمنيه", "الادمنيه")),
    Rank("vip", "مميز", 20, ("مميز", "المميز", "رمميز")),
    # رتبة عامة (chat_id=0) بنفس مستوى المالك، عشان مطور السورس يستخدم نفس الأوامر
    Rank("sourcedev", "مطور سورس", 100, ("مطور سورس", "مطورين السورس")),
)

RANK_BY_KEY = {r.key: r for r in RANKS}
RANK_BY_NAME = {n: r for r in RANKS for n in (r.name,) + r.aliases}


def level_of(key: str) -> int:
    if not key:
        return 0
    r = RANK_BY_KEY.get(key)
    return 0 if r is None else r.level


def key_for_level(level: int) -> str:
    """أعلى رتبة مستوىها أقل من أو يساوي المستوى المعطى."""
    best = ""
    best_level = -1
    for r in RANKS:
        if r.level <= level and r.level > best_level:
            best, best_level = r.key, r.level
    return best


def name_of(key: str) -> str:
    if not key:
        return "عضو"
    r = RANK_BY_KEY.get(key)
    return "عضو" if r is None else r.name


async def telegram_status(message: Message, user_id: int) -> str:
    """حالة العضو في تيليجرام: creator / administrator / member / ..."""
    try:
        member = await message.bot.get_chat_member(message.chat.id, user_id)
    except Exception:
        return "member"
    if isinstance(member, ChatMemberOwner):
        return "creator"
    if isinstance(member, ChatMemberAdministrator):
        return "administrator"
    from helpers import member_status
    return member_status(member) or "member"


async def effective_level(message: Message, user_id: int) -> int:
    """أعلى صلاحية يملكها المستخدم فعلًا في هذه المجموعة."""
    if cfg.is_owner(user_id):
        return 100
    if db.rank_of(0, user_id) == "sourcedev":   # رتبة عامة لكل المجموعات
        return 100
    status = await telegram_status(message, user_id)
    if status == "creator":
        return 85
    best = level_of(db.rank_of(message.chat.id, user_id))
    if status == "administrator":
        best = max(best, 40)
    return best


async def is_staff(message: Message, user_id: int) -> bool:
    """هل يملك صلاحية استخدام أوامر الإدارة؟ (ادمن فما فوق)"""
    return await effective_level(message, user_id) >= 40


async def can_manage(message: Message, actor: int, target: int) -> bool:
    """هل يقدر actor يتصرف في target؟"""
    if actor == target:
        return False
    if cfg.is_owner(actor):
        return True
    if cfg.is_owner(target):
        return False
    a = await effective_level(message, actor)
    t = await effective_level(message, target)
    return a > t


def rank_triggers() -> dict[str, tuple[str, str]]:
    """trigger -> (op, rank_key) لكل أوامر الرفع/التنزيل/المسح/القوائم."""
    out: dict[str, tuple[str, str]] = {}
    for r in RANKS:
        if r.key in ("owner", "sourcedev"):   # مش رتبة مجموعة: أوامرها في registry
            continue
        for n in (r.name,) + r.aliases:
            out[f"رفع {n}"] = ("promote", r.key)
            out[f"تنزيل {n}"] = ("demote", r.key)
            out[f"مسح {n}"] = ("clear", r.key)
            out[f"{n}ين"] = ("show", r.key)
            out[f"قائمة {n}ين"] = ("show", r.key)
            out[f"قائمه {n}ين"] = ("show", r.key)
            out[f"{n}ية"] = ("show", r.key)
    out.update({
        "المنشئين الاساسي": ("show", "creator_primary"),
        "قائمه المنشئين الاساسي": ("show", "creator_primary"),
        "قائمة المنشئين الاساسي": ("show", "creator_primary"),
        "قائمه المنشيئن الاساسي": ("show", "creator_primary"),
        "قائمة المنشيئن الاساسي": ("show", "creator_primary"),
        "مسح المنشئين الاساسي": ("clear", "creator_primary"),
        "رفع المنشئ اساسي": ("promote", "creator_primary"),
        "رفع منشئ اساسي": ("promote", "creator_primary"),
        "تنزيل المنشئ اساسي": ("demote", "creator_primary"),
        "تنزيل منشئ اساسي": ("demote", "creator_primary"),
        "رفع مطور": ("promote", "developer"),
        "تنزيل مطور": ("demote", "developer"),
        "مسح المطورين": ("clear", "developer"),
        "المطورين": ("show", "developer"),
        "الادمنية": ("show", "admin"),
        "الادمنيه": ("show", "admin"),
        "المدراء": ("show", "manager"),
        "قائمه المدراء": ("show", "manager"),
        "المميزين": ("show", "vip"),
        "قائمه المميزين": ("show", "vip"),
        "المنشئين": ("show", "creator"),
        "المنشيئن": ("show", "creator"),
        "مسح الادمنيه": ("clear", "admin"),
        "مسح الادمنية": ("clear", "admin"),
        "مسح المدراء": ("clear", "manager"),
        "مسح المميزين": ("clear", "vip"),
        "مسح المنشئين": ("clear", "creator"),
        "رتبتي": ("myrank", ""),
        "رتبته": ("hisrank", ""),
        "الرتبه": ("myrank", ""),
        "كشف": ("whois", ""),
        "تنزيل الكل": ("clear_all", ""),
    })
    return out


RANK_TRIGGERS = rank_triggers()
