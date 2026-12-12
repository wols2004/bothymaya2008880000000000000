"""كارت «ايدي»: صور البروفايل + كابشن عربي + زرار تفاعل.

تيليجرام مش بيسمح للبوتات تقرا عدّاد الرياكشن الأصلي على الأزرار،
فالعدّاد هنا متخزّن في قاعدة البيانات وبيزيد مع كل دوسة،
واللي بيتغير على الزرار هو النص بتاعه (العرض) لكل الناس.

تلات أوضاع للكارت (ID_CARD_ALBUM بتختار):
  • «رسالة غنية» (الافتراضي): رسالة واحدة فيها عرض شرائح (slideshow) لصور
    البروفايل — صورة واحدة ظاهرة والباقي بيتسحب عليها — والكابشن خمس سطور
    تحت الصور، وزرار التفاعل لاصق في نفس الرسالة.
  • «ألبوم» (ID_CARD_ALBUM=album): كل الصور في `sendMediaGroup`، الكابشن على
    أول صورة، والنقط تحت في نص كل صورة مطبوعة جواها، والزرار رسالة صغيرة تحته.
  • «صورة واحدة» (ID_CARD_ALBUM=single): أول صورة بروفايل + الكابشن + الزرار.

تيليجرام مش بيدّي `reply_markup` في `sendMediaGroup`، وتعديل الزرار على رسالة
جوه ألبوم بيرجع «message can't be edited» (برامج تيليجرام مش بتعرض أزرار على
ألبومات)، فالزرار في وضع الألبوم رسالة صغيرة تحت الألبوم على طول.
`ID_CARD_ALBUM=single` بيرجع للصورة الواحدة، و`ID_CARD_ALBUM=album` للألبوم.

عرض الشرائح موجود في Bot API 10.1+ (Rich Messages) ومدعوم في aiogram 3.34
بـ `send_rich_message` + `InputRichBlockSlideshow`. لو الإرسال فشل لأي سبب
(سيرفر قديم أو نسخة تيليجرام مش بتدعم الرسائل الغنية) بنرجع لصورة واحدة
بالكابشن والزرار في نفس الرسالة، مش لألبوم.
"""
from __future__ import annotations

import html
import io
import logging
import os
import re

from aiogram.types import (BufferedInputFile, InlineKeyboardButton,
                           InlineKeyboardMarkup, InputMediaPhoto,
                           InputRichBlockButtons, InputRichBlockPhoto,
                           InputRichBlockSlideshow, InputRichMessage, Message,
                           ReplyParameters, RichBlockCaption, RichMessageButton,
                           RichTextBold, RichTextCode, User)

import db, userjson

log = logging.getLogger(__name__)

DEFAULT_EMOJI = "❤️"
EMOJI_KEY = "react_emoji"
BUTTON_TEXT = "تفاعل"        # نص رسالة الزرار اللي تحت الألبوم

MAX_PHOTOS = 10

# إيموجي واحد: أساسي + ممكن Variation Selector أو ZWJ
_BASE = (
    "\U0001F000-\U0001FAFF"
    "\u2600-\u27BF"
    "\u2B00-\u2BFF"
    "\u2190-\u21FF"
    "\u2300-\u23FF"
    "\u2900-\u297F"
    "\u25A0-\u25FF"
)
EMOJI_ONE = re.compile(f"^[{_BASE}](?:[\uFE0F\u200D][{_BASE}]?)*$")


def is_single_emoji(value: str) -> bool:
    v = (value or "").strip()
    if not v or len(v) > 8:
        return False
    return bool(EMOJI_ONE.match(v))


def current_emoji() -> str:
    return db.get(0, EMOJI_KEY, DEFAULT_EMOJI) or DEFAULT_EMOJI


def set_emoji(value: str) -> None:
    db.set_(0, EMOJI_KEY, value)


# ------------------------------------------------------------ وضع الكارت

def card_mode() -> str:
    """rich (الافتراضي) أو album أو single — من ID_CARD_ALBUM.

    rich: عرض شرائح في رسالة غنية واحدة (صورة واحدة ظاهرة والباقي بالسحب).
    album: ألبوم `sendMediaGroup` زي الأول.
    single: صورة واحدة + كابشن + زرار.
    """
    raw = (os.getenv("ID_CARD_ALBUM") or "").strip().lower()
    if raw in ("single", "0", "off", "no", "false"):
        return "single"
    if raw in ("album", "media_group", "group", "yes", "1", "on", "true"):
        return "album"
    return "rich"


