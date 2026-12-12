"""أدوات مشتركة للهاندلرات."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from aiogram import Bot
from aiogram.types import Message

import db, ranks, texts

log = logging.getLogger(__name__)


@dataclass
class Ctx:
    bot: Bot
    message: Message
    action: str = ""
    arg: str = ""
    rest: str = ""
    data: dict = field(default_factory=dict)

    @property
    def chat_id(self) -> int:
        return self.message.chat.id

    @property
    def user_id(self) -> int:
        return self.message.from_user.id if self.message.from_user else 0

    @property
    def is_group(self) -> bool:
        return self.message.chat.type in ("group", "supergroup")

    @property
    def text(self) -> str:
        return self.message.text or ""

    async def reply(self, text: str, **kw) -> Message | bool:
        kw.setdefault("parse_mode", "HTML")
        kw.setdefault("disable_web_page_preview", True)
        try:
            return await self.message.reply(text, **kw)
        except Exception:  # noqa: BLE001
            return False


def member_status(member) -> str:
    """حالة العضو كنص عادي (aiogram بيرجّع Enum في النسخ الجديدة)."""
    status = getattr(member, "status", "")
    return str(getattr(status, "value", status))


RIGHT_LABELS = {
    "can_delete_messages": "حذف الرسائل",
    "can_restrict_members": "حظر الأعضاء",
    "can_pin_messages": "تثبيت الرسائل",
    "can_invite_users": "دعوة الأعضاء",
    "can_manage_chat": "إدارة المجموعة",
}


async def bot_problem(bot: Bot, chat_id: int, right: str = "") -> str | None:
    """سبب عربي واضح لو البوت نفسه مش قادر، وإلا None."""
    try:
        me_id = getattr(bot, "id", 0) or (await bot.get_me()).id
        member = await bot.get_chat_member(chat_id, me_id)
    except Exception as exc:  # noqa: BLE001
        log.info("bot rights check failed for %s: %s", chat_id, exc)
        return "مش عارف أتأكد من صلاحياتي في المجموعة، جرّب تاني."
    status = member_status(member)
    if status not in ("administrator", "creator"):
        return "البوت مش أدمن في المجموعة. ارفعه أدمن وبعدها جرّب."
    if right and status == "administrator" and not bool(getattr(member, right, False)):
        label = RIGHT_LABELS.get(right, right)
        return f"صلاحية «{label}» مش مفعّلة للبوت. افتح إعدادات المشرفين وفعّلها."
    return None


async def target_problem(bot: Bot, chat_id: int, target_id: int) -> str | None:
    """سبب عربي واضح لو الهدف نفسه مانع العملية، وإلا None."""
    if not target_id:
        return None
    try:
        member = await bot.get_chat_member(chat_id, target_id)
    except Exception as exc:  # noqa: BLE001
        log.info("target check failed for %s: %s", target_id, exc)
        return None
    status = member_status(member)
    if status == "creator":
        return "ده مالك المجموعة، مش ممكن أتصرف فيه."
    if status == "administrator":
        return "ده مشرف في المجموعة. شيله من المشرفين الأول وبعدها جرّب."
    return None


async def mod_reason(bot: Bot, chat_id: int, exc: Exception,
                     right: str = "", target_id: int = 0) -> str:
    """نص الرد الحقيقي: صلاحية البوت، أو حالة الهدف، أو رفض تيليجرام نفسه."""
    reason = await bot_problem(bot, chat_id, right)
    if reason:
        return reason
    reason = await target_problem(bot, chat_id, target_id)
    if reason:
        return reason
    detail = str(getattr(exc, "message", "") or exc).strip()
    if detail:
        return f"تيليجرام رفض العملية: {detail}"
    return texts.BOT_NEED_ADMIN


def mention(user_id: int, name: str) -> str:
    safe = (name or "عضو").replace("<", "").replace(">", "")
    return f'<a href="tg://user?id={user_id}">{safe}</a>'


def name_of(user_id: int) -> str:
    row = db.one("SELECT first_name FROM users WHERE user_id=?", (user_id,))
    return str(row["first_name"]) if row and row["first_name"] else str(user_id)


async def staff(ctx: Ctx) -> bool:
    """هل المستخدم إداري؟ (بيرد لو لأ)"""
    if await ranks.is_staff(ctx.message, ctx.user_id):
        return True
    await ctx.reply(texts.NO_PERMISSION)
    return False


async def owner_only(ctx: Ctx) -> bool:
    from config import cfg
    if cfg.is_owner(ctx.user_id):
        return True
    await ctx.reply("الأمر ده لمالك البوت بس.")
    return False


def parse_target(message: Message) -> tuple[int, str] | None:
    """العضو المستهدف: بالرد عليه، أو بالايدي في نص الرسالة."""
    rt = message.reply_to_message
    if rt and rt.from_user:
        return rt.from_user.id, rt.from_user.full_name
    parts = (message.text or "").split()
    for part in reversed(parts):
        if part.lstrip("-").isdigit() and len(part.lstrip("-")) >= 5:
            uid = int(part)
            return uid, name_of(uid)
    return None


async def require_target(ctx: Ctx) -> tuple[int, str] | None:
    target = parse_target(ctx.message)
    if target is None:
        await ctx.reply(texts.NEED_REPLY)
    return target


def arg_after(message: Message, trigger_words: int) -> str:
    """النص اللي بعد الأمر."""
    parts = (message.text or "").split(maxsplit=trigger_words)
    return parts[trigger_words].strip() if len(parts) > trigger_words else ""


def can_act_on(ctx: Ctx, target_id: int) -> bool:
    """حماية: مينفعش تتصرف في حد أعلى منك أو في نفسك."""
    if target_id == ctx.user_id:
        return False
    return True
