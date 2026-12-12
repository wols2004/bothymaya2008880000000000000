"""أزرار لوحة التحكم (inline)."""
from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.types import CallbackQuery

import cache, db, keyboards, locks, ranks, texts
from config import cfg

log = logging.getLogger(__name__)
router = Router(name="panel")


async def _guard(call: CallbackQuery) -> bool:
    """اللوحة للأدمنية بس، وفي المجموعات بس."""
    if call.message is None or call.message.chat.type not in ("group", "supergroup"):
        await call.answer("اللوحة جوه المجموعة.", show_alert=True)
        return False
    user_id = call.from_user.id
    if cfg.is_owner(user_id):
        return True
    if await ranks.is_staff(call.message, user_id):
        return True
    await call.answer(texts.NO_PERMISSION, show_alert=True)
    return False


@router.callback_query(F.data == "p:locks")
async def cb_locks(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    chat_id = call.message.chat.id
    settings = db.all_settings(chat_id)
    on = sum(1 for k, v in settings.items()
             if k.startswith("lock:") and v.startswith("on"))
    await call.message.edit_text(
        texts.PANEL_LOCKS.format(on=on, total=len(locks.LOCKS)),
        reply_markup=keyboards.panel_locks(chat_id),
    )
    await call.answer()


@router.callback_query(F.data.startswith("p:locks:"))
async def cb_locks_page(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    page = int(call.data.split(":")[2] or 0)
    await call.message.edit_reply_markup(
        reply_markup=keyboards.panel_locks(call.message.chat.id, page))
    await call.answer()


@router.callback_query(F.data.startswith("p:lk:"))
async def cb_lock_item(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    key = call.data.split(":")[2]
    spec = locks.LOCKS_BY_KEY.get(key)
    if spec is None:
        await call.answer("نوع غير معروف.")
        return
    on, mode = locks.state(db.get(call.message.chat.id, f"lock:{key}", "off"))
    await call.message.edit_text(
        f"<b>{spec.name}</b>\n"
        f"الحالة: {'مقفول ' if on else 'مفتوح '}\n"
        f"العقاب: {locks.MODE_LABELS.get(mode, mode)}",
        reply_markup=keyboards.panel_lock_detail(key, on, mode),
    )
    await call.answer()


@router.callback_query(F.data.startswith("p:lkon:"))
async def cb_lock_on(call: CallbackQuery) -> None:
    await _apply_lock(call, True)


@router.callback_query(F.data.startswith("p:lkoff:"))
async def cb_lock_off(call: CallbackQuery) -> None:
    await _apply_lock(call, False)


@router.callback_query(F.data.startswith("p:lkm:"))
async def cb_lock_mode(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    _, _, key, mode = call.data.split(":")
    chat_id = call.message.chat.id
    on, _old = locks.state(db.get(chat_id, f"lock:{key}", "off"))
    db.set_(chat_id, f"lock:{key}", locks.value(on, mode))
    cache.invalidate(f"settings:{chat_id}")
    await call.answer(f"العقاب: {locks.MODE_LABELS.get(mode, mode)}")
    await cb_lock_item(call)


async def _apply_lock(call: CallbackQuery, on: bool) -> None:
    if not await _guard(call):
        return
    key = call.data.split(":")[2]
    chat_id = call.message.chat.id
    _on, mode = locks.state(db.get(chat_id, f"lock:{key}", "off"))
    db.set_(chat_id, f"lock:{key}", locks.value(on, mode))
    cache.invalidate(f"settings:{chat_id}")
    await call.answer("مقفول" if on else "مفتوح")
    await cb_lock_item(call)


@router.callback_query(F.data == "p:unlockall")
async def cb_unlock_all(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    chat_id = call.message.chat.id
    for spec in locks.LOCKS:
        db.set_(chat_id, f"lock:{spec.key}", locks.value(False))
    cache.invalidate(f"settings:{chat_id}")
    await call.answer("تم فتح كل الأقفال")
    await cb_locks(call)


@router.callback_query(F.data == "p:welcome")
async def cb_welcome(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    g = db.get_group(call.message.chat.id)
    await call.message.edit_text(
        texts.PANEL_WELCOME.format(
            state="مفعّل" if g.get("welcome_on") else "متعطّل",
            text=g.get("welcome_text") or texts.WELCOME_DEFAULT),
        reply_markup=keyboards.panel_welcome(call.message.chat.id),
    )
    await call.answer()


@router.callback_query(F.data == "p:welcome:toggle")
async def cb_welcome_toggle(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    chat_id = call.message.chat.id
    new = 0 if db.get_group(chat_id).get("welcome_on") else 1
    db.set_group_field(chat_id, "welcome_on", new)
    await call.answer("مفعّل" if new else "متعطّل")
    await cb_welcome(call)


@router.callback_query(F.data == "p:welcome:text")
async def cb_welcome_text(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    await call.message.answer(
        "اكتب في المجموعة: <code>وضع ترحيب أهلاً {name} في {chat}</code>")
    await call.answer()


@router.callback_query(F.data == "p:sub")
async def cb_sub(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    chat_id = call.message.chat.id
    channel = db.get(0, "forcesub:channel", "") or cfg.force_sub_channel
    on = db.get(0, "forcesub:on", "1" if cfg.force_sub_channel else "0") == "1"
    await call.message.edit_text(
        texts.PANEL_SUB.format(
            state="مفعّل" if on else "متعطّل",
            channel=f"@{channel.lstrip('@')}" if channel else "غير محددة"),
        reply_markup=keyboards.panel_sub(chat_id),
    )
    await call.answer()


@router.callback_query(F.data == "p:sub:toggle")
async def cb_sub_toggle(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    chat_id = call.message.chat.id
    current = db.get(chat_id, "forcesub:on", "0") == "1"
    if not current and not (db.get(0, "forcesub:channel", "") or cfg.force_sub_channel):
        await call.answer("حدد القناة الأول: تعيين قناة الاشتراك @channel", show_alert=True)
        return
    db.set_(0, "forcesub:on", "0" if current else "1")
    await call.answer("تم التغيير")
    await cb_sub(call)


@router.callback_query(F.data == "p:replies")
async def cb_replies(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    chat_id = call.message.chat.id
    count = len(db.list_replies(chat_id))
    await call.message.edit_text(
        texts.PANEL_REPLIES.format(count=count),
        reply_markup=keyboards.back_home())
    await call.answer()
