"""بوابة الاشتراك في قناة السورس + ترحيب الخاص + طلب رفع البوت أدمن + معلومات المجموعة."""
from __future__ import annotations

import html
import logging

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

import db
from config import cfg
from helpers import member_status

log = logging.getLogger(__name__)

DEFAULT_CHANNEL = "SourceHouda"
DEVELOPER_URL = "https://t.me/sw_of"

SUBSCRIBED = ("member", "administrator", "creator")

# الصلاحيات اللي البوت محتاجها في المجموعة (اسم الحقل, الاسم بالعربي)
REQUIRED_RIGHTS = (
    ("can_delete_messages", "حذف الرسائل"),
    ("can_restrict_members", "حظر وتقييد الأعضاء"),
    ("can_pin_messages", "تثبيت الرسائل"),
    ("can_invite_users", "دعوة أعضاء"),
    ("can_manage_chat", "إدارة المجموعة"),
)


def channel_username() -> str:
    """اسم قناة السورس من غير @."""
    name = (getattr(cfg, "source_channel", "") or "").strip().lstrip("@")
    if name:
        return name
    link = (cfg.source_link or "").strip()
    if "t.me/" in link:
        return link.split("t.me/", 1)[1].split("/")[0].lstrip("@")
    return DEFAULT_CHANNEL


def channel_url() -> str:
    return f"https://t.me/{channel_username()}"


def channel_handle() -> str:
    return f"@{channel_username()}"


async def is_subscribed(bot, user_id: int) -> bool:
    """بيتحقق فعليًا من تيليجرام: هل العضو في قناة السورس؟"""
    try:
        member = await bot.get_chat_member(channel_handle(), user_id)
    except Exception as exc:  # noqa: BLE001  (العضو مش موجود أو البوت مش أدمن)
        log.info("subscription check failed for %s: %s", user_id, exc)
        return False
    return member_status(member) in SUBSCRIBED


async def self_id(bot) -> int:
    try:
        return int(bot.id)
    except Exception:  # noqa: BLE001  (لسه ماجابش بياناته)
        me = await bot.get_me()
        return int(me.id)


async def admin_rights(bot, chat_id: int) -> tuple[bool, list[str]]:
    """هل البوت أدمن في المجموعة؟ وإيه الصلاحيات الناقصة؟"""
    try:
        me = await self_id(bot)
        member = await bot.get_chat_member(chat_id, me)
    except Exception as exc:  # noqa: BLE001
        log.info("bot admin check failed for %s: %s", chat_id, exc)
        return False, ["البوت مش عضو في المجموعة"]
    status = member_status(member)
    if status not in ("administrator", "creator"):
        return False, ["رفع البوت أدمن"]
    if status == "creator":
        return True, []
    missing = [label for field, label in REQUIRED_RIGHTS
               if not bool(getattr(member, field, False))]
    return (not missing), missing


# ------------------------------------------------------------------ الأزرار

def join_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="اشترك", url=channel_url()))
    kb.row(InlineKeyboardButton(text="تحقق", callback_data="sub:check"))
    return kb.as_markup()


def welcome_kb(bot_username: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(
        text="اضفني لمجموعتك",
        url=f"https://t.me/{bot_username}?startgroup=true"))
    kb.row(InlineKeyboardButton(text="مطور السورس", url=DEVELOPER_URL))
    return kb.as_markup()


def group_admin_kb(chat_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="تحقق", callback_data=f"grp:verify:{chat_id}"))
    return kb.as_markup()


# ------------------------------------------------------------------ الرسائل

GATE_TEXT = "عذرآ عزيزي يرجى الاشتراك في قناة السورس اولا"
ADMIN_PROMPT = ("عفوا عزيزي {name} يرجى رفعي ادمن واعطائي كل الصلاحيات لكي اعمل معك "
                "تلقائيآ في المجموعة بعد ان تقم ب رفعي ادمن اضغط على زر تحقق بالاسفل")


def welcome_text(name: str) -> str:
    safe = html.escape(name or "عزيزي")
    return f"مرحبا {safe} انا بوت حمايه المجموعات اضفني الى مجموعتك"


def admin_prompt(name: str) -> str:
    return ADMIN_PROMPT.format(name=html.escape(name or "عزيزي"))


async def send_gate(message: Message) -> None:
    await message.answer(GATE_TEXT, reply_markup=join_kb())


async def send_welcome(message: Message, user, bot_username: str) -> None:
    await message.answer(welcome_text(getattr(user, "first_name", "")),
                         reply_markup=welcome_kb(bot_username))


def group_info_text(title: str, description: str, members: int) -> str:
    return (
        f"• <b>اسم المجموعة</b> : {html.escape(title or 'بدون اسم')}\n"
        f"• <b>الوصف</b> : {html.escape(description or 'مفيش')}\n"
        f"• <b>الأعضاء</b> : <code>{members}</code>"
    )


async def send_group_info(bot, user_id: int, chat_id: int) -> bool:
    """بيبعت كارت معلومات المجموعة في الخاص للي فعّل."""
    try:
        chat = await bot.get_chat(chat_id)
        try:
            members = await bot.get_chat_member_count(chat_id)
        except Exception:  # noqa: BLE001
            members = 0
        text = group_info_text(getattr(chat, "title", ""),
                               getattr(chat, "description", "") or "", members)
        photo = getattr(getattr(chat, "photo", None), "big_file_id", None)
        if photo:
            await bot.send_photo(user_id, photo, caption=text, parse_mode="HTML")
        else:
            await bot.send_message(user_id, text, parse_mode="HTML")
        return True
    except Exception as exc:  # noqa: BLE001
        log.info("group info card failed for %s: %s", chat_id, exc)
        return False


async def startup_check(bot) -> None:
    """تحذير واضح في اللوج لو البوت مش قادر يتحقق من الاشتراك."""
    try:
        me = await self_id(bot)
        member = await bot.get_chat_member(channel_handle(), me)
        status = member_status(member)
    except Exception as exc:  # noqa: BLE001
        log.warning(
            "تحذير: مش قادر أتحقق من قناة السورس %s — لازم البوت يكون أدمن في "
            "القناة عشان بوابة الاشتراك تشتغل. (%s)",
            channel_handle(), exc)
        return
    if status not in ("administrator", "creator"):
        log.warning(
            "تحذير: البوت مش أدمن في قناة السورس %s — بوابة الاشتراك مش هتشتغل "
            "صح. ارفعه أدمن في القناة.", channel_handle())
    else:
        log.info("قناة السورس %s تمام (البوت أدمن).", channel_handle())


def forcesub_channel() -> str:
    """قناة الاشتراك: إعداد المجموعة العام، وإلا قناة السورس."""
    return (db.get(0, "forcesub:channel", "") or cfg.force_sub_channel
            or channel_username()).lstrip("@")
