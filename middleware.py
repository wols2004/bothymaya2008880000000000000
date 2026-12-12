"""Middleware: تسجيل الأعضاء، حماية الأقفال، الاشتراك الإجباري."""
from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware, Bot
from aiogram.types import ChatPermissions, Message

import cache, db, game, locks, ranks, texts
from helpers import member_status, mention
from config import cfg

log = logging.getLogger(__name__)


def _is_group(m: Message) -> bool:
    return m.chat.type in ("group", "supergroup")


class MuteMiddleware(BaseMiddleware):
    """الكتم: أي رسالة من عضو مكتوم بتتحذف فورًا قبل أي فلتر تاني.

    الكتم مش تقييد صلاحيات: العضو بيفضل يكتب، بس كل رسالة بتتمسح.
    """

    async def __call__(
        self,
        handler: Callable[[Message, dict[str, Any]], Awaitable[Any]],
        event: Message,
        data: dict[str, Any],
    ) -> Any:
        m = event
        user = m.from_user
        if user is None or user.is_bot or not _is_group(m):
            return await handler(m, data)
        try:
            muted = db.is_muted(m.chat.id, user.id)
        except Exception as exc:  # noqa: BLE001
            log.warning("mute check failed (%s)", exc)
            muted = False
        if not muted:
            return await handler(m, data)
        try:
            await m.delete()
        except Exception as exc:  # noqa: BLE001
            log.info("mute delete failed (%s)", exc)
        return None


class SyncMiddleware(BaseMiddleware):
    """يسجل المستخدم والمجموعة ويزود عدادات الرسائل."""

    async def __call__(
        self,
        handler: Callable[[Message, dict[str, Any]], Awaitable[Any]],
        event: Message,
        data: dict[str, Any],
    ) -> Any:
        user = event.from_user
        if user and not user.is_bot:
            db.save_user(user.id, user.first_name or "", user.username or "")
        if _is_group(event):
            db.touch_group(event.chat.id, event.chat.title or "")
            if user and not user.is_bot:
                db.bump_member(event.chat.id, user.id)
                db.bump_counter(event.chat.id, "messages")
        return await handler(event, data)


class GuardMiddleware(BaseMiddleware):
    """وضع التطوير + الحظر العام + المجموعات المحظورة.

    - مجموعة محظورة: البوت مابيردش خالص.
    - مستخدم محظور من البوت: بيتجاهله في كل مكان.
    - وضع التطوير: أي مستخدم (غير المالك) بياخد رسالة وضع التطوير وزرار القناة.
    """

    async def __call__(
        self,
        handler: Callable[[Message, dict[str, Any]], Awaitable[Any]],
        event: Message,
        data: dict[str, Any],
    ) -> Any:
        import devpanel

        m = event
        user = m.from_user
        if user is None or user.is_bot:
            return await handler(m, data)

        if _is_group(m) and devpanel.group_banned(m.chat.id):
            return None

        if cfg.is_owner(user.id):
            return await handler(m, data)

        if devpanel.user_banned(user.id):
            return None

        if devpanel.dev_mode():
            try:
                await m.answer(devpanel.DEV_MODE_TEXT,
                               reply_markup=devpanel.dev_mode_kb())
            except Exception:  # noqa: BLE001
                pass
            return None

        return await handler(m, data)


class ForcedSubMiddleware(BaseMiddleware):
    """الاشتراك الإجباري في كل المجموعات: مسح رسالة اللي مش مشترك + تنبيه."""

    async def __call__(
        self,
        handler: Callable[[Message, dict[str, Any]], Awaitable[Any]],
        event: Message,
        data: dict[str, Any],
    ) -> Any:
        from aiogram.types import InlineKeyboardButton
        from aiogram.utils.keyboard import InlineKeyboardBuilder

        import devpanel, forcesub

        m = event
        user = m.from_user
        if user is None or user.is_bot or not _is_group(m):
            return await handler(m, data)
        if not forcesub.has_channels("groups"):
            return await handler(m, data)
        if cfg.is_owner(user.id) or devpanel.is_source_dev(user.id):
            return await handler(m, data)

        # الأدمنية في المجموعة مستثنيين
        status = await cache.get_async(
            f"gstatus:{m.chat.id}:{user.id}",
            lambda: ranks.telegram_status(m, user.id))
        if status in ("creator", "administrator"):
            return await handler(m, data)

        bot: Bot = data["bot"]
        miss = await forcesub.missing(bot, "groups", user.id)
        if not miss:
            return await handler(m, data)

        try:
            await m.delete()
        except Exception as exc:  # noqa: BLE001
            log.warning(
                "تحذير: مش قادر أمسح رسالة اللي مش مشترك في %s — لازم البوت "
                "يكون أدمن في المجموعة (صلاحية حذف الرسائل). (%s)",
                m.chat.id, exc)

        kb = InlineKeyboardBuilder()
        for button in forcesub.join_buttons("groups", miss):
            kb.row(button)
        kb.row(InlineKeyboardButton(text="تحقق",
                                    callback_data=f"gsub:check:{m.chat.id}"))
        await m.answer(
            forcesub.GROUP_WARN.format(mention=mention(user.id, user.first_name)),
            reply_markup=kb.as_markup(), parse_mode="HTML")
        return None


