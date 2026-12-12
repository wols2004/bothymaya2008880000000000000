"""لوحة التحكم — كيبوردات إنلاين."""
from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

import db
from locks import LOCKS, LOCKS_BY_KEY, state


def panel_home(chat_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="الأقفال", callback_data="p:locks")
    kb.button(text="الترحيب", callback_data="p:welcome")
    kb.button(text="الاشتراك", callback_data="p:sub")
    kb.button(text="الردود", callback_data="p:replies")
    kb.button(text="الرتب", callback_data="p:ranks")
    kb.button(text="إحصائيات", callback_data="p:stats")
    kb.adjust(2, 2, 2)
    return kb.as_markup()


def panel_locks(chat_id: int, page: int = 0, per_page: int = 8) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    start = page * per_page
    chunk = LOCKS[start:start + per_page]
    for spec in chunk:
        on, mode = state(db.get(chat_id, f"lock:{spec.key}", "off"))
        mark = "" if on else ""
        suffix = f" ({mode})" if on and mode != "delete" else ""
        kb.button(text=f"{mark} {spec.name}{suffix}", callback_data=f"p:lk:{spec.key}")
    kb.adjust(2)
    nav = InlineKeyboardBuilder()
    if page > 0:
        nav.button(text="السابق", callback_data=f"p:locks:{page-1}")
    if start + per_page < len(LOCKS):
        nav.button(text="التالي", callback_data=f"p:locks:{page+1}")
    nav.button(text="فتح الكل", callback_data="p:unlockall")
    nav.button(text="رجوع", callback_data="p:home")
    nav.adjust(2, 2)
    for row in nav.export():
        kb.row(*row)
    return kb.as_markup()


def panel_lock_detail(key: str, on: bool, mode: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    if on:
        kb.button(text="فتح", callback_data=f"p:lkoff:{key}")
    else:
        kb.button(text="قفل", callback_data=f"p:lkon:{key}")
    for m, label in (("delete", "حذف"), ("warn", "تحذير"), ("kick", "طرد"), ("mute", "كتم")):
        kb.button(text=f"{'» ' if on and mode == m else ''}{label}",
                  callback_data=f"p:lkm:{key}:{m}")
    kb.button(text="رجوع", callback_data="p:locks")
    kb.adjust(2, 2, 2, 1)
    return kb.as_markup()


def panel_welcome(chat_id: int) -> InlineKeyboardMarkup:
    on = bool(db.get_group(chat_id).get("welcome_on"))
    kb = InlineKeyboardBuilder()
    kb.button(text="تعطيل" if on else "تفعيل",
              callback_data="p:welcome:toggle")
    kb.button(text="تغيير النص", callback_data="p:welcome:text")
    kb.button(text="رجوع", callback_data="p:home")
    kb.adjust(2, 1)
    return kb.as_markup()


def panel_sub(chat_id: int) -> InlineKeyboardMarkup:
    on = db.get(chat_id, "forcesub:on", "0") == "1"
    kb = InlineKeyboardBuilder()
    kb.button(text="تعطيل" if on else "تفعيل", callback_data="p:sub:toggle")
    kb.button(text="رجوع", callback_data="p:home")
    kb.adjust(2)
    return kb.as_markup()


def back_home() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="رجوع", callback_data="p:home")
    return kb.as_markup()


def confirm_kb(action: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="أيوه", callback_data=f"p:yes:{action}")
    kb.button(text="لا", callback_data="p:no")
    kb.adjust(2)
    return kb.as_markup()
