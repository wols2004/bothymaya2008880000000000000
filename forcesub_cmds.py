"""أوامر وبوابة الاشتراك الإجباري (لكل المجموعات وللبوت في الخاص)."""
from __future__ import annotations

import logging
import time

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

import forcesub
from helpers import Ctx, staff

log = logging.getLogger(__name__)
router = Router(name="forcesub")

ACTIONS: dict[str, object] = {}


def action(name: str):
    def deco(fn):
        ACTIONS[name] = fn
        return fn
    return deco


# الخطوات المؤقتة: (chat_id, user_id) -> وقت البدء
PENDING: dict[tuple[int, int], float] = {}
PENDING_TTL = 600.0


def _pending_get(chat_id: int, user_id: int) -> float | None:
    started = PENDING.get((chat_id, user_id))
    if started is None:
        return None
    if time.time() - started > PENDING_TTL:
        PENDING.pop((chat_id, user_id), None)
        return None
    return started


def _pending_drop(chat_id: int, user_id: int) -> None:
    PENDING.pop((chat_id, user_id), None)


def cancel_kb(chat_id: int, user_id: int):
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="تراجع",
                                callback_data=f"subcancel:{chat_id}:{user_id}"))
    return kb.as_markup()


# --------------------------------------------------------------- الأوامر

@action("forcesub_add")
async def cmd_forcesub(ctx: Ctx) -> None:
    """«اشتراك اجباري»: البوت يطلب قناة الاشتراك الاجباري."""
    if not ctx.is_group:
        await ctx.reply("الأمر ده جوه المجموعة.")
        return
    if not await staff(ctx):
        return
    PENDING[(ctx.chat_id, ctx.user_id)] = time.time()
    await ctx.reply(forcesub.ASK_CHANNEL,
                    reply_markup=cancel_kb(ctx.chat_id, ctx.user_id))


@action("forcesub_clear")
async def cmd_forcesub_clear(ctx: Ctx) -> None:
    """«ازاله اشتراك اجباري»: يمسح كل قنوات الاشتراك الاجباري مرة واحدة."""
    if not ctx.is_group:
        await ctx.reply("الأمر ده جوه المجموعة.")
        return
    if not await staff(ctx):
        return
    _pending_drop(ctx.chat_id, ctx.user_id)
    removed = forcesub.clear("groups")
    if not removed:
        await ctx.reply("مفيش اشتراك اجباري متخزن أصلاً.")
        return
    await ctx.reply(f"تم ازالة الاشتراك الاجباري — اتشالت "
                    f"<code>{removed}</code> قناة.")


# --------------------------------------------------- استقبال القناة نفسها

def _is_pending(message: Message) -> bool:
    user = message.from_user
    if user is None or user.is_bot:
        return False
    if message.chat.type not in ("group", "supergroup"):
        return False
    return _pending_get(message.chat.id, user.id) is not None


@router.message(_is_pending)
async def on_channel(message: Message, bot: Bot) -> None:
    user = message.from_user
    text = (message.text or "").strip()
    if text in ("الغاء", "إلغاء", "تراجع", "/cancel"):
        _pending_drop(message.chat.id, user.id)
        await message.reply("اتلغى.")
        return
    info = await forcesub.resolve(bot, text)
    if info is None:
        await message.reply("مش لاقي القناة دي. ابعت @اسم القناة أو الايدي.")
        return
    _pending_drop(message.chat.id, user.id)
    added = forcesub.add("groups", info["handle"], info["title"], info["url"])
    if not added:
        await message.reply("القناة دي متضافة قبل كده.")
        return
    await message.reply(forcesub.ADDED)


# ------------------------------------------------------------- كولباكات

@router.callback_query(F.data.startswith("subcancel:"))
async def cb_cancel(call: CallbackQuery) -> None:
    parts = call.data.split(":")
    chat_id = int(parts[1]) if parts[1].lstrip("-").isdigit() else call.message.chat.id
    owner_id = int(parts[2])
    if call.from_user.id != owner_id:
        await call.answer(forcesub.NOT_YOURS, show_alert=True)
        return
    _pending_drop(chat_id, owner_id)
    await call.answer("تم التراجع")
    try:
        await call.message.edit_text("تم التراجع عن اضافة الاشتراك الاجباري.")
    except Exception:  # noqa: BLE001
        pass


@router.callback_query(F.data.startswith("gsub:check:"))
async def cb_group_check(call: CallbackQuery) -> None:
    """زرار «تحقق» في تنبيه المجموعة."""
    missed = await forcesub.missing(call.bot, "groups", call.from_user.id)
    if missed:
        await call.answer("لسه مش مشترك في القناة.", show_alert=True)
        return
    forcesub.forget(call.from_user.id)
    try:
        await call.message.delete()
    except Exception:  # noqa: BLE001
        pass
    await call.answer("تم التحقق")
