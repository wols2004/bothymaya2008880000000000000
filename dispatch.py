"""الموزّع المركزي: بياخد نص الرسالة، يلاقيه في السجل، وينفذ الأمر."""
from __future__ import annotations

import logging
import re

from aiogram import Bot, F, Router
from aiogram.types import Message

import db, game, locks, texts
from config import cfg
from helpers import Ctx, mention
from registry import TRIGGERS
import registry_extra  # noqa: F401  (تسجيل الأوامر الإضافية)
import registry_fun  # noqa: F401

log = logging.getLogger(__name__)
router = Router(name="dispatch")

ZW = dict.fromkeys(map(ord, "\u200b\u200c\u200d\ufeff\u2060"), None)


def normalize(text: str) -> str:
    t = text.translate(ZW).strip()
    t = re.sub(r"\s+", " ", t)
    return t


# فهرس عادي + فهرس بالشكل المطبّع
INDEX: dict[str, tuple[str, str]] = {}
for _trig, _val in TRIGGERS.items():
    INDEX[normalize(_trig)] = _val

# أوامر بتاخد وسيط بعدها
PREFIX_TRIGGERS = (
    "اضف رد عام", "اضف رد", "حذف رد عام", "حذف رد", "اضف امر", "حذف امر",
    "وضع ترحيب", "ضع ترحيب", "وضع اسم", "وضع وصف", "وضع كلايش", "وضع الكلايش",
    "ضع قوانين", "تعيين قناة الاشتراك", "تغيير قناة الاشتراك",
    "تعيين الاشتراك الاجباري", "تغيير الاشتراك الاجباري",
    "تعيين قناة الاشتراك الاجباري", "تعين رد التواصل", "تعيين رد التواصل",
    "الرياضيات", "زخرفة", "زخرفه", "عكس", "بيع نقاطي", "بيع نقودي",
    "كتم لمدة", "ضع اسم", "وضع اسم", "ضع وصف", "وضع وصف", "تنظيف", "/rmsg",
    "اضف رسائل", "اضف تفاعل", "أضف تفاعل", "اضف رياكشن", "تغيير التفاعل",
    "تقييد لمدة", "تقييد مدة", "اذاعه", "اذاعه خاص", "اذاعه عام",
    "تفعيل start", "جلب start", "اضف رد عام", "كشف",
    "وضع بايو", "ضع بايو", "تعيين بايو", "وضع البايو",
    "وضع اسم المطور", "تعيين اسم المطور", "ضع اسم المطور",
    "وضع يوزر المطور", "تعيين يوزر المطور", "وضع معرف المطور",
    "رفع مطور سورس", "تنزيل مطور سورس",
)
PREFIX_TRIGGERS = tuple(sorted(set(PREFIX_TRIGGERS), key=len, reverse=True))


# أوامر رد جاهزة: الاسم البديل مسموح إنه ياخد الأولوية عليها
REPLY_ACTIONS = {"auto_reply", "cmd_edit"}


def _lookup(norm: str, chat_id: int | None, depth: int = 0):
    """الأمر من الفهرس، أو من الأسماء البديلة، أو أمر بياخد وسيط."""
    if depth > 5 or not norm:
        return None, ""

    # اسم بديل: كلمة واحدة بتحول على أمر تاني (وبتاخد الأولوية على رد جاهز)
    if chat_id is not None:
        head, _, tail = norm.partition(" ")
        target = db.get_alias(chat_id, head)
        if target:
            inner = target + (f" {tail}" if tail else "")
            return _lookup(normalize(inner), chat_id, depth + 1)

    hit = INDEX.get(norm)
    if hit is not None:
        return hit, ""

    for trig in PREFIX_TRIGGERS:
        if norm.startswith(trig + " "):
            rest = norm[len(trig):].strip()
            val = INDEX.get(trig)
            if val is not None:
                return val, rest
    return None, ""