class LockMiddleware(BaseMiddleware):
    """يطبّق الأقفال على رسائل الأعضاء قبل أي هاندلر تاني."""

    async def __call__(
        self,
        handler: Callable[[Message, dict[str, Any]], Awaitable[Any]],
        event: Message,
        data: dict[str, Any],
    ) -> Any:
        m = event
        if not _is_group(m) or not m.from_user or m.from_user.is_bot:
            return await handler(m, data)
        chat_id = m.chat.id

        # جولة اللعبة الشغالة بتاخد الأولوية
        if game.check(chat_id, m.text or ""):
            db.bump_counter(chat_id, f"points:{m.from_user.id}")
            await m.reply("مبروك، النقطة ليك.")
            return None

        if not db.is_active(chat_id):
            return await handler(m, data)

        settings = cache.get(f"settings:{chat_id}", lambda: db.all_settings(chat_id))
        active = [(k, v) for k, v in settings.items()
                  if k.startswith("lock:") and v.startswith("on")]
        if not active:
            return await handler(m, data)

        # بنفحص المحتوى الأول، وبنسأل تيليجرام عن الصلاحية بس لو فيه مخالفة
        hit: tuple[locks.LockSpec, str] | None = None
        for key, raw in active:
            on, mode = locks.state(raw)
            if not on:
                continue
            spec = locks.LOCKS_BY_KEY.get(key[5:])
            if spec is None or not spec.check:
                continue
            try:
                if locks.detect(m, spec.check):
                    hit = (spec, mode)
                    break
            except Exception:  # noqa: BLE001
                continue

        if hit is None:
            return await handler(m, data)

        staff_flag = await cache.get_async(
            f"staff:{chat_id}:{m.from_user.id}",
            lambda: ranks.is_staff(m, m.from_user.id))
        if staff_flag:
            return await handler(m, data)

        await _punish(m, hit[0], hit[1])
        return None


async def _punish(m: Message, spec: locks.LockSpec, mode: str) -> None:
    chat_id = m.chat.id
    name = m.from_user.full_name if m.from_user else "عضو"
    reason = f"قفل {spec.name}"
    try:
        await m.delete()
    except Exception:  # noqa: BLE001
        pass

    if mode == "warn":
        await m.answer(texts.PUNISH_WARN.format(name=name, reason=reason))
        return
    if mode == "kick":
        try:
            await m.bot.ban_chat_member(chat_id, m.from_user.id)
            await m.bot.unban_chat_member(chat_id, m.from_user.id)
        except Exception:  # noqa: BLE001
            pass
        await m.answer(texts.PUNISH_KICK.format(name=name, reason=reason))
        return
    if mode == "mute":
        try:
            db.add_mute(chat_id, m.from_user.id)
        except Exception:  # noqa: BLE001
            pass
        await m.answer(texts.PUNISH_MUTE.format(name=name, reason=reason))
        return


class ForceSubMiddleware(BaseMiddleware):
    """في الخاص: لازم يكون مشترك في قناة الاشتراك الإجباري."""

    async def __call__(
        self,
        handler: Callable[[Message, dict[str, Any]], Awaitable[Any]],
        event: Message,
        data: dict[str, Any],
    ) -> Any:
        m = event
        bot: Bot = data["bot"]
        if m.chat.type != "private" or not m.from_user:
            return await handler(m, data)
        if cfg.is_owner(m.from_user.id):
            return await handler(m, data)

        channel = db.get(0, "forcesub:channel", "") or cfg.force_sub_channel
        enabled = db.get(0, "forcesub:on", "1" if cfg.force_sub_channel else "0") == "1"
        if not channel or not enabled:
            return await handler(m, data)
        try:
            member = await bot.get_chat_member(f"@{channel.lstrip('@')}", m.from_user.id)
            if member_status(member) in ("left", "kicked"):
                raise RuntimeError
        except Exception:  # noqa: BLE001
            try:
                await m.answer(texts.FORCE_SUB.format(channel=f"@{channel.lstrip('@')}"))
            except Exception:  # noqa: BLE001
                pass
            return None
        return await handler(m, data)
