"""لعبة السرعة — من بوت كندي.

البوت بينزل كلمة، وأسرع واحد يكتبها بياخد نقطة. النقط بتتحول لتفاعل.
الكلمات مقسومة 3 مجموعات زي الأصل، ومفيش أي تدخل في الشات العادي:
المطابقة بتحصل بس لما تكون فيه جولة شغالة في المجموعة.
"""
from __future__ import annotations

import random
import time

GROUPS: dict[str, tuple[str, ...]] = {
    "gamere": (
        "244", "878", "204", "44", "15",
        "2", "5322", "33", "979", "34",
        "788", "988",
    ),
    "gamet": (
        "سحور", "سياره", "استقبال", "قنفه", "ايفون",
        "بزونه", "مطبخ", "كرستيانو", "دجاجه", "مدرسه",
        "الوان", "غرفه", "ثلاجه", "قهوه", "سفينه",
        "اليمن",
    ),
    "gamed": (
        "", "", "", "", "",
        "", "", "", "",
    ),
    "gamees": (
        "ينطق", "مغادره", "منزل", "ينتظر", "يراعي",
        "مؤمن", "مسلم", "دولة", "دوله", "مدينه",
        "مدينة", "هرب", "رجع", "راح",
    ),
    "gameo": (
        "شابع", "ممتلئ", "مليان", "نحيف", "سخي",
        "خائف", "الشجاعه", "مجنون", "لاتكن", "الاياب",
        "الإياب", "الرجوع", "منيره", "النهار", "منير",
        "مضيئ", "مالح", "حامض",
    ),
    "gamem": (
        "شقي", "دقه", "دقة", "حليمه", "حليمة",
        "طلب", "غلب", "الوجوه", "الوجوة", "الاوجه",
        "الاوجة", "اذن", "أذن", "الابره", "الابرة",
        "تاخير", "تدان", "الجنه", "الجنة", "الصقر",
        "الودافه", "قاتل",
    ),
    "gameq": (
        "نجم البحر", "الخوارزمي", "سمك التونه", "سمك التونة", "الالماس",
        "البقره", "البقرة", "الدينار الذهبي", "القرد", "الحديد",
        "الجمل", "الدينار",
    ),
    "gamew": (
        "كارلوس", "مهند", "العراق", "سعوديه", "ارنب",
        "Nazar", "الاحواز", "رمضان", "تيم كارلوس", "تايكر",
        "حمود", "سورس كارلوس", "ءبوايهاب", "الاحوازي",
    ),
}

EMOJIS = (
    "🍏", "🍎", "🍐", "🍊", "🍋", "🍌", "🍉", "🍇", "🍓", "🍈", "🍒",
    "🍑", "🍍", "🥥", "🥝", "🍅", "🍆", "🥑", "🥦", "🌶", "🌽", "🥕",
    "🥔", "🍠", "🥐", "🍞", "🥖", "🥨", "🧀", "🥚", "🍳", "🥞", "🥓",
    "🥩", "🍗", "🍖", "🌭", "🍔", "🍟", "🍕", "🥪", "🥙", "🍼", "☕️",
    "🍵", "🥤", "🍶", "🍺", "🍻", "🏀", "⚽️", "🏈", "⚾️", "🎾", "🏐",
    "🏉", "🎱", "🏓", "🏸", "🥅", "🎰", "🎮", "🎳", "🎯", "🎲", "🎻",
    "🎸", "🎺", "🥁", "🎹", "🎼", "🎧", "🎤", "🎬", "🎨", "🎭", "🎪",
    "🏆", "🚕", "🚗", "🚙", "🚌", "🚎", "🏎", "🚓", "🚑", "🚚", "🚛",
    "🚜", "⚔", "🛡", "🔮", "🌡", "💣", "⚒", "📍", "📓", "📗", "📂",
    "📅", "📪", "📫", "📬", "📭", "⏰", "📺", "🎚", "☎️", "🔗",
)

ROUND_SECONDS = 60

# chat_id -> {"kind": ..., "answer": ..., "until": ts}
_rounds: dict[int, dict] = {}


def start(chat_id: int, kind: str = "mixed") -> str | None:
    """يبدأ جولة ويرجع الكلمة اللي الناس تكتبها."""
    if kind == "emoji" or (kind == "mixed" and random.random() < 0.35):
        answer, group = random.choice(EMOJIS), "emoji"
    else:
        group = kind if kind in GROUPS else random.choice(
            [k for k in GROUPS if k not in ("gamere", "gamed")])
        answer = random.choice(GROUPS[group])
    _rounds[chat_id] = {
        "kind": group,
        "answer": answer,
        "until": time.time() + ROUND_SECONDS,
    }
    return answer


def active(chat_id: int) -> dict | None:
    r = _rounds.get(chat_id)
    if not r:
        return None
    if time.time() > r["until"]:
        _rounds.pop(chat_id, None)
        return None
    return r


def check(chat_id: int, text: str) -> bool:
    """هل النص هو إجابة الجولة الشغالة؟ (بيرجع True مرة واحدة بس)"""
    r = active(chat_id)
    if not r:
        return False
    if text.strip().lower() == str(r["answer"]).strip().lower():
        _rounds.pop(chat_id, None)
        return True
    return False


def stop(chat_id: int) -> None:
    _rounds.pop(chat_id, None)


def all_words() -> set[str]:
    out: set[str] = set()
    for words in GROUPS.values():
        out.update(w.lower() for w in words)
    out.update(EMOJIS)
    return out