def dots_enabled() -> bool:
    """النقط اللي بتترسم تحت في نص كل صورة في الألبوم (ID_CARD_DOTS=0 بيطفيها)."""
    raw = (os.getenv("ID_CARD_DOTS") or "").strip().lower()
    return raw not in ("0", "off", "no", "false")


def keyboard(target_id: int, count: int,
             emoji: str | None = None) -> InlineKeyboardMarkup:
    """زرار التفاعل بس."""
    emoji = emoji or current_emoji()
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=f"{count} {emoji}", callback_data=f"idr:{target_id}")
    ]])


def rank_label(chat_rank: str, telegram_status: str) -> str:
    """رتبة العضو في البوت، وإلا حالته في تيليجرام."""
    from ranks import name_of

    if chat_rank:
        return name_of(chat_rank)
    return {
        "creator": "منشئ الجروب",
        "administrator": "مشرف الجروب",
        "member": "عضو",
        "restricted": "مقيّد",
        "left": "مش في الجروب",
        "kicked": "محظور",
    }.get(telegram_status, "عضو")


def caption(group_title: str, user: User, rank: str, messages: int) -> str:
    name = html.escape(user.full_name or "بدون اسم")
    # LRM حوالين المعرف عشان يظهر LTR جوه سطر عربي
    username = f"\u200e@{user.username}\u200e" if user.username else "مفيش"
    return (
        f"• <b>الاسم</b> : {name}\n"
        f"• <b>المعرف</b> : {username}\n"
        f"• <b>الايدي</b> : <code>{user.id}</code>\n"
        f"• <b>الرتبة</b> : {html.escape(rank)}\n"
        f"• <b>الرسايل</b> : <code>{messages}</code>"
    )


def rich_caption(user: User, rank: str, messages: int) -> list:
    """نفس الخمس سطور، بس كـ RichText (عريض للمفاتيح ومونو للايدي والرسايل).

    من غير إيموجي ولا زخرفة ولا خط فاصل، زي الكابشن العادي بالظبط.
    """
    name = user.full_name or "بدون اسم"
    # LRM حوالين المعرف عشان يظهر LTR جوه سطر عربي
    username = f"\u200e@{user.username}\u200e" if user.username else "مفيش"
    rows = (
        ("الاسم", name, False),
        ("المعرف", username, False),
        ("الايدي", str(user.id), True),
        ("الرتبة", rank, False),
        ("الرسايل", str(messages), True),
    )
    parts: list = []
    for i, (label, value, mono) in enumerate(rows):
        if i:
            parts.append("\n")
        parts.append("• ")
        parts.append(RichTextBold(text=label))
        parts.append(" : ")
        parts.append(RichTextCode(text=value) if mono else value)
    return parts


async def photo_ids(bot, user_id: int) -> list[str]:
    """كل صور البروفايل (أكبر مقاس لكل صورة) بالترتيب."""
    try:
        photos = await bot.get_user_profile_photos(user_id, limit=MAX_PHOTOS)
    except Exception as exc:  # noqa: BLE001
        log.info("profile photos unavailable for %s: %s", user_id, exc)
        return []
    out: list[str] = []
    for sizes in (photos.photos or []):
        if sizes:
            out.append(sizes[-1].file_id)
    return out[:MAX_PHOTOS]


async def best_photo_id(bot, user_id: int) -> str | None:
    """أكبر مقاس لصورة البروفايل، أو None لو مفيش."""
    ids = await photo_ids(bot, user_id)
    return ids[0] if ids else None


# --------------------------------------------------------- النقط على الصور

