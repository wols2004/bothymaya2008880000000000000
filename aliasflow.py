"""«اضف امر» كاسم بديل لأمر موجود — بنفس منطق البوت الأصلي (خطوتين).

اضف امر  →  ارسل الامر القديم  →  ارسل الامر الجديد  →  حفظ.
الكلمة الجديدة بتنفذ نفس الأمر القديم، والأمر القديم بيفضل شغال زي ما هو.
"""
from __future__ import annotations

import time

from aiogram import Bot
from aiogram.types import Message

import db, ranks, texts

STEP_OLD = "old"
STEP_NEW = "new"

# مدة الانتظار بين كل خطوة (ثانية). بعدها الحالة بتتلغي لوحدها.
TTL = 150.0

CANCEL_WORDS = {"الغاء", "إلغاء", "الغاء العمليه", "الغاء العملية", "كنسل",
                "cancel"}

# (chat_id, user_id) -> {"step": ..., "old": ..., "at": monotonic}
_pending: dict[tuple[int, int], dict[str, object]] = {}


def _key(chat_id: int, user_id: int) -> tuple[int, int]:
    return (int(chat_id), int(user_id))


def start(chat_id: int, user_id: int) -> None:
    _pending[_key(chat_id, user_id)] = {"step": STEP_OLD, "old": "",
                                        "at": time.monotonic()}


def clear(chat_id: int, user_id: int) -> bool:
    return _pending.pop(_key(chat_id, user_id), None) is not None


def state(chat_id: int, user_id: int) -> tuple[dict[str, object] | None, bool]:
    """(الحالة الحالية, هل فيه حالة قديمة انتهت مدتها)"""
    cur = _pending.get(_key(chat_id, user_id))
    if cur is None:
        return None, False
    if time.monotonic() - float(cur["at"]) > TTL:  # type: ignore[arg-type]
        _pending.pop(_key(chat_id, user_id), None)
        return None, True
    return cur, False


def reset_timer(chat_id: int, user_id: int) -> None:
    cur = _pending.get(_key(chat_id, user_id))
    if cur is not None:
        cur["at"] = time.monotonic()


def forget_all() -> None:
    """للاختبارات: تفريغ كل الحالات المعلقة."""
    _pending.clear()


def single_word(text: str) -> bool:
    return len(text.split()) == 1


async def handle(message: Message, bot: Bot, cur: dict[str, object]) -> None:
    """بتنفذ خطوة من خطوات الإضافة. اللي بيستدعيها لازم يتأكد إنها جوه مجموعة."""
    chat_id = message.chat.id
    user_id = message.from_user.id if message.from_user else 0
    text = (message.text or "").strip()

    if not await ranks.is_staff(message, user_id):
        clear(chat_id, user_id)
        await message.reply(texts.NO_PERMISSION)
        return

    if text.lower() in CANCEL_WORDS:
        clear(chat_id, user_id)
        await message.reply(texts.ALIAS_CANCELLED)
        return

    from dispatch import resolve

    if cur["step"] == STEP_OLD:
        hit, _ = resolve(text, chat_id)
        if hit is None:
            await message.reply(texts.ALIAS_UNKNOWN_OLD)
            return
        cur["old"] = text
        cur["step"] = STEP_NEW
        reset_timer(chat_id, user_id)
        await message.reply(texts.ALIAS_ASK_NEW)
        return

    # الخطوة التانية: الكلمة الجديدة
    if not single_word(text):
        await message.reply(texts.ALIAS_ONE_WORD)
        return

    from dispatch import INDEX, REPLY_ACTIONS, normalize

    word = normalize(text)
    hit = INDEX.get(word)
    if hit is not None and hit[0] not in REPLY_ACTIONS:
        await message.reply(texts.ALIAS_EXISTS.format(word=word))
        return
    existing = db.get_alias(chat_id, word)
    if existing is not None:
        await message.reply(texts.ALIAS_EXISTS_ALIAS.format(word=word,
                                                             target=existing))
        return
    if word == str(cur["old"]):
        await message.reply(texts.ALIAS_SAME)
        return

    db.add_alias(chat_id, word, str(cur["old"]), user_id)
    clear(chat_id, user_id)
    note = "\n(الكلمة دي كان ليها رد جاهز، والاسم البديل بقى له الأولوية .)" \
        if hit is not None else ""
    await message.reply(
        texts.ALIAS_SAVED.format(alias=word, target=cur["old"]) + note)
