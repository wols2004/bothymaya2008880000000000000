"""تعريفات الأقفال — كل قفل صف في جدول، مش هاندلر مكتوب بإيد.

لكل قفل: مفتاح داخلي، الاسم العربي اللي يظهر في الرسائل، أسماء بديلة يقبلها
البوت، ونوع الفحص اللي يتطبق على الرسالة.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from aiogram.types import Message

# ---------------------------------------------------------------- regexes

URL_RE = re.compile(
    r"(https?://|www\.|t\.me/|telegram\.me/|telegram\.dog/|joinchat/|@[A-Za-z0-9_]{5,})",
    re.IGNORECASE,
)
MENTION_RE = re.compile(r"(^|\s)@[A-Za-z0-9_]{5,}")
HASHTAG_RE = re.compile(r"(^|\s)#\S+")
MARKDOWN_RE = re.compile(r"(\*|_|`|\[|\]|~|>\s|\|\|)")
ARABIC_RE = re.compile(r"[\u0600-\u06FF]")
ENGLISH_RE = re.compile(r"[A-Za-z]")
PHONE_RE = re.compile(r"(\+?\d[\d\s\-]{7,}\d)")


def _text(m: Message) -> str:
    return (m.text or m.caption or "")


# ------------------------------------------------------------------ spec

@dataclass(frozen=True)
class LockSpec:
    key: str
    name: str
    aliases: tuple[str, ...] = ()
    check: str = ""            # نوع الفحص
    default: bool = False      # مقفول افتراضيًا وقت التفعيل
    needs_bot_admin: bool = True

    @property
    def names(self) -> tuple[str, ...]:
        return (self.name,) + self.aliases


LOCKS: tuple[LockSpec, ...] = (
    LockSpec("links", "الروابط", ("روابط", "الرابط", "اللينك", "اللينكات"), "links"),
    LockSpec("photo", "الصور", ("صور", "الصورة"), "photo"),
    LockSpec("video", "الفيديو", ("فيديو", "الفديو", "الڤيديو"), "video"),
    LockSpec("audio", "الصوت", ("صوت", "الموسيقى", "الموسيقي", "الاغاني", "الأغاني"), "audio"),
    LockSpec("voice", "الرسالة الصوتية", ("الرسائل الصوتية", "البصمة الصوتية", "فويس"), "voice"),
    LockSpec("document", "الملفات", ("ملفات", "الملف", "ملفات،"), "document"),
    LockSpec("gif", "الصور المتحركة", ("المتحركة", "المتحركه", "صور متحركة", "الصور المتحركه"), "gif"),
    LockSpec("sticker", "الملصقات", ("ملصقات", "الملصق", "الاستيكرات", "ستيكر"), "sticker"),
    LockSpec("forward", "التوجيه", ("تحويل الرسائل", "التحويل", "التوجيهه"), "forward"),
    LockSpec("contact", "الجهات", ("جهات", "جهة", "الكونتاكت", "جهات الاتصال"), "contact"),
    LockSpec("location", "المواقع", ("موقع", "الموقع", "اللوكيشن"), "location"),
    LockSpec("game", "الألعاب", ("العاب", "لعبة", "اللعب"), "game"),
    LockSpec("bot", "البوتات", ("بوتات", "البوت", "البوتات الفرعية"), "bot"),
    LockSpec("inline", "الانلاين", ("الانلاین", "البحث الانلاين"), "inline"),
    LockSpec("markdown", "الماركدوان", ("الماركدون", "التنسيق", "الماركداون"), "markdown"),
    LockSpec("tag", "التاك", ("الهاش تاك", "الهاشتاق", "الهاشتاك", "هاشتاق"), "hashtag"),
    LockSpec("username", "المعرفات", ("المعرف", "اليوزرات", "اليوزر"), "mention"),
    LockSpec("arabic", "العربيه", ("العربية", "اللغة العربية", "عربي"), "arabic"),
    LockSpec("english", "الانكليزيه", ("الإنجليزية", "الانجليزية", "انجليزي", "الانكليزي"), "english"),
    LockSpec("edit", "التعديل", ("تعديل", "تعديل الرسائل"), "edit"),
    LockSpec("editmd", "تعديل الميديا", ("تعديل الميديا والصور",), "editmedia"),
    LockSpec("service", "الاشعارات", ("الخدمية", "اشعارات", "رسائل الخدمة"), "service"),
    LockSpec("reply", "الرد", ("الردود", "الرد على الرسائل"), "reply"),
    LockSpec("text", "الدردشه", ("الدردشة", "الرسائل النصية", "الكتابة", "الشات"), "text"),
    LockSpec("fosh", "السيئات", ("الممنوعات", "الشتائم", "الالفاظ"), "badwords"),
    LockSpec("porn", "الاباحي", ("الاباحية", "الاباحيه"), "badwords"),
    LockSpec("iduser", "الايدي", ("الايدي بالصوره", "الايديات"), "idpost"),
    LockSpec("video_msg", "بصمة الفيديو", ("فيديو البصمة", "الرسالة الفيديو"), "videonote"),
    LockSpec("phone", "الارقام", ("الارقام الهاتفية", "الموبايل"), "phone"),
    LockSpec("mention_all", "المنشن العام", ("التاك للكل", "منشن الكل"), "mentionall"),
    LockSpec("fingerprint", "البصمات", ("البصمة", "بصمات"), "voice"),
    LockSpec("verify", "التحقق", ("التحقق من الاعضاء",), ""),
    LockSpec("joingate", "الدخول", ("دخول الاعضاء",), ""),
    LockSpec("download", "التحميل", ("التحميلات",), "document"),
    LockSpec("mediadl", "تحميل الميديا", ("تحميل الوسائط",), "document"),
    LockSpec("videodl", "تحميل الفديو", ("تحميل الفيديو",), "video"),
    LockSpec("convert", "تحويل الصيغ", ("تحويل الصيغة",), "document"),
    LockSpec("formats", "الصيغ", ("الصيغة",), "document"),
    LockSpec("cliche", "الكلايش", ("الكليشة", "كليشة"), "cliche"),
    LockSpec("animsticker", "الملصقات المتحركة", ("الملصقات المتحركه", "ملصقات متحركة"), "animsticker"),
    LockSpec("idphoto", "الايدي بلصوره", ("الايدي بالصوره", "الايدي بالصورة"), "idpost"),
)

LOCKS_BY_KEY: dict[str, LockSpec] = {s.key: s for s in LOCKS}

# trigger -> (action, key, mode)   action: lock | unlock
LOCK_TRIGGERS: dict[str, tuple[str, str, str]] = {}
for _spec in LOCKS:
    for _n in _spec.names:
        LOCK_TRIGGERS[f"قفل {_n}"] = ("lock", _spec.key, "delete")
        LOCK_TRIGGERS[f"فتح {_n}"] = ("unlock", _spec.key, "delete")
    # أنماط العقاب (من بوت كندي): بالطرد / بالتحذير / بالكتم
    for _n in _spec.names:
        LOCK_TRIGGERS[f"قفل {_n} بالطرد"] = ("lock", _spec.key, "kick")
        LOCK_TRIGGERS[f"قفل {_n} بالكتم"] = ("lock", _spec.key, "mute")
        LOCK_TRIGGERS[f"قفل {_n} بالتحذير"] = ("lock", _spec.key, "warn")
        LOCK_TRIGGERS[f"فتح {_n} بالطرد"] = ("unlock", _spec.key, "kick")
        LOCK_TRIGGERS[f"فتح {_n} بالكتم"] = ("unlock", _spec.key, "mute")
        LOCK_TRIGGERS[f"فتح {_n} بالتحذير"] = ("unlock", _spec.key, "warn")

LOCK_TRIGGERS["قفل الكل"] = ("lock", "*", "delete")
LOCK_TRIGGERS["قفل كل"] = ("lock", "*", "delete")
LOCK_TRIGGERS["فتح الكل"] = ("unlock", "*", "delete")

# حالة القفل: "off" | "on:<mode>"
MODE_LABELS = {
    "delete": "حذف",
    "kick": "طرد",
    "mute": "كتم",
    "warn": "تحذير",
}


def state(raw: str) -> tuple[bool, str]:
    """يحوّل القيمة المخزنة إلى (مقفول؟, نمط العقاب)."""
    if not raw or raw == "0" or raw == "off":
        return False, "delete"
    if raw.startswith("on:"):
        return True, raw[3:] or "delete"
    if raw == "1":
        return True, "delete"
    return True, raw


def value(on: bool, mode: str = "delete") -> str:
    return f"on:{mode}" if on else "off"


# ------------------------------------------------------------ detection

BAD_WORDS = (
    "كس", "طيز", "شرموط", "خرا", "عاهر", "قحبه", "قحبة", "منيوك", "زبي",
    "نيك", "ينيك", "شرموطه", "عرص", "لوطي", "خول", "كسمك", "كسم", "سكس",
)


def _has_bad_word(text: str) -> bool:
    low = text.lower()
    return any(w in low for w in BAD_WORDS)


def detect(m: Message, kind: str) -> bool:
    """هل الرسالة تحتوي على المحتوى المقفول؟"""
    text = _text(m)

    if kind == "links":
        return bool(URL_RE.search(text))
    if kind == "photo":
        return bool(m.photo)
    if kind == "video":
        return bool(m.video) or bool(m.video_note)
    if kind == "videonote":
        return bool(m.video_note)
    if kind == "audio":
        return bool(m.audio)
    if kind == "voice":
        return bool(m.voice)
    if kind == "document":
        return bool(m.document) and not _is_gif(m) and not _is_video_doc(m)
    if kind == "gif":
        return _is_gif(m) or (bool(m.document) and (m.document.mime_type or "") == "image/gif")
    if kind == "sticker":
        return bool(m.sticker)
    if kind == "forward":
        return bool(m.forward_origin) or bool(getattr(m, "forward_from", None))
    if kind == "contact":
        return bool(m.contact)
    if kind == "location":
        return bool(m.location) or bool(m.venue)
    if kind == "game":
        return bool(m.game) or bool(m.dice)
    if kind == "bot":
        return bool(m.via_bot)
    if kind == "inline":
        return bool(m.via_bot) or bool(m.sender_chat)
    if kind == "markdown":
        return bool(MARKDOWN_RE.search(text))
    if kind == "hashtag":
        return bool(HASHTAG_RE.search(text))
    if kind == "mention":
        return bool(MENTION_RE.search(text))
    if kind == "arabic":
        return bool(ARABIC_RE.search(text))
    if kind == "english":
        return bool(ENGLISH_RE.search(text))
    if kind == "edit":
        return False  # يتعامل معاه في هاندلر التعديل
    if kind == "editmedia":
        return False
    if kind == "service":
        return bool(
            m.new_chat_members or m.left_chat_member or m.new_chat_title
            or m.new_chat_photo or m.delete_chat_photo or m.pinned_message
            or m.group_chat_created or m.supergroup_chat_created
            or m.channel_chat_created or m.migrate_to_chat_id
            or m.migrate_from_chat_id or m.message_auto_delete_timer_changed
            or m.video_chat_started or m.video_chat_ended
            or m.video_chat_participants_invited
        )
    if kind == "reply":
        return bool(m.reply_to_message)
    if kind == "text":
        return bool(m.text) and not m.text.startswith("/")
    if kind == "badwords":
        return _has_bad_word(text)
    if kind == "phone":
        return bool(PHONE_RE.search(text))
    if kind == "idpost":
        return bool(re.search(r"\b\d{6,}\b", text))
    if kind == "cliche":
        return "كليشة" in text
    if kind == "animsticker":
        return bool(m.sticker) and bool(getattr(m.sticker, "is_animated", False))
    if kind == "mentionall":
        return "@all" in text.lower() or "@everyone" in text.lower()
    return False


def _is_gif(m: Message) -> bool:
    if m.animation:
        return True
    d = m.document
    return bool(d) and (d.mime_type or "") in ("image/gif", "video/mp4") and \
        bool(getattr(d, "file_name", "") or "").lower().endswith(".gif")


def _is_video_doc(m: Message) -> bool:
    d = m.document
    return bool(d) and (d.mime_type or "").startswith("video/")


CHECK_ORDER: tuple[str, ...] = tuple(dict.fromkeys(s.check for s in LOCKS if s.check))
