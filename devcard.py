"""كارت المطور / السورس: صورة حساب المطور + اسمه ومعرفه وبايو + زرار بالكلمة اللي اتكتبت.

تيليجرام مش بيسمح للبوتات تقرا بايو حساب، فالبايو هنا مخزّن في الإعدادات
وممكن الأدمن يغيّره بأمر.
"""
from __future__ import annotations

import html
import logging
import os

from aiogram.types import FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.types import Message

import db

log = logging.getLogger(__name__)

DEFAULT_USERNAME = "sw_of"
DEFAULT_NAME = "حودا"
DEFAULT_BIO = "https://for-me-0.vercel.app/"

KEY_USERNAME = "dev_username"
KEY_NAME = "dev_name"
KEY_BIO = "dev_bio"
KEY_PHOTO = "dev_photo"          # مسار صورة محلية (اختياري)


def username() -> str:
    return (db.get(0, KEY_USERNAME, DEFAULT_USERNAME) or DEFAULT_USERNAME).lstrip("@")


def name() -> str:
    return db.get(0, KEY_NAME, DEFAULT_NAME) or DEFAULT_NAME


def bio() -> str:
    return db.get(0, KEY_BIO, DEFAULT_BIO) or DEFAULT_BIO


def photo_file() -> str:
    return db.get(0, KEY_PHOTO, "") or ""


def set_username(value: str) -> None:
    db.set_(0, KEY_USERNAME, value.strip().lstrip("@"))


def set_name(value: str) -> None:
    db.set_(0, KEY_NAME, value.strip())


def set_bio(value: str) -> None:
    db.set_(0, KEY_BIO, value.strip())


def set_photo_file(value: str) -> None:
    db.set_(0, KEY_PHOTO, value.strip())


def profile_url() -> str:
    return f"https://t.me/{username()}" if username() else ""


def caption() -> str:
    """اسم الحساب بس، وهو لينك على الحساب. مفيش بايو ولا معرف ولا فاصل."""
    title = html.escape(name())
    url = profile_url()
    linked = f'<a href="{url}">{title}</a>' if url else title
    return f"• <b>{linked}</b>"


def button_label() -> str:
    """نص الزرار ثابت: «المطور» + اسم الحساب."""
    return f"المطور {name()}".strip()


def keyboard(word: str = "") -> InlineKeyboardMarkup:
    """زرار واحد بعرض الكارت، نصه «المطور حودا»، وبيفتح حساب المطور."""
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=button_label(), url=profile_url())
    ]])


async def _photo_id(bot) -> str | None:
    """صورة حساب المطور من تيليجرام عن طريق المعرف."""
    user = username()
    if not user:
        return None
    try:
        chat = await bot.get_chat(f"@{user}")
    except Exception as exc:  # noqa: BLE001
        log.info("dev chat @%s unavailable: %s", user, exc)
        return None
    photo = getattr(chat, "photo", None)
    if photo is not None and getattr(photo, "big_file_id", None):
        return photo.big_file_id
    try:
        photos = await bot.get_user_profile_photos(chat.id, limit=1)
    except Exception:  # noqa: BLE001
        return None
    if photos and photos.photos:
        return photos.photos[0][-1].file_id
    return None


async def send(bot, message: Message, word: str) -> None:
    """بيبعت كارت المطور. الكلمة اللي اتكتبت هي نص الزرار."""
    word = (word or "").strip() or "المطور"
    text = caption()
    kb = keyboard(word)

    photo: object | None = await _photo_id(bot)
    if photo is None:
        path = photo_file()
        if path and os.path.isfile(path):
            photo = FSInputFile(path)

    if photo is not None:
        try:
            await message.reply_photo(photo, caption=text, parse_mode="HTML",
                                      reply_markup=kb)
            return
        except Exception as exc:  # noqa: BLE001
            log.info("dev card photo failed (%s), falling back to text", exc)

    await message.reply(text, parse_mode="HTML", reply_markup=kb,
                        disable_web_page_preview=True)