def draw_dots(data: bytes, index: int, total: int) -> bytes | None:
    """بيرسم نقط الألبوم تحت في نص الصورة (الصورة الحالية مليانة والباقي باهت).

    بيرجع JPEG جديد، أو None لو مفيش Pillow أو الصورة مش مفهومة.
    """
    if total < 2:
        return None
    try:
        from PIL import Image, ImageDraw
    except Exception:  # noqa: BLE001  (Pillow مش متسطّب: بنبعت الصورة زي ما هي)
        return None
    try:
        img = Image.open(io.BytesIO(data)).convert("RGB")
    except Exception:  # noqa: BLE001
        return None
    w, h = img.size
    r = max(4, round(min(w, h) * 0.016))
    gap = round(r * 3.2)
    # النقط تحت في نص الصورة زي تيليجرام
    cy = h - max(r + 2, round(min(w, h) * 0.05))
    left = (w - (total - 1) * gap) // 2
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    pen = ImageDraw.Draw(layer)
    for i in range(total):
        x = left + i * gap
        fill = (255, 255, 255, 245) if i == index else (255, 255, 255, 110)
        # ظل خفيف حوالين النقطة عشان تبان على أي صورة
        pen.ellipse([x - r - 1, cy - r - 1, x + r + 1, cy + r + 1],
                    fill=(0, 0, 0, 95))
        pen.ellipse([x - r, cy - r, x + r, cy + r], fill=fill)
    out = Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")
    buf = io.BytesIO()
    out.save(buf, "JPEG", quality=90)
    return buf.getvalue()


async def _photo_bytes(bot, file_id: str) -> bytes | None:
    try:
        file = await bot.get_file(file_id)
        buf = await bot.download_file(file.file_path)
        data = buf.read() if hasattr(buf, "read") else bytes(buf)
        return data or None
    except Exception as exc:  # noqa: BLE001
        log.info("photo download failed: %s", exc)
        return None


async def _album_media(bot, ids: list[str], text: str) -> list[InputMediaPhoto]:
    """عناصر الألبوم: النقط مطبوعة على كل صورة، والكابشن على أول صورة بس."""
    paint = dots_enabled() and len(ids) > 1
    media: list[InputMediaPhoto] = []
    for i, file_id in enumerate(ids):
        item: object = file_id
        if paint:
            raw = await _photo_bytes(bot, file_id)
            painted = draw_dots(raw, i, len(ids)) if raw else None
            if painted:
                item = BufferedInputFile(painted, filename=f"card-{i + 1}.jpg")
        first = i == 0
        media.append(InputMediaPhoto(
            media=item,
            caption=text if first else None,
            parse_mode="HTML" if first else None,
        ))
    return media


async def _delete_all(bot, chat_id: int, messages: list[Message]) -> bool:
    ok = True
    for m in messages:
        try:
            await bot.delete_message(chat_id, m.message_id)
        except Exception as exc:  # noqa: BLE001
            ok = False
            log.info("album delete failed (%s): %s", m.message_id, exc)
    return ok


def _reply_kwargs(message_id: int | None) -> dict:
    if not message_id:
        return {}
    return {"reply_parameters": ReplyParameters(message_id=message_id)}


async def _send_album(bot, chat_id: int, ids: list[str], text: str,
                      kb: InlineKeyboardMarkup,
                      reply_to_id: int | None) -> bool:
    """ألبوم + الزرار في رسالة صغيرة تحته. False يعني ارجع للصورة الواحدة."""
    media = await _album_media(bot, ids, text)
    try:
        sent = await bot.send_media_group(chat_id, media=media,
                                          **_reply_kwargs(reply_to_id))
    except Exception as exc:  # noqa: BLE001
        log.info("album send failed (%s), using one photo", exc)
        return False
    if not sent:
        return False

    # تيليجرام مش بيسمح بزرار جوه ألبوم: sendMediaGroup مالوش reply_markup،
    # وتعديل الزرار على رسالة جوه ألبوم بيرجع "message can't be edited".
    # فالزرار بيروح في رسالة صغيرة تحت الألبوم على طول.
    try:
        await bot.send_message(chat_id, BUTTON_TEXT, reply_markup=kb,
                               **_reply_kwargs(sent[-1].message_id))
        return True
    except Exception as exc:  # noqa: BLE001
        log.info("album button message failed (%s)", exc)
        await _delete_all(bot, chat_id, sent)
        return False


def _rich_message(ids: list[str], text: list, target_id: int, count: int,
                  emoji: str | None = None) -> InputRichMessage:
    """رسالة غنية: عرض شرائح (سحب) أو صورة واحدة + الكابشن + زرار التفاعل جواها."""
    if len(ids) == 1:
        blocks: list = [InputRichBlockPhoto(
            photo=InputMediaPhoto(media=ids[0]),
            caption=RichBlockCaption(text=text))]
    else:
        blocks = [InputRichBlockSlideshow(
            blocks=[InputRichBlockPhoto(photo=InputMediaPhoto(media=fid))
                    for fid in ids],
            caption=RichBlockCaption(text=text))]
    blocks.append(InputRichBlockButtons(
        buttons=[RichMessageButton(text=f"{count} {emoji or current_emoji()}",
                                   callback_data=f"idr:{target_id}")],
        align="center"))
    return InputRichMessage(blocks=blocks, is_rtl=True)