def resolve(text: str, chat_id: int | None = None):
    return _lookup(normalize(text), chat_id)


def get_actions() -> dict[str, object]:
    import admin, core, devpanel_screens, forcesub_cmds, group, play
    actions: dict[str, object] = {}
    for mod in (core, group, admin, play, devpanel_screens, forcesub_cmds):
        actions.update(mod.ACTIONS)
    return actions


ACTIONS: dict[str, object] = {}


@router.message(F.new_chat_members)
async def on_new_members(message: Message, bot: Bot) -> None:
    g = db.get_group(message.chat.id)
    if not g.get("welcome_on"):
        return
    template = g.get("welcome_text") or texts.WELCOME_DEFAULT
    for member in message.new_chat_members or []:
        if member.is_bot:
            continue
        text = (template
                .replace("{name}", member.full_name)
                .replace("{username}", f"@{member.username}" if member.username else "")
                .replace("{id}", str(member.id))
                .replace("{chat}", message.chat.title or ""))
        try:
            await message.reply(text)
        except Exception:  # noqa: BLE001
            pass


@router.message(F.text)
async def on_text(message: Message, bot: Bot) -> None:
    if not message.from_user or message.from_user.is_bot:
        return
    if not ACTIONS:
        ACTIONS.update(get_actions())

    text = message.text or ""
    chat_id = message.chat.id
    is_group = message.chat.type in ("group", "supergroup")
    user_id = message.from_user.id

    # خطوة من خطوات «اضف امر»: الرسالة بتتاخد كجزء من الحوار مش كأمر
    if is_group and db.is_active(chat_id):
        import aliasflow

        cur, expired = aliasflow.state(chat_id, user_id)
        if cur is not None:
            await aliasflow.handle(message, bot, cur)
            return
        if expired:
            await message.reply(texts.ALIAS_TIMEOUT)

    hit, rest = resolve(text, chat_id)
    if hit is None:
        if is_group:
            await _fallback_reply(message)
        return

    action_name, arg = hit
    ctx = Ctx(bot=bot, message=message, action=action_name, arg=arg, rest=rest)

    # في الخاص: أوامر قليلة بس
    if not is_group and action_name not in (
            "start", "help", "source", "dev", "owner", "id", "botinfo",
            "admin_panel"):
        await message.reply("الأمر ده بيشتغل جوه المجموعات.")
        return

    # مجموعة مش مفعّلة: التفعيل بس
    if is_group and not db.is_active(chat_id) and action_name not in (
            "activate", "start", "help", "source", "id", "botinfo", "panel"):
        await message.reply(texts.ACTIVATION_NEEDED)
        return

    handler = ACTIONS.get(action_name)
    if handler is None:
        log.warning("no handler for action %s", action_name)
        return
    try:
        await handler(ctx)
    except Exception as exc:  # noqa: BLE001
        log.exception("handler %s failed: %s", action_name, exc)


async def _fallback_reply(message: Message) -> None:
    """ردود مضافة + ردود المجموعة + الرد العام."""
    if db.get(message.chat.id, "replies:on", "1") != "1":
        return
    norm = normalize(message.text or "")
    if not norm or len(norm) > 120:
        return
    answer = db.find_command(message.chat.id, norm)
    if answer is None:
        answer = db.find_reply(message.chat.id, norm)
    if answer:
        await message.reply(answer)


@router.edited_message()
async def on_edited(message: Message) -> None:
    if not message.from_user or message.chat.type not in ("group", "supergroup"):
        return
    if not db.is_active(message.chat.id):
        return
    import ranks
    if await ranks.is_staff(message, message.from_user.id):
        return
    on, _ = locks.state(db.get(message.chat.id, "lock:edit", "off"))
    if on:
        try:
            await message.delete()
        except Exception:  # noqa: BLE001
            pass


@router.message()
async def on_other(message: Message) -> None:
    """رسائل مش نصية: قفل التعديل والخدمات بتتعامل في الميدلوير."""
    return