async def _send_rich(bot, chat_id: int, ids: list[str], text: list,
                     target_id: int, count: int,
                     reply_to_id: int | None) -> bool:
    """رسالة غنية فيها العرض والكابشن والزرار جوه الرسالة. False = ارجع لصورة واحدة."""
    try:
        await bot.send_rich_message(
            chat_id=chat_id,
            rich_message=_rich_message(ids, text, target_id, count),
            **_reply_kwargs(reply_to_id),
        )
        return True
    except Exception as exc:  # noqa: BLE001
        log.info("rich card failed (%s), using one photo", exc)
        return False


async def refresh_rich(bot, chat_id: int, message_id: int, target_id: int,
                       count: int) -> bool:
    """بيحدّث عدّاد الزرار جوه الكارت (الرسالة الغنية) بعد دوسة.

    الزرار جوه الرسالة، فالتحديث بيبقى بإعادة إرسال نفس المحتوى بعدّل النص.
    False يعني الكارت مش رسالة غنية (وضع الصورة الواحدة) — ساعتها الزرار
    العادي بيتحدث بـ edit_reply_markup.
    """
    data = userjson.read(target_id) or {}
    ids = await photo_ids(bot, target_id)
    if not ids:
        return False
    user = User(id=target_id, is_bot=False,
                first_name=data.get("full_name") or "بدون اسم",
                username=data.get("username") or None)
    text = rich_caption(user, data.get("rank_label") or "عضو",
                        int(data.get("messages") or 0))
    try:
        await bot.edit_message_text(
            chat_id=chat_id, message_id=message_id,
            rich_message=_rich_message(ids, text, target_id, count))
        return True
    except Exception as exc:  # noqa: BLE001
        log.info("rich card edit failed (%s)", exc)
        return False


async def send_card(
    bot,
    message: Message,
    user: User,
    group_title: str,
    rank: str,
    messages: int,
    *,
    reply_to: bool = True,
) -> None:
    """بيبعت الكارت: ألبوم لو ينفع، وإلا صورة واحدة، وإلا نص."""
    count = db.reaction_count(message.chat.id, user.id)
    text = caption(group_title, user, rank, messages)
    ids = await photo_ids(bot, user.id)
    kb = keyboard(user.id, count)
    reply_to_id = message.message_id if reply_to else None
    mode = card_mode()

    # مرآة JSON: بتتحدث كل مرة الكارت بيظهر
    userjson.write(user.id, {
        "id": int(user.id),
        "full_name": user.full_name or "",
        "username": user.username or "",
        "chat_id": int(message.chat.id),
        "rank": db.rank_of(message.chat.id, user.id),
        "rank_label": rank,
        "messages": int(messages),
        "photos": len(ids),
        "updated_at": userjson._now(),
    })

    # الافتراضي: رسالة غنية فيها عرض شرائح — صورة واحدة ظاهرة والباقي بالسحب
    if ids and mode == "rich":
        if await _send_rich(bot, message.chat.id, ids,
                            rich_caption(user, rank, messages), user.id, count,
                            reply_to_id):
            return

    # ألبوم (ID_CARD_ALBUM=album) — لو حب يرجع للشكل القديم
    if len(ids) > 1 and mode == "album":
        done = await _send_album(bot, message.chat.id, ids, text, kb, reply_to_id)
        if done:
            return

    # صورة واحدة: الكابشن والزرار لاصقين في نفس الرسالة
    if ids:
        try:
            await message.reply_photo(
                ids[0],
                caption=text,
                parse_mode="HTML",
                reply_markup=kb,
                reply_to_message_id=reply_to_id,
            )
            return
        except Exception as exc:  # noqa: BLE001
            log.info("send photo card failed (%s), falling back to text", exc)

    await message.reply(text, parse_mode="HTML", reply_markup=kb,
                        disable_web_page_preview=True)
