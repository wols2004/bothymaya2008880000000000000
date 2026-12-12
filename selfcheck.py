"""اختبار تشغيل: بيمرر تحديثات حقيقية على الـDispatcher من غير شبكة.

بيتحقق إن كل أمر مسجل بيوصل لهاندلر، وإن البوت بيرد فعلًا.
"""
from __future__ import annotations

import asyncio
import io
import os
import sys
import tempfile
from datetime import datetime

os.environ.setdefault("TOKEN", "123456:TEST")
os.environ.setdefault("ADMIN_ID", "999")
os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from aiogram import Bot                      # noqa: E402
from aiogram.client.session.base import BaseSession  # noqa: E402
from aiogram.exceptions import TelegramBadRequest  # noqa: E402
from aiogram.methods import TelegramMethod   # noqa: E402
from aiogram.types import (                  # noqa: E402
    CallbackQuery, Chat, ChatFullInfo, ChatMemberAdministrator,
    ChatMemberMember, ChatMemberOwner, ChatPhoto, File, InputRichBlockButtons,
    InputRichBlockPhoto, InputRichBlockSlideshow, Message, PhotoSize, Update,
    User, UserProfilePhotos,
)

from dispatch import get_actions  # noqa: E402
from registry import TRIGGERS              # noqa: E402
import db                             # noqa: E402

BOT_ID = 123456                                # من التوكن 123456:TEST
CHAT_ID = -1001234567890
USER_ID = 555
OWNER_ID = 999

sent: list[str] = []
deleted: list[int] = []
restricted: list[tuple[int, bool]] = []
photos_sent: list[tuple[str, str]] = []      # (file_id, caption)
copied: list[tuple[int, int, int]] = []       # (إلى, من, message_id) — CopyMessage
pinned: list[int] = []                        # PinChatMessage
left: list[int] = []                          # LeaveChat
banned_in: list[tuple[int, int]] = []         # (chat_id, user_id) — BanChatMember
media_edits: list[tuple[str, str]] = []       # (file_id, caption) بعد edit_media
albums: list[dict] = []                       # ألبومات SendMediaGroup
rich: list[dict] = []                         # رسائل غنية (إرسال أو تعديل)
rich_send_ok = {"value": True}                # إرسال الرسالة الغنية بينجح؟
ban_fail = {"value": False}                   # تيليجرام بيرفض الحظر؟
album_send_ok = {"value": True}              # إرسال الألبوم نفسه بينجح؟
button_msg_ok = {"value": True}              # رسالة الزرار تحت الألبوم بتوصل؟
photo_count = {"value": 1}                    # عدد صور البروفايل
dev_chat = {"ok": True}                       # هل حساب المطور بيتجاب من تيليجرام
sub_state = {"value": False}                  # مشترك في قناة السورس؟
sub_extra = {"value": False}                  # مشترك في القناة التانية (-1009999)؟
bot_admin = {"ok": True, "missing": []}       # البوت أدمن في المجموعة؟
markup_links: list[list[tuple[str, str]]] = []  # (نص الزرار, اللينك)
answers: list[tuple[str, bool]] = []          # ردود الكولباك (نص, تنبيه)
photo_chats: list[int] = []                   # الشات اللي اتبعت له SendPhoto
markups: list[list[str]] = []                # نص أزرار آخر رسالة/تعديل
markup_data: list[list[str]] = []             # callback_data لكل زرار
has_photo = {"value": True}
STATS = {"checks": 0}


def _flat(rt) -> str:
    """RichText (نص أو قايمة أو كائن فيه text) -> نص عادي."""
    if rt is None:
        return ""
    if isinstance(rt, str):
        return rt
    if isinstance(rt, (list, tuple)):
        return "".join(_flat(x) for x in rt)
    txt = getattr(rt, "text", None)
    if txt is not None:
        return _flat(txt)
    return str(rt)


def card_text() -> str:
    """نص آخر كارت اتبعت: رسالة غنية أو صورة."""
    if rich:
        return rich[-1]["caption"]
    if photos_sent:
        return photos_sent[-1][1]
    return ""


class FakeSession(BaseSession):
    """جلسة بتقلد تيليجرام: بترجع ردود ثابتة وبتسجل اللي اتبعت."""

    async def make_request(self, bot: Bot, method: TelegramMethod, timeout=None):
        name = type(method).__name__
        if name == "GetMe":
            return User(id=1, is_bot=True, first_name="GuardBot", username="guardbot")
        if name == "CopyMessage":
            copied.append((int(getattr(method, "chat_id", CHAT_ID)),
                           int(getattr(method, "from_chat_id", CHAT_ID)),
                           int(getattr(method, "message_id", 0))))
        if name == "PinChatMessage":
            pinned.append(int(getattr(method, "chat_id", CHAT_ID)))
            return True
        if name == "LeaveChat":
            left.append(int(getattr(method, "chat_id", CHAT_ID)))
            return True
        if (name in ("SendRichMessage", "EditMessageText")
                and getattr(method, "rich_message", None) is not None):
            if name == "SendRichMessage" and not rich_send_ok["value"]:
                raise TelegramBadRequest(
                    method=method,
                    message="Bad Request: rich messages are not supported")
            content = method.rich_message
            blocks = list(getattr(content, "blocks", None) or [])
            kinds: list[str] = []
            photos: list[str] = []
            cap = ""
            buttons: list[str] = []
            button_data: list[str] = []
            for b in blocks:
                kinds.append(type(b).__name__)
                if isinstance(b, InputRichBlockSlideshow):
                    photos = [str(getattr(x.photo, "media", "")) for x in (b.blocks or [])]
                    cap = _flat(b.caption.text) if b.caption else ""
                elif isinstance(b, InputRichBlockPhoto):
                    photos = [str(getattr(b.photo, "media", ""))]
                    cap = _flat(b.caption.text) if b.caption else ""
                elif isinstance(b, InputRichBlockButtons):
                    buttons = [_flat(x.text) for x in (b.buttons or [])]
                    button_data = [x.callback_data or "" for x in (b.buttons or [])]
            rich.append({
                "edit": name == "EditMessageText",
                "message_id": int(getattr(method, "message_id", 0) or 0),
                "kinds": kinds,
                "photos": photos,
                "caption": cap,
                "buttons": buttons,
                "button_data": button_data,
                "is_rtl": bool(getattr(content, "is_rtl", False)),
                "reply_to": getattr(
                    getattr(method, "reply_parameters", None), "message_id", None),
            })
            if cap:
                sent.append(cap)
            return Message(message_id=300, date=datetime.now(),
                           chat=Chat(id=int(getattr(method, "chat_id", CHAT_ID) or CHAT_ID),
                                     type="supergroup"), caption=cap)
        if name in ("SendMessage", "EditMessageText", "CopyMessage"):
            if (getattr(method, "text", "") == "تفاعل"
                    and not button_msg_ok["value"]):
                raise TelegramBadRequest(method=method,
                                         message="Bad Request: chat not found")
            sent.append(getattr(method, "text", ""))
            rm = getattr(method, "reply_markup", None)
            if rm is not None:
                markups.append([b.text for row in rm.inline_keyboard for b in row])
                markup_data.append([b.callback_data or "" for row in rm.inline_keyboard
                                    for b in row])
                markup_links.append([(b.text, b.url) for row in rm.inline_keyboard
                                     for b in row])
            return Message(
                message_id=1,
                date=datetime.now(),
                chat=Chat(id=getattr(method, "chat_id", CHAT_ID), type="supergroup"),
                text=getattr(method, "text", ""),
            )
        if name == "GetChat":
            target = getattr(method, "chat_id", "")
            if isinstance(target, int):
                # معلومات مجموعة (كارت التفعيل)
                return ChatFullInfo.model_construct(
                    id=target, type="supergroup", title="مجموعة الاختبار",
                    description="وصف المجموعة",
                    photo=ChatPhoto.model_construct(
                        small_file_id="GROUP_SMALL", small_file_unique_id="gs1",
                        big_file_id="GROUP_BIG", big_file_unique_id="gb1"),
                )
            if "nope" in str(target):
                raise RuntimeError("chat not found")
            if "SourceHouda" in str(target):
                return ChatFullInfo.model_construct(
                    id=555000, type="channel", title="قناة السورس",
                    username="SourceHouda")
            if not dev_chat["ok"]:
                raise RuntimeError("chat not found")
            # model_construct مش بيفلتر الحقول المطلوبة، فبيشتغل مع أي نسخة aiogram
            return ChatFullInfo.model_construct(
                id=777000, type="private", username="sw_of", first_name="حودا",
                photo=ChatPhoto.model_construct(
                    small_file_id="DEV_SMALL", small_file_unique_id="ds1",
                    big_file_id="DEV_BIG", big_file_unique_id="db1"),
            )
        if name == "GetChatMember":
            uid = getattr(method, "user_id", 0)
            target = str(getattr(method, "chat_id", ""))
            if target == "-1009999" and not sub_extra["value"]:
                raise RuntimeError("Bad Request: user not found")
            if "SourceHouda" in target:
                if not sub_state["value"]:
                    raise RuntimeError("Bad Request: user not found")
                return ChatMemberMember.model_construct(
                    user=User(id=uid, is_bot=False, first_name="محمود"),
                    status="member")
            if uid == BOT_ID:     # البوت نفسه في المجموعة
                if not bot_admin["ok"]:
                    return ChatMemberMember.model_construct(
                        user=User(id=1, is_bot=True, first_name="GuardBot"),
                        status="member")
                rights = {"can_delete_messages": True, "can_restrict_members": True,
                          "can_pin_messages": True, "can_invite_users": True,
                          "can_manage_chat": True}
                for field in bot_admin["missing"]:
                    rights[field] = False
                return ChatMemberAdministrator.model_construct(
                    user=User(id=1, is_bot=True, first_name="GuardBot"),
                    status="administrator", **rights)
            if uid == OWNER_ID:
                return ChatMemberOwner(user=User(id=uid, is_bot=False, first_name="Owner"),
                                       is_anonymous=False)
            return ChatMemberMember(user=User(id=uid, is_bot=False, first_name="User"))
        if name == "DeleteMessage":
            deleted.append(getattr(method, "message_id", 0))
            return True
        if name == "RestrictChatMember":
            perms = getattr(method, "permissions", None)
            restricted.append((getattr(method, "user_id", 0),
                               bool(getattr(perms, "can_send_messages", True))))
            return True
        if name == "BanChatMember":
            if ban_fail["value"]:
                raise TelegramBadRequest(
                    method=method,
                    message="Bad Request: not enough rights to restrict/unrestrict "
                            "chat member")
            banned_in.append((int(getattr(method, "chat_id", CHAT_ID)),
                              int(getattr(method, "user_id", 0))))
            return True
        if name == "UnbanChatMember":
            return True
        if name == "GetChatMemberCount":
            return 42
        if name == "GetUserProfilePhotos":
            if not has_photo["value"] or photo_count["value"] <= 0:
                return UserProfilePhotos(total_count=0, photos=[])
            sets = [[PhotoSize(file_id=f"PHOTO_{i + 1}", file_unique_id=f"u{i}",
                               width=800, height=800)]
                    for i in range(photo_count["value"])]
            return UserProfilePhotos(total_count=len(sets), photos=sets)
        if name == "GetFile":
            return File.model_construct(file_id=getattr(method, "file_id", ""),
                                        file_unique_id="f1", file_size=4096,
                                        file_path="photos/card.jpg")
        if name == "SendPhoto":
            cap = getattr(method, "caption", "") or ""
            photos_sent.append((getattr(method, "photo", ""), cap))
            photo_chats.append(getattr(method, "chat_id", CHAT_ID))
            rm = getattr(method, "reply_markup", None)
            if rm is not None:
                markups.append([b.text for row in rm.inline_keyboard for b in row])
                markup_data.append([b.callback_data or "" for row in rm.inline_keyboard
                                    for b in row])
                markup_links.append([(b.text, b.url) for row in rm.inline_keyboard
                                     for b in row])
            sent.append(cap)
            return Message(message_id=3, date=datetime.now(),
                           chat=Chat(id=CHAT_ID, type="supergroup"), caption=cap)
        if name == "SendMediaGroup":
            if not album_send_ok["value"]:
                raise TelegramBadRequest(method=method,
                                         message="Bad Request: wrong file identifier")
            media = list(getattr(method, "media", []) or [])
            items = [getattr(x, "media", "") for x in media]
            albums.append({
                "ids": [x if isinstance(x, str) else "PAINTED" for x in items],
                "kinds": ["id" if isinstance(x, str) else "painted" for x in items],
                "captions": [getattr(x, "caption", "") or "" for x in media],
                "chat_id": int(getattr(method, "chat_id", CHAT_ID)),
            })
            return [Message(message_id=200 + i, date=datetime.now(),
                            chat=Chat(id=int(getattr(method, "chat_id", CHAT_ID)),
                                      type="supergroup"),
                            media_group_id="g1")
                    for i in range(len(media))]
        if name == "AnswerCallbackQuery":
            answers.append((getattr(method, "text", "") or "",
                            bool(getattr(method, "show_alert", False))))
            return True
        if name == "EditMessageMedia":
            media = getattr(method, "media", None)
            media_edits.append((getattr(media, "media", ""),
                                getattr(media, "caption", "")))
            rm = getattr(method, "reply_markup", None)
            if rm is not None:
                markups.append([b.text for row in rm.inline_keyboard for b in row])
            return Message(message_id=3, date=datetime.now(),
                           chat=Chat(id=CHAT_ID, type="supergroup"),
                           caption=getattr(media, "caption", ""))
        if name == "EditMessageReplyMarkup":
            mid = int(getattr(method, "message_id", 0) or 0)
            # رسايل الألبوم بتبدأ من 200: تيليجرام بيرفض تعديلها (message can't be edited)
            if mid >= 200 and not album_markup_ok["value"]:
                raise TelegramBadRequest(
                    method=method,
                    message="Bad Request: message can't be edited")
            rm = getattr(method, "reply_markup", None)
            if rm is not None:
                markups.append([b.text for row in rm.inline_keyboard for b in row])
            return True
        if name in ("SendAudio", "SendPhoto", "SendDocument", "SendVideo"):
            sent.append(f"[{name}]")
            return Message(message_id=2, date=datetime.now(),
                           chat=Chat(id=CHAT_ID, type="supergroup"))
        if name == "ExportChatInviteLink":
            return "https://t.me/+testlink"
        return True

    async def stream_content(self, *args, **kwargs):
        yield sample_jpeg()

    async def close(self) -> None:
        return None


def sample_jpeg() -> bytes:
    """صورة تجريبية بدل تحميل صورة البروفايل من تيليجرام."""
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (320, 320), (40, 40, 40)).save(buf, "JPEG")
    return buf.getvalue()


def _source_of(name: str) -> str:
    """نص ملف من فولدر البوت (للتحقق من الكود نفسه)."""
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, name), encoding="utf-8") as fh:
        return fh.read()


def make_bot() -> Bot:
    bot = Bot(token="123456:TEST")
    bot.session = FakeSession()
    return bot


def msg(text: str, reply_to: Message | None = None, uid: int = USER_ID) -> Update:
    m = Message(
        message_id=10,
        date=datetime.now(),
        chat=Chat(id=CHAT_ID, type="supergroup", title="مجموعة الاختبار"),
        from_user=User(id=uid, is_bot=False, first_name="محمود"),
        text=text,
        reply_to_message=reply_to,
    )
    return Update(update_id=1, message=m)


def peer() -> Message:
    return Message(
        message_id=9,
        date=datetime.now(),
        chat=Chat(id=CHAT_ID, type="supergroup"),
        from_user=User(id=777, is_bot=False, first_name="عضو"),
        text="اهلا",
    )


# (النص, هل ينفذها المالك؟)
CASES = [
    ("تفعيل", False),
    ("الاوامر", False),
    ("الاعدادات", False),
    ("الاعدادات", True),
    ("قفل الروابط", True),
    ("فتح الروابط", True),
    ("قفل البصمات", True),
    ("قفل الكل", True),
    ("فتح الكل", True),
    ("الاحصائيات", False),
    ("ايدي", False),
    ("نقاطي", False),
    ("لعبة", False),
    ("الوقت", False),
    ("الرياضيات 12*8", False),
    ("زخرفة نص", False),
    ("عكس مرحبا", False),
    ("اضف رد س لا", True),
    ("الردود", False),
    ("حذف رد س", True),
    ("وضع ترحيب أهلاً {name}", True),
    ("تفعيل الترحيب", True),
    ("الترحيب", False),
    ("قناة الاشتراك", False),
    ("اذاعه رسالة تجربة", True),
    ("الرتب", True),
    ("الادمنية", False),
    ("مسح المحظورين", True),
    ("كشف البوت", False),
    ("السورس", False),
    ("رتبتي", False),
    ("المجموعات", False),
    ("غ3", False),
    ("مدري", False),
    ("هلو", False),
    ("وضع اسم بوت تجربة", True),
    ("تعيين قناة الاشتراك @testchan", True),
    ("قفل التوجيه", True),
    ("فتح التوجيه", True),
    ("تعطيل الاعضاء", True),
    ("تفعيل الاعضاء", True),
    ("تفعيل الالعاب", True),
    ("مسح الردود", True),
    ("الردود العامه", False),
    ("اضف امر تجربة رد", True),
    ("الاوامر المضافه", False),
    ("قائمة المنع", False),
    ("مسح قائمة المنع", True),
    ("تحشيش", False),
    ("اسئله", False),
    ("معاني", False),
    ("زخرف", False),
    ("جهاتي", False),
    ("لقبي", False),
    ("كتم لمدة 10", True),
    ("الغاء الكتم", True),
    ("تثبيت", True),
    ("الغاء التثبيت", True),
    ("مسح", True),
    ("تصميت الكل", True),
    ("رفع التصميت", True),
    ("تقييد", True),
    ("الغاء التقييد", True),
    ("طرد", True),
    ("الغاء الحظر", True),
    ("رابط الحذف", True),
    ("المشتركين", False),
    ("عدد الميديا", False),
    ("رسائلي", False),
    ("صورتي", False),
    ("كشف", True),
    ("القوانين", False),
    ("ضع قوانين ممنوع السبام", True),
    ("تعيين رد التواصل كلمني خاص", True),
    ("مسح القوانين", True),
    ("ضع اسم مجموعة جديدة", True),
    ("وضع اسم مجموعة تانية", True),
    ("ضع وصف وصف تجريبي", True),
    ("وضع وصف وصف تاني", True),
    ("تنظيف 20", True),
    ("/rmsg 5", True),
    ("بيع نقودي 10", False),
    ("بيع نقاطي 5", False),
    ("تدان", False),
]


async def run() -> int:
    # عدّاد لكل سطر نتيجة (PASS/FAIL/SILENT) عشان الإجمالي يتحسب لوحده
    import builtins

    real_print = builtins.print

    def print(*args, **kwargs):  # noqa: A001
        real_print(*args, **kwargs)
        first = str(args[0]) if args else ""
        if first.startswith(("PASS", "FAIL", "SILENT")):
            STATS["checks"] += 1

    from main import build

    db.init()

    # مسجل لكل استعلام بيمر على طبقة التخزين (عشان نتأكد إنه صالح لـ Postgres)
    class _Recorder:
        def __init__(self, inner):
            self.inner = inner
            self.sqls = []

        @property
        def name(self):
            return self.inner.name

        def execute(self, sql, params=()):
            self.sqls.append(sql)
            return self.inner.execute(sql, params)

        def query(self, sql, params=()):
            self.sqls.append(sql)
            return self.inner.query(sql, params)

        def close(self):
            return self.inner.close()

    recorder = _Recorder(db.backend())
    db._backend = recorder

    bot, dp = build()
    await bot.session.close()
    bot.session = FakeSession()

    actions = get_actions()
    no_handler = sorted({v[0] for v in TRIGGERS.values()} - set(actions))
    print(f"triggers: {len(TRIGGERS)}  actions: {len(actions)}  "
          f"handlers مفقودة: {len(no_handler)}")
    if no_handler:
        print("  ", no_handler)

    failures = 0
    # ندي المستخدم نقاط عشان نختبر بيع النقاط
    db.bump_counter(CHAT_ID, f"points:{USER_ID}", 50)

    # أوامر متوقع إنها ساكتة بنفس منطق الأصل (كلمات جولة اللعبة)
    EXPECTED_SILENT = {"تدان"}

    for text, as_owner in CASES:
        before = len(sent)
        uid = OWNER_ID if as_owner else USER_ID
        try:
            await dp.feed_update(bot, msg(text, uid=uid))
        except Exception as exc:  # noqa: BLE001
            print(f"FAIL  {text!r}: {exc}")
            failures += 1
            continue
        replied = len(sent) > before
        if text in EXPECTED_SILENT:
            ok = not replied
            print(f"{'PASS' if ok else 'FAIL'}  {text!r} (ساكت زي الأصل)")
            failures += 0 if ok else 1
            continue
        print(f"{'PASS' if replied else 'SILENT'}  {text!r} -> {sent[-1][:60] if replied else ''}")
        if not replied:
            failures += 1

    # أمر إداري بالرد على عضو
    before = len(sent)
    await dp.feed_update(bot, msg("حظر", reply_to=peer()))
    print(f"{'PASS' if len(sent) > before else 'FAIL'}  'حظر' (بالرد)")
    failures += 0 if len(sent) > before else 1

    before = len(sent)
    await dp.feed_update(bot, msg("رفع ادمن", reply_to=peer()))
    print(f"{'PASS' if len(sent) > before else 'FAIL'}  'رفع ادمن' (بالرد)")
    failures += 0 if len(sent) > before else 1

    # ---------------- المرحلة 2: الحماية الفعلية ----------------
    print("\n--- اختبار الحماية ---")
    db.set_(CHAT_ID, "lock:links", "on:delete")
    import cache as _cache
    _cache.invalidate(f"settings:{CHAT_ID}")
    deleted.clear()
    await dp.feed_update(bot, msg("شوف الرابط ده https://example.com"))
    ok = len(deleted) > 0
    print(f"{'PASS' if ok else 'FAIL'}  قفل الروابط حذف الرسالة")
    failures += 0 if ok else 1

    db.set_(CHAT_ID, "lock:links", "off")
    _cache.invalidate(f"settings:{CHAT_ID}")
    deleted.clear()
    await dp.feed_update(bot, msg("شوف الرابط ده https://example.com"))
    ok = len(deleted) == 0
    print(f"{'PASS' if ok else 'FAIL'}  فتح الروابط ساب الرسالة")
    failures += 0 if ok else 1

    # المالك مستثنى من الأقفال
    db.set_(CHAT_ID, "lock:links", "on:delete")
    _cache.invalidate(f"settings:{CHAT_ID}")
    _cache.clear()
    deleted.clear()
    await dp.feed_update(bot, msg("https://example.com", uid=OWNER_ID))
    ok = len(deleted) == 0
    print(f"{'PASS' if ok else 'FAIL'}  المالك مستثنى من القفل")
    failures += 0 if ok else 1
    db.set_(CHAT_ID, "lock:links", "off")
    _cache.clear()

    # الترحيب عند دخول عضو
    db.set_group_field(CHAT_ID, "welcome_on", 1)
    db.set_group_field(CHAT_ID, "welcome_text", "أهلاً {name} في {chat}")
    before = len(sent)
    newbie = Message(message_id=11, date=datetime.now(),
                     chat=Chat(id=CHAT_ID, type="supergroup", title="مجموعة الاختبار"),
                     from_user=User(id=888, is_bot=False, first_name="عضو جديد"),
                     new_chat_members=[User(id=888, is_bot=False, first_name="عضو جديد")])
    await dp.feed_update(bot, Update(update_id=2, message=newbie))
    ok = len(sent) > before and "عضو جديد" in sent[-1]
    print(f"{'PASS' if ok else 'FAIL'}  الترحيب بالعضو الجديد")
    failures += 0 if ok else 1

    # ---------------- المرحلة 3: هرم الرتب ----------------
    print("\n--- اختبار الرتب ---")
    import ranks as _ranks
    order = [r.key for r in _ranks.RANKS]
    expected = ["owner", "developer", "creator_primary", "creator", "manager",
                "admin", "vip", "sourcedev"]
    ok = order == expected
    print(f"{'PASS' if ok else 'FAIL'}  ترتيب الرتب: {order}")
    failures += 0 if ok else 1

    levels = {r.key: r.level for r in _ranks.RANKS}
    ok = (levels["developer"] > levels["creator_primary"] > levels["creator"]
          > levels["manager"] > levels["admin"] > levels["vip"])
    print(f"{'PASS' if ok else 'FAIL'}  المستويات: {levels}")
    failures += 0 if ok else 1

    peer_id = 777
    before = len(sent)
    await dp.feed_update(bot, msg("رفع منشئ اساسي", reply_to=peer(), uid=OWNER_ID))
    stored = db.rank_of(CHAT_ID, peer_id)
    ok = stored == "creator_primary" and len(sent) > before
    print(f"{'PASS' if ok else 'FAIL'}  رفع منشئ اساسي -> {stored}")
    failures += 0 if ok else 1

    await dp.feed_update(bot, msg("رفع منشئ", reply_to=peer(), uid=OWNER_ID))
    stored = db.rank_of(CHAT_ID, peer_id)
    ok = stored == "creator"
    print(f"{'PASS' if ok else 'FAIL'}  رفع منشئ (رتبة منفصلة) -> {stored}")
    failures += 0 if ok else 1

    await dp.feed_update(bot, msg("رفع منشئ اساسي", reply_to=peer(), uid=OWNER_ID))
    before = len(sent)
    await dp.feed_update(bot, msg("قائمه المنشئين الاساسي", uid=OWNER_ID))
    ok = len(sent) > before and "منشئ اساسي" in sent[-1]
    print(f"{'PASS' if ok else 'FAIL'}  قائمة المنشئين الاساسي")
    failures += 0 if ok else 1

    # الحماية: عضو عادي (مستوى 0) ميقدرش يرفع رتبة
    await dp.feed_update(bot, msg("رفع منشئ اساسي", reply_to=peer(), uid=USER_ID))
    stored = db.rank_of(CHAT_ID, peer_id)
    ok = stored == "creator_primary"
    print(f"{'PASS' if ok else 'FAIL'}  عضو عادي مرفض (الرتبة زي ما هي: {stored})")
    failures += 0 if ok else 1

    # ---------------- المرحلة 4: قائمة الأوامر بالأزرار ----------------
    print("\n--- اختبار قائمة الاوامر ---")
    import helpmenu
    kb = helpmenu.main_kb()
    labels = [[b.text for b in row] for row in kb.inline_keyboard]
    expected_rows = [
        ["{1}", "{2}"], ["{3}", "{4}"], ["{5}", "{6}"],
        ["{ م المطور }", "{ الالعاب }"], ["{ اوامر التسليه }"],
        ["{ الفتح / القفل }", "{ التفعيل / التعطيل }"], ["قناه السورس"],
    ]
    ok = labels == expected_rows
    print(f"{'PASS' if ok else 'FAIL'}  شكل الأزرار {len(labels)} صف")
    if not ok:
        print("   got:", labels)
    failures += 0 if ok else 1

    url_ok = any(getattr(b, "url", None) for row in kb.inline_keyboard for b in row)
    print(f"{'PASS' if url_ok else 'FAIL'}  زرار قناه السورس URL")
    failures += 0 if url_ok else 1

    sizes = {k: len(v.body()) for k, v in helpmenu.SECTIONS.items()}
    ok = all(0 < n <= 4096 for n in sizes.values())
    print(f"{'PASS' if ok else 'FAIL'}  كل الأقسام جوه حد تيليجرام: {sizes}")
    failures += 0 if ok else 1

    before = len(sent)
    await dp.feed_update(bot, msg("الاوامر", uid=USER_ID))
    ok = len(sent) > before and "اوامر البوت الرئيسيه" in sent[-1]
    print(f"{'PASS' if ok else 'FAIL'}  «الاوامر» بيرد بالقائمة")
    failures += 0 if ok else 1

    for sec in ("protect", "admin", "fun", "toggles"):
        cb2 = CallbackQuery(id="2", from_user=User(id=USER_ID, is_bot=False, first_name="محمود"),
                            chat_instance="1", data=f"h:s:{sec}",
                            message=Message(message_id=30, date=datetime.now(),
                                            chat=Chat(id=CHAT_ID, type="supergroup"),
                                            text="الاوامر"))
        before = len(sent)
        await dp.feed_update(bot, Update(update_id=10, callback_query=cb2))
        ok = len(sent) > before
        print(f"{'PASS' if ok else 'FAIL'}  قسم {sec}")
        failures += 0 if ok else 1

    cb3 = CallbackQuery(id="3", from_user=User(id=USER_ID, is_bot=False, first_name="محمود"),
                        chat_instance="1", data="h:main",
                        message=Message(message_id=30, date=datetime.now(),
                                        chat=Chat(id=CHAT_ID, type="supergroup"),
                                        text="قسم"))
    before = len(sent)
    await dp.feed_update(bot, Update(update_id=11, callback_query=cb3))
    ok = len(sent) > before and "اوامر البوت الرئيسيه" in sent[-1]
    print(f"{'PASS' if ok else 'FAIL'}  زرار الرجوع للقائمة")
    failures += 0 if ok else 1

    # ---------------- المرحلة 5: كارت الايدي ----------------
    print("\n--- اختبار كارت الايدي ---")
    import cards as _cards
    _cards.set_emoji(_cards.DEFAULT_EMOJI)
    has_photo["value"] = True
    photos_sent.clear()
    markups.clear()
    target_peer = User(id=4242, is_bot=False, first_name="سارة", username="sara_x")
    reply_msg = Message(message_id=9, date=datetime.now(),
                        chat=Chat(id=CHAT_ID, type="supergroup"),
                        from_user=target_peer, text="hi")
    db.bump_member(CHAT_ID, 4242, 250)
    rich.clear()
    photos_sent.clear()
    await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))

    ok = bool(rich) and rich[-1]["photos"] == ["PHOTO_1"]
    print(f"{'PASS' if ok else 'FAIL'}  الكارت بيتبعت بصورة البروفايل")
    failures += 0 if ok else 1

    cap = rich[-1]["caption"] if rich else ""
    checks = {
        "الاسم": "سارة" in cap,
        "المعرف": "@sara_x" in cap.replace("\u200e", ""),
        "الايدي": "4242" in cap,
        "الرتبة": "الرتبة" in cap,
        "الرسايل": "250" in cap,
        "مفيش عنوان مجموعة": "مجموعة الاختبار" not in cap,
        "كله عربي": "UserName" not in cap and "MsGs" not in cap,
    }
    bad = [k for k, v in checks.items() if not v]
    print(f"{'PASS' if not bad else 'FAIL'}  محتوى الكابشن عربي: {bad or 'تمام'}")
    failures += 0 if not bad else 1

    ok = bool(rich) and rich[-1]["buttons"] == [f"0 {_cards.current_emoji()}"]
    print(f"{'PASS' if ok else 'FAIL'}  زرار التفاعل الافتراضي: {rich[-1]['buttons'] if rich else None}")
    failures += 0 if ok else 1

    # صورة مش متاحة -> نص بنفس المعلومات ونفس الزرار
    has_photo["value"] = False
    photos_sent.clear()
    before = len(sent)
    await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))
    ok = (not photos_sent) and len(sent) > before and "سارة" in sent[-1]
    print(f"{'PASS' if ok else 'FAIL'}  مفيش صورة -> بيرجع نص")
    failures += 0 if ok else 1
    has_photo["value"] = True

    # التفاعل: مرة واحدة لكل عضو على كل كارت
    for _t in ("reactions", "reaction_votes", "reaction_members"):
        db.execute(f"DELETE FROM {_t} WHERE chat_id=? AND target_id=?", (CHAT_ID, 4242))
    card_msg = Message(message_id=50, date=datetime.now(),
                       chat=Chat(id=CHAT_ID, type="supergroup"), text="كارت")
    emo = _cards.current_emoji()

    async def press_idr(uid: int, update_id: int) -> None:
        cb = CallbackQuery(id=f"r{update_id}", from_user=User(id=uid, is_bot=False,
                                                             first_name="محمود"),
                           chat_instance="1", data="idr:4242", message=card_msg)
        await dp.feed_update(bot, Update(update_id=update_id, callback_query=cb))

    rich.clear()
    await press_idr(USER_ID, 21)
    ok = (db.reaction_count(CHAT_ID, 4242) == 1 and bool(rich)
          and rich[-1]["edit"] is True and rich[-1]["buttons"] == [f"1 {emo}"])
    print(f"{'PASS' if ok else 'FAIL'}  أول دوسة -> تفاعل واحد جوه الكارت {rich[-1]['buttons'] if rich else None}")
    failures += 0 if ok else 1

    answers.clear()
    await press_idr(USER_ID, 22)
    ok = (db.reaction_count(CHAT_ID, 4242) == 1
          and bool(answers) and "متفاعل" in answers[-1][0])
    print(f"{'PASS' if ok else 'FAIL'}  نفس العضو تاني -> مفيش زيادة: {answers[-1][0] if answers else None}")
    failures += 0 if ok else 1

    await press_idr(777, 23)
    ok = db.reaction_count(CHAT_ID, 4242) == 2 and rich[-1]["buttons"] == [f"2 {emo}"]
    print(f"{'PASS' if ok else 'FAIL'}  عضو تاني -> التفاعل بقى 2 {rich[-1]['buttons']}")
    failures += 0 if ok else 1

    await press_idr(778, 24)
    await press_idr(778, 25)
    ok = db.reaction_count(CHAT_ID, 4242) == 3
    print(f"{'PASS' if ok else 'FAIL'}  عضو تالت داس مرتين -> التفاعل 3 مش 4")
    failures += 0 if ok else 1

    # تسمية الرتبة
    import ranks as _rk
    cases = {
        ("creator_primary", "member"): "منشئ اساسي",
        ("creator", "member"): "منشئ",
        ("manager", "member"): "مدير",
        ("admin", "member"): "ادمن",
        ("vip", "member"): "مميز",
        ("", "member"): "عضو",
        ("", "administrator"): "مشرف الجروب",
        ("", "creator"): "منشئ الجروب",
    }
    bad = [(k, _cards.rank_label(*k), v) for k, v in cases.items()
           if _cards.rank_label(*k) != v]
    print(f"{'PASS' if not bad else 'FAIL'}  تسمية الرتب بالعربي: {bad or 'تمام'}")
    failures += 0 if not bad else 1

    # تغيير الإيموجي بواسطة إداري
    ALT = "\U0001F525"
    before = len(sent)
    await dp.feed_update(bot, msg(f"اضف تفاعل {ALT}", uid=OWNER_ID))
    ok = _cards.current_emoji() == ALT and len(sent) > before
    print(f"{'PASS' if ok else 'FAIL'}  الإداري غيّر الإيموجي -> {_cards.current_emoji()}")
    failures += 0 if ok else 1

    cb5 = CallbackQuery(id="r3", from_user=User(id=790, is_bot=False, first_name="عضو"),
                        chat_instance="1", data="idr:4242", message=card_msg)
    await dp.feed_update(bot, Update(update_id=30, callback_query=cb5))
    ok = rich[-1]["buttons"] == [f"4 {ALT}"]
    print(f"{'PASS' if ok else 'FAIL'}  الإيموجي الجديد بان على كارت قديم: {rich[-1]['buttons']}")
    failures += 0 if ok else 1

    # عضو عادي مرفوض
    _cards.set_emoji(_cards.DEFAULT_EMOJI)
    before = len(sent)
    await dp.feed_update(bot, msg(f"اضف تفاعل {ALT}", uid=USER_ID))
    ok = (_cards.current_emoji() == _cards.DEFAULT_EMOJI
          and ("للإدارة" in sent[-1] or "الإدارة" in sent[-1]))
    print(f"{'PASS' if ok else 'FAIL'}  عضو عادي مرفوض ({_cards.current_emoji()})")
    failures += 0 if ok else 1

    # إيموجي غلط
    for bad_arg in ("اضف تفاعل كلمة", "اضف تفاعل"):
        before = len(sent)
        await dp.feed_update(bot, msg(bad_arg, uid=OWNER_ID))
        ok = _cards.current_emoji() == _cards.DEFAULT_EMOJI and "إيموجي" in sent[-1]
        print(f"{'PASS' if ok else 'FAIL'}  إيموجي غير صالح مرفوض: {bad_arg!r}")
        failures += 0 if ok else 1

    # أزرار اللوحة
    cb = CallbackQuery(id="1", from_user=User(id=OWNER_ID, is_bot=False, first_name="Owner"),
                       chat_instance="1", data="p:locks",
                       message=Message(message_id=20, date=datetime.now(),
                                       chat=Chat(id=CHAT_ID, type="supergroup"),
                                       text="لوحة"))
    before = len(sent)
    await dp.feed_update(bot, Update(update_id=3, callback_query=cb))
    ok = len(sent) > before
    print(f"{'PASS' if ok else 'FAIL'}  زر «الأقفال» في اللوحة")
    failures += 0 if ok else 1

    # -------- المرحلة 8ب: كارت الايدي (رسالة غنية + عرض شرائح + زرار جواه) ----
    print("\n--- اختبار كارت الايدي: رسالة غنية + عرض شرائح + زرار جوه الكارت ---")
    import userjson as _uj

    def clear_all() -> None:
        photos_sent.clear()
        albums.clear()
        markups.clear()
        markup_data.clear()
        rich.clear()
        sent.clear()
        deleted.clear()

    def reset_reactions() -> None:
        for table in ("reactions", "reaction_votes", "reaction_members"):
            db.execute(f"DELETE FROM {table} WHERE chat_id=? AND target_id=?",
                       (CHAT_ID, 4242))

    photo_count["value"] = 4
    reset_reactions()
    has_photo["value"] = True
    emo = _cards.current_emoji()
    album_send_ok["value"] = True
    button_msg_ok["value"] = True
    rich_send_ok["value"] = True
    clear_all()

    # الافتراضي: رسالة غنية فيها عرض شرائح بكل الصور
    await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))
    ok = (len(rich) == 1 and rich[-1]["kinds"][0] == "InputRichBlockSlideshow"
          and rich[-1]["photos"] == ["PHOTO_1", "PHOTO_2", "PHOTO_3", "PHOTO_4"])
    print(f"{'PASS' if ok else 'FAIL'}  4 صور -> عرض شرائح في رسالة غنية (الافتراضي)")
    failures += 0 if ok else 1

    ok = not albums and not photos_sent
    print(f"{'PASS' if ok else 'FAIL'}  مفيش ألبوم ولا صورة منفصلة مع الرسالة الغنية")
    failures += 0 if ok else 1

    ok = (bool(rich) and rich[-1]["buttons"] == [f"0 {emo}"]
          and rich[-1]["button_data"] == ["idr:4242"])
    print(f"{'PASS' if ok else 'FAIL'}  زرار التفاعل جوه الرسالة الغنية: {rich[-1]['buttons'] if rich else None}")
    failures += 0 if ok else 1

    ok = bool(rich) and rich[-1]["is_rtl"] is True
    print(f"{'PASS' if ok else 'FAIL'}  الرسالة الغنية RTL")
    failures += 0 if ok else 1

    ok = bool(rich) and rich[-1]["reply_to"] == 10
    print(f"{'PASS' if ok else 'FAIL'}  الكارت بيرد على رسالة الأمر")
    failures += 0 if ok else 1

    cap = rich[-1]["caption"] if rich else ""
    lines = [x for x in cap.split("\n") if x.strip()]
    ok = (len(lines) == 5 and cap.startswith("• الاسم") and "سارة" in cap
          and "4242" in cap and "الرتبة" in cap and "250" in cap)
    print(f"{'PASS' if ok else 'FAIL'}  الكابشن خمس سطور: الاسم للمرسايل ({len(lines)})")
    failures += 0 if ok else 1

    ok = not any(ch in cap for ch in ("❤", "🔥", "⭐", "✅", "┄", "▬", "—"))
    print(f"{'PASS' if ok else 'FAIL'}  مفيش إيموجي ولا خط فاصل في الكابشن")
    failures += 0 if ok else 1

    # الرسالة الغنية فشلت -> صورة واحدة بالكابشن والزرار في نفس الرسالة
    rich_send_ok["value"] = False
    clear_all()
    await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))
    ok = (not rich and not albums and len(photos_sent) == 1
          and photos_sent[-1][0] == "PHOTO_1" and markups[-1] == [f"0 {emo}"])
    print(f"{'PASS' if ok else 'FAIL'}  الرسالة الغنية فشلت -> صورة واحدة بالزرار")
    failures += 0 if ok else 1
    rich_send_ok["value"] = True

    # التفاعل جوه الكارت: الدوسة بتعيد بناء الرسالة بعدّاد جديد
    reset_reactions()
    clear_all()
    card_msg2 = Message(message_id=60, date=datetime.now(),
                        chat=Chat(id=CHAT_ID, type="supergroup"), text="كارت")

    async def press(uid: int, upd: int) -> None:
        cb = CallbackQuery(id=f"x{upd}",
                           from_user=User(id=uid, is_bot=False, first_name="عضو"),
                           chat_instance="1", data="idr:4242", message=card_msg2)
        await dp.feed_update(bot, Update(update_id=upd, callback_query=cb))

    await press(USER_ID, 41)
    ok = (db.reaction_count(CHAT_ID, 4242) == 1 and bool(rich)
          and rich[-1]["edit"] is True and rich[-1]["buttons"] == [f"1 {emo}"]
          and not markups)
    print(f"{'PASS' if ok else 'FAIL'}  دوسة -> العدّاد جوه الكارت بقى 1")
    failures += 0 if ok else 1

    # مرة واحدة لكل عضو نهائيًا: كارت جديد (رسالة جديدة) لنفس العضو -> مفيش زيادة
    clear_all()
    answers.clear()
    cb = CallbackQuery(id="y1", from_user=User(id=USER_ID, is_bot=False, first_name="محمود"),
                       chat_instance="1", data="idr:4242",
                       message=Message(message_id=61, date=datetime.now(),
                                       chat=Chat(id=CHAT_ID, type="supergroup"),
                                       text="كارت جديد"))
    await dp.feed_update(bot, Update(update_id=42, callback_query=cb))
    ok = (db.reaction_count(CHAT_ID, 4242) == 1 and not rich
          and bool(answers) and "متفاعل" in answers[-1][0])
    print(f"{'PASS' if ok else 'FAIL'}  كارت جديد لنفس العضو -> مفيش زيادة نهائيًا")
    failures += 0 if ok else 1

    # عضو تاني -> بيزيد عادي
    await press(777, 43)
    ok = db.reaction_count(CHAT_ID, 4242) == 2 and rich[-1]["buttons"] == [f"2 {emo}"]
    print(f"{'PASS' if ok else 'FAIL'}  عضو تاني -> التفاعل 2")
    failures += 0 if ok else 1

    # وضع الألبوم (ID_CARD_ALBUM=album) لسه شغال
    os.environ["ID_CARD_ALBUM"] = "album"
    reset_reactions()
    clear_all()
    await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))
    ok = not rich and len(albums) == 1 and albums[-1]["ids"] == ["PAINTED"] * 4
    print(f"{'PASS' if ok else 'FAIL'}  ID_CARD_ALBUM=album -> ألبوم فيه الصور الأربعة")
    failures += 0 if ok else 1

    ok = (bool(albums) and "الاسم" in albums[-1]["captions"][0]
          and not any(albums[-1]["captions"][1:]))
    print(f"{'PASS' if ok else 'FAIL'}  الألبوم: الكابشن على أول صورة بس")
    failures += 0 if ok else 1

    ok = bool(albums) and albums[-1]["kinds"] == ["painted"] * 4
    print(f"{'PASS' if ok else 'FAIL'}  الألبوم: النقط مطبوعة جوه كل صورة")
    failures += 0 if ok else 1

    ok = sent == ["تفاعل"] and markups[-1] == [f"0 {emo}"]
    print(f"{'PASS' if ok else 'FAIL'}  الألبوم: الزرار في رسالة صغيرة تحته")
    failures += 0 if ok else 1

    album_send_ok["value"] = False
    clear_all()
    await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))
    ok = len(albums) == 0 and len(photos_sent) == 1 and markups[-1] == [f"0 {emo}"]
    print(f"{'PASS' if ok else 'FAIL'}  الألبوم فشل -> صورة واحدة بالزرار")
    failures += 0 if ok else 1
    album_send_ok["value"] = True

    button_msg_ok["value"] = False
    clear_all()
    await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))
    ok = sorted(deleted) == [200, 201, 202, 203] and len(photos_sent) == 1
    print(f"{'PASS' if ok else 'FAIL'}  رسالة زرار الألبوم فشلت -> الألبوم اتمسح: {deleted}")
    failures += 0 if ok else 1
    button_msg_ok["value"] = True

    # ID_CARD_ALBUM=single -> صورة واحدة والزرار لاصق
    os.environ["ID_CARD_ALBUM"] = "single"
    clear_all()
    await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))
    ok = (not rich and not albums and len(photos_sent) == 1
          and photos_sent[-1][0] == "PHOTO_1" and markups[-1] == [f"0 {emo}"])
    print(f"{'PASS' if ok else 'FAIL'}  ID_CARD_ALBUM=single -> صورة واحدة والزرار لاصق")
    failures += 0 if ok else 1

    ok = _cards.card_mode() == "single"
    print(f"{'PASS' if ok else 'FAIL'}  ID_CARD_ALBUM=single مقروء صح")
    failures += 0 if ok else 1
    os.environ.pop("ID_CARD_ALBUM", None)

    ok = _cards.card_mode() == "rich"
    print(f"{'PASS' if ok else 'FAIL'}  من غير المتغير -> رسالة غنية (الافتراضي)")
    failures += 0 if ok else 1

    # صورة واحدة -> بلوك صورة واحدة (مش شرائح) في نفس الرسالة الغنية
    photo_count["value"] = 1
    clear_all()
    await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))
    ok = (len(rich) == 1 and rich[-1]["kinds"][0] == "InputRichBlockPhoto"
          and rich[-1]["photos"] == ["PHOTO_1"]
          and rich[-1]["buttons"] == [f"{db.reaction_count(CHAT_ID, 4242)} {emo}"])
    print(f"{'PASS' if ok else 'FAIL'}  صورة واحدة -> بلوك صورة واحدة + كابشن + زرار")
    failures += 0 if ok else 1

    cap = rich[-1]["caption"] if rich else ""
    lines = [x for x in cap.split("\n") if x.strip()]
    ok = (len(lines) == 5 and cap.startswith("• الاسم") and "سارة" in cap
          and "الرسايل" in cap and "الايدي" in cap)
    print(f"{'PASS' if ok else 'FAIL'}  كابشن الصورة الواحدة خمس سطور ({len(lines)})")
    failures += 0 if ok else 1

    # مفيش صور خالص -> نص بنفس الزرار
    has_photo["value"] = False
    clear_all()
    await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))
    ok = (not rich and not albums and len(sent) == 1
          and markups[-1] == [f"{db.reaction_count(CHAT_ID, 4242)} {_cards.current_emoji()}"])
    print(f"{'PASS' if ok else 'FAIL'}  مفيش صور -> نص بزرار التفاعل")
    failures += 0 if ok else 1
    has_photo["value"] = True
    photo_count["value"] = 4

    # النقط: الدالة نفسها
    from PIL import Image

    raw = io.BytesIO()
    Image.new("RGB", (400, 400), (35, 35, 35)).save(raw, "JPEG")
    painted = _cards.draw_dots(raw.getvalue(), 1, 4)
    ok = bool(painted)
    print(f"{'PASS' if ok else 'FAIL'}  draw_dots بيرجع صورة")
    failures += 0 if ok else 1

    def _lum(im, xy):
        r, g, b = im.getpixel(xy)[:3]
        return (r + g + b) / 3

    img2 = Image.open(io.BytesIO(painted)) if painted else None
    ok = (img2 is not None and _lum(img2, (190, 380)) > 200
          and _lum(img2, (171, 380)) < 200
          and _lum(img2, (190, 20)) < 200)
    print(f"{'PASS' if ok else 'FAIL'}  النقط تحت في نص الصورة: الحالية مليانة والباقي باهت")
    failures += 0 if ok else 1

    ok = _cards.draw_dots(raw.getvalue(), 0, 1) is None
    print(f"{'PASS' if ok else 'FAIL'}  صورة واحدة -> مفيش نقط")
    failures += 0 if ok else 1

    photo_count["value"] = 4

    # مرآة JSON لكل مستخدم
    photo_count["value"] = 4
    await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))
    data = _uj.read(4242) or {}
    need = {"id", "full_name", "username", "rank", "messages", "photos",
            "updated_at"}
    ok = (need <= set(data) and data.get("id") == 4242
          and data.get("full_name") == "سارة" and data.get("username") == "sara_x"
          and data.get("messages") == 250 and data.get("photos") == 4
          and bool(data.get("updated_at")))
    print(f"{'PASS' if ok else 'FAIL'}  ملف JSON للمستخدم: {_uj.path_for(4242)}")
    failures += 0 if ok else 1

    # لو الملفات مش قابلة للكتابة -> الكارت بيشتغل عادي
    import os as _os
    real_dir = _uj.users_dir
    _uj.users_dir = lambda: "/proc/nope/users"   # مستحيل يتكتب فيه
    before = len(sent)
    try:
        await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))
        ok = len(sent) > before
    finally:
        _uj.users_dir = real_dir
    print(f"{'PASS' if ok else 'FAIL'}  ملف JSON مش قادر يتكتب -> الكارت شغال")
    failures += 0 if ok else 1
    photo_count["value"] = 1

    # ---------------- المرحلة 9: الأسماء البديلة (اضف امر) ----------------
    print("\n--- اختبار الاسماء البديلة ---")
    import aliasflow as _af

    db.execute("DELETE FROM aliases WHERE chat_id=?", (CHAT_ID,))
    db.execute("DELETE FROM custom_commands WHERE chat_id=?", (CHAT_ID,))
    _af.forget_all()
    _af.TTL = 150.0

    async def feed(text: str, uid: int = OWNER_ID) -> list[str]:
        before = len(sent)
        await dp.feed_update(bot, msg(text, uid=uid))
        return sent[before:]

    # 1) عضو عادي مش إداري: مرفوض
    out = await feed("اضف امر", uid=USER_ID)
    ok = any("للإدارة" in x or "الإدارة" in x for x in out) and _af.state(CHAT_ID, USER_ID)[0] is None
    print(f"{'PASS' if ok else 'FAIL'}  عضو عادي مرفوض من «اضف امر»")
    failures += 0 if ok else 1

    # 2) الخطوة الأولى
    out = await feed("اضف امر")
    ok = any("الامر القديم" in x for x in out) and _af.state(CHAT_ID, OWNER_ID)[0]
    print(f"{'PASS' if ok else 'FAIL'}  «اضف امر» بيسأل على الأمر القديم")
    failures += 0 if ok else 1

    # 3) الخطوة التانية: أمر مش موجود -> مرفوض والحالة فاضلة
    out = await feed("كلامفاضي")
    st = _af.state(CHAT_ID, OWNER_ID)[0]
    ok = any("مش موجود في البوت" in x for x in out) and st and st["step"] == "old"
    print(f"{'PASS' if ok else 'FAIL'}  أمر قديم مش موجود مرفوض")
    failures += 0 if ok else 1

    # 4) أمر موجود -> بيسأل على الأمر الجديد
    out = await feed("ايدي")
    st = _af.state(CHAT_ID, OWNER_ID)[0]
    ok = any("الامر الجديد" in x for x in out) and st and st["step"] == "new"
    print(f"{'PASS' if ok else 'FAIL'}  الأمر القديم اتقبل وسأل على الجديد")
    failures += 0 if ok else 1

    # 5) كلمة موجودة في البوت -> مرفوض
    out = await feed("كتم")
    ok = any("موجود بالفعل" in x for x in out) and db.get_alias(CHAT_ID, "كتم") is None
    print(f"{'PASS' if ok else 'FAIL'}  كلمة موجودة في البوت مرفوضة")
    failures += 0 if ok else 1

    # 6) كلمة فيها مسافة -> مرفوض
    out = await feed("ا ب")
    ok = any("كلمة واحدة" in x for x in out)
    print(f"{'PASS' if ok else 'FAIL'}  كلمة فيها مسافة مرفوضة")
    failures += 0 if ok else 1

    # 7) الحفظ
    out = await feed("ا")
    ok = (any("تم حفظ الامر" in x for x in out)
          and db.get_alias(CHAT_ID, "ا") == "ايدي"
          and _af.state(CHAT_ID, OWNER_ID)[0] is None)
    print(f"{'PASS' if ok else 'FAIL'}  الاسم البديل اتحفظ: {db.get_alias(CHAT_ID, 'ا')}")
    failures += 0 if ok else 1

    # 8) الكلمة الجديدة بتنفذ نفس الأمر القديم بالظبط
    rich.clear()
    photos_sent.clear()
    await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))
    cap_old = card_text()
    rich.clear()
    photos_sent.clear()
    await dp.feed_update(bot, msg("ا", reply_to=reply_msg, uid=USER_ID))
    cap_new = card_text()
    ok = bool(cap_old) and cap_old == cap_new
    print(f"{'PASS' if ok else 'FAIL'}  «ا» ردت بنفس كارت «ايدي»")
    failures += 0 if ok else 1

    # 9) الأمر القديم لسه شغال
    rich.clear()
    photos_sent.clear()
    await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))
    ok = bool(rich or photos_sent)
    print(f"{'PASS' if ok else 'FAIL'}  الأمر القديم «ايدي» لسه شغال")
    failures += 0 if ok else 1

    # 10) الاسم البديل بيشتغل مع أمر تاني خالص
    await feed("اضف امر")
    await feed("السورس")
    out = await feed("س")
    before = len(sent)
    await dp.feed_update(bot, msg("س", uid=USER_ID))
    alias_reply = sent[before] if len(sent) > before else ""
    before = len(sent)
    await dp.feed_update(bot, msg("السورس", uid=USER_ID))
    real_reply = sent[before] if len(sent) > before else ""
    ok = bool(alias_reply) and alias_reply == real_reply
    print(f"{'PASS' if ok else 'FAIL'}  اسم بديل لأمر تاني (السورس)")
    failures += 0 if ok else 1

    # 11) اسم بديل موجود بالفعل -> مرفوض
    await feed("اضف امر")
    await feed("ايدي")
    out = await feed("ا")
    ok = any("اسم بديل موجود بالفعل" in x for x in out)
    print(f"{'PASS' if ok else 'FAIL'}  اسم بديل مكرر مرفوض")
    failures += 0 if ok else 1

    # 12) الإلغاء
    out = await feed("الغاء")
    ok = any("إلغاء العملية" in x for x in out) and _af.state(CHAT_ID, OWNER_ID)[0] is None
    print(f"{'PASS' if ok else 'FAIL'}  «الغاء» بيلغي العملية")
    failures += 0 if ok else 1

    # 13) انتهاء المدة
    await feed("اضف امر")
    _af.TTL = 0.0
    before = len(sent)
    await dp.feed_update(bot, msg("ايدي", uid=OWNER_ID))
    expired_note = any("انتهت مدة الانتظار" in x for x in sent[before:])
    ok = expired_note and _af.state(CHAT_ID, OWNER_ID)[0] is None
    _af.TTL = 150.0
    print(f"{'PASS' if ok else 'FAIL'}  انتهاء المدة بيلغي الحوار")
    failures += 0 if ok else 1

    # 14) القائمة بتعرض الأسماء البديلة
    out = await feed("الاوامر المضافه")
    ok = any("أسماء بديلة" in x and "ايدي" in x for x in out)
    print(f"{'PASS' if ok else 'FAIL'}  القائمة بتعرض الأسماء البديلة")
    failures += 0 if ok else 1

    # 15) حذف اسم بديل
    out = await feed("حذف امر س")
    ok = any("تم حذف الاسم البديل" in x for x in out) and db.get_alias(CHAT_ID, "س") is None
    print(f"{'PASS' if ok else 'FAIL'}  «حذف امر س» شال الاسم البديل")
    failures += 0 if ok else 1

    # 16) الصيغة القديمة (رد ثابت) لسه شغالة
    out = await feed("اضف امر ززز الرد الثابت")
    ok1 = any("أمر جديد" in x for x in out)
    before = len(sent)
    await dp.feed_update(bot, msg("ززز", uid=USER_ID))
    ok = ok1 and len(sent) > before and "الرد الثابت" in sent[-1]
    print(f"{'PASS' if ok else 'FAIL'}  الصيغة القديمة «اضف امر كلمة رد» لسه شغالة")
    failures += 0 if ok else 1

    # 17) الصيغة القديمة مش بتعمل ظل لأمر موجود
    out = await feed("اضف امر ايدي نص")
    ok = any("أمر موجود بالفعل" in x for x in out) and db.find_command(CHAT_ID, "ايدي") is None
    print(f"{'PASS' if ok else 'FAIL'}  «اضف امر ايدي نص» مرفوض (مش هيشتغل أصلاً)")
    failures += 0 if ok else 1

    # ---------------- المرحلة 9ب: كارت المطور / السورس ----------------
    print("\n--- اختبار كارت المطور ---")
    import devcard as _dc

    _dc.set_username("sw_of")
    _dc.set_name("حودا")
    _dc.set_bio("https://for-me-0.vercel.app/")
    dev_chat["ok"] = True

    words = ["مطور", "المطور", "مطور البوت", "/dev", "مالك", "المالك",
             "سورس", "السورس", "/source", "يا سورس", "سورسي", "تحديث السورس"]
    bad = []
    for w in words:
        photos_sent.clear()
        markups.clear()
        before = len(sent)
        await dp.feed_update(bot, msg(w, uid=USER_ID))
        got_photo = bool(photos_sent) and photos_sent[-1][0] == "DEV_BIG"
        label = markups[-1][0] if markups and markups[-1] else ""
        if not got_photo or label != "المطور حودا":
            bad.append((w, got_photo, label))
    print(f"{'PASS' if not bad else 'FAIL'}  كل أوامر المطور/السورس بترجع كارت: {bad or 'تمام'}")
    failures += 0 if not bad else 1

    # الكابشن فيه الاسم والمعرف والبايو
    photos_sent.clear()
    await dp.feed_update(bot, msg("المطور", uid=USER_ID))
    cap = photos_sent[-1][1] if photos_sent else ""
    checks = {
        "الاسم": "حودا" in cap,
        "الاسم لينك": "t.me/sw_of" in cap,
        "مفيش بايو": "for-me-0.vercel.app" not in cap and "البايو" not in cap,
        "مفيش معرف تحت الصورة": "@sw_of" not in cap.replace("\u200e", ""),
        "مفيش فاصل": "┄" not in cap and "▬" not in cap,
        "سطر واحد": len([ln for ln in cap.split("\n") if ln.strip()]) == 1,
        "عربي": "Bio" not in cap and "UserName" not in cap,
    }
    bad = [k for k, v in checks.items() if not v]
    print(f"{'PASS' if not bad else 'FAIL'}  كابشن المطور: {bad or 'تمام'}")
    failures += 0 if not bad else 1

    # الزرار بيفتح حساب المطور
    ok = bool(markups) and markups[-1] == ["المطور حودا"]
    print(f"{'PASS' if ok else 'FAIL'}  نص الزرار ثابت: المطور حودا")
    failures += 0 if ok else 1

    # الحساب مش موجود -> كارت نص بنفس الزرار
    dev_chat["ok"] = False
    photos_sent.clear()
    markups.clear()
    before = len(sent)
    await dp.feed_update(bot, msg("سورسي", uid=USER_ID))
    ok = (not photos_sent and len(sent) > before and "حودا" in sent[-1]
          and markups[-1] == ["المطور حودا"])
    print(f"{'PASS' if ok else 'FAIL'}  صورة الحساب مش متاحة -> كارت نص")
    failures += 0 if ok else 1
    dev_chat["ok"] = True

    # الأدمن بيغيّر البايو
    await dp.feed_update(bot, msg("وضع بايو https://example.com/me", uid=OWNER_ID))
    stored = "https://example.com/me" in _dc.bio()
    photos_sent.clear()
    await dp.feed_update(bot, msg("المطور", uid=USER_ID))
    ok = stored and bool(photos_sent) and "example.com/me" not in photos_sent[-1][1]
    print(f"{'PASS' if ok else 'FAIL'}  البايو بيتخزن ومش بيظهر على الكارت")
    failures += 0 if ok else 1

    # الأدمن بيغيّر الاسم
    await dp.feed_update(bot, msg("وضع اسم المطور حودا ٢", uid=OWNER_ID))
    photos_sent.clear()
    markups.clear()
    await dp.feed_update(bot, msg("المطور", uid=USER_ID))
    ok = (bool(photos_sent) and "حودا ٢" in photos_sent[-1][1]
          and markups[-1] == ["المطور حودا ٢"])
    print(f"{'PASS' if ok else 'FAIL'}  الأدمن غيّر الاسم -> الكابشن والزرار")
    failures += 0 if ok else 1

    # عضو عادي مش قادر يغيّر
    before = len(sent)
    await dp.feed_update(bot, msg("وضع بايو كلام", uid=USER_ID))
    ok = ("للإدارة" in sent[-1] or "الإدارة" in sent[-1]) and "كلام" not in _dc.bio()
    print(f"{'PASS' if ok else 'FAIL'}  عضو عادي مرفوض من تغيير البايو")
    failures += 0 if ok else 1

    # رجّع القيم الافتراضية
    _dc.set_bio(_dc.DEFAULT_BIO)
    _dc.set_name(_dc.DEFAULT_NAME)

    # ---------------- المرحلة 9ج: ردود «بوت» المتقلبة ----------------
    print("\n--- اختبار ردود بوت ---")
    db.execute("DELETE FROM counters WHERE chat_id=? AND name=?", (CHAT_ID, "rotate:bot"))
    lines = ["يارب يكون حاجه مهمه", "عاوز اي دلوقتي مني انت",
             "اسمي حودا يا اعمى", "اتفضل قول عاوز اي دلوقتي"]
    got = []
    for _ in range(4):
        before = len(sent)
        await dp.feed_update(bot, msg("بوت", uid=USER_ID))
        got.append(sent[-1] if len(sent) > before else "")
    ok = got == lines
    print(f"{'PASS' if ok else 'FAIL'}  ٤ ردود بالترتيب: {got == lines}")
    failures += 0 if ok else 1

    before = len(sent)
    await dp.feed_update(bot, msg("بوت", uid=USER_ID))
    ok = len(sent) > before and sent[-1] == lines[0]
    print(f"{'PASS' if ok else 'FAIL'}  الخامس بيرجع للأول: {sent[-1] if len(sent) > before else ''}")
    failures += 0 if ok else 1

    # العدّاد لكل مجموعة لوحده
    other = -1009999999999
    db.activate(other, "مجموعة تانية")
    db.execute("DELETE FROM counters WHERE chat_id=? AND name=?", (other, "rotate:bot"))
    other_msg = Message(
        message_id=70, date=datetime.now(),
        chat=Chat(id=other, type="supergroup", title="مجموعة تانية"),
        from_user=User(id=USER_ID, is_bot=False, first_name="محمود"), text="بوت")
    before = len(sent)
    await dp.feed_update(bot, Update(update_id=70, message=other_msg))
    ok_other = len(sent) > before and sent[-1] == lines[0]
    before = len(sent)
    await dp.feed_update(bot, msg("بوت", uid=USER_ID))
    ok_main = len(sent) > before and sent[-1] == lines[1]   # المجموعة الأولى كملت من مكانها
    ok = ok_other and ok_main
    print(f"{'PASS' if ok else 'FAIL'}  العدّاد لكل مجموعة لوحده")
    failures += 0 if ok else 1

    # تشاكي لسه بردها القديم
    before = len(sent)
    await dp.feed_update(bot, msg("تشاكي", uid=USER_ID))
    ok = len(sent) > before and "بوت الحماية" in sent[-1]
    print(f"{'PASS' if ok else 'FAIL'}  «تشاكي» ردها القديم زي ما هو")
    failures += 0 if ok else 1

    # ---------------- المرحلة 9د: بوابة الاشتراك والترحيب ----------------
    print("\n--- اختبار بوابة الاشتراك ---")
    import onboarding as _ob
    from aiogram.types import ChatMemberUpdated

    def private_msg(text: str, uid: int = USER_ID) -> Update:
        m = Message(message_id=80, date=datetime.now(),
                    chat=Chat(id=uid, type="private"),
                    from_user=User(id=uid, is_bot=False, first_name="محمود"),
                    text=text)
        return Update(update_id=80, message=m)

    def private_call(data: str, uid: int = USER_ID) -> Update:
        m = Message(message_id=81, date=datetime.now(),
                    chat=Chat(id=uid, type="private"),
                    from_user=User(id=uid, is_bot=False, first_name="محمود"),
                    text="")
        cb = CallbackQuery(id="c1", from_user=User(id=uid, is_bot=False,
                                                   first_name="محمود"),
                           chat_instance="1", data=data, message=m)
        return Update(update_id=81, callback_query=cb)

    # قناة السورس في القائمة
    markups.clear()
    markup_links.clear()
    await dp.feed_update(bot, msg("الاوامر", uid=USER_ID))
    links = [url for row in markup_links[-1:] for _, url in row if url]
    ok = "https://t.me/SourceHouda" in links
    print(f"{'PASS' if ok else 'FAIL'}  زرار «قناه السورس» على SourceHouda")
    failures += 0 if ok else 1

    # غير مشترك -> البوابة
    sub_state["value"] = False
    markups.clear()
    markup_links.clear()
    before = len(sent)
    await dp.feed_update(bot, private_msg("/start"))
    gate = sent[-1] if len(sent) > before else ""
    urls = [url for _, url in markup_links[-1]] if markup_links else []
    ok = ("يرجى الاشتراك في قناة السورس" in gate
          and "انا بوت حمايه المجموعات" not in gate
          and "https://t.me/SourceHouda" in urls
          and "تحقق" in (markups[-1] if markups else []))
    print(f"{'PASS' if ok else 'FAIL'}  غير مشترك -> رسالة الاشتراك وزرار اشترك")
    failures += 0 if ok else 1

    # زرار تحقق وهو لسه مش مشترك
    answers.clear()
    before = len(sent)
    await dp.feed_update(bot, private_call("sub:check"))
    ok = (len(sent) == before and answers and answers[-1][1]
          and "لسه مش مشترك" in answers[-1][0])
    print(f"{'PASS' if ok else 'FAIL'}  «تحقق» قبل الاشتراك -> تنبيه ومفيش ترحيب")
    failures += 0 if ok else 1

    # اشترك -> الترحيب بالزرارين
    sub_state["value"] = True
    markups.clear()
    markup_links.clear()
    before = len(sent)
    await dp.feed_update(bot, private_msg("/start"))
    welcome = sent[-1] if len(sent) > before else ""
    urls = {t: u for t, u in (markup_links[-1] if markup_links else [])}
    ok = ("مرحبا محمود انا بوت حمايه المجموعات اضفني الى مجموعتك" in welcome
          and urls.get("اضفني لمجموعتك", "").endswith("?startgroup=true")
          and urls.get("مطور السورس") == "https://t.me/sw_of")
    print(f"{'PASS' if ok else 'FAIL'}  مشترك -> الترحيب + زرار الإضافة والمطور")
    failures += 0 if ok else 1

    # زرار تحقق بعد الاشتراك (رسالة البوابة القديمة)
    answers.clear()
    before = len(sent)
    await dp.feed_update(bot, private_call("sub:check"))
    ok = (len(sent) > before and "مرحبا محمود" in sent[-1])
    print(f"{'PASS' if ok else 'FAIL'}  «تحقق» بعد الاشتراك -> الترحيب")
    failures += 0 if ok else 1

    # البوت اتضاف لمجموعة -> رسالة ارفعني أدمن
    markups.clear()
    markup_links.clear()
    before = len(sent)
    from aiogram.types import ChatMemberLeft
    joined = ChatMemberUpdated.model_construct(
        chat=Chat(id=CHAT_ID, type="supergroup", title="مجموعة الاختبار"),
        from_user=User(id=USER_ID, is_bot=False, first_name="محمود"),
        date=datetime.now(),
        old_chat_member=ChatMemberLeft.model_construct(
            user=User(id=1, is_bot=True, first_name="GuardBot"), status="left"),
        new_chat_member=ChatMemberMember.model_construct(
            user=User(id=1, is_bot=True, first_name="GuardBot"), status="member"),
    )
    await dp.feed_update(bot, Update(update_id=82, my_chat_member=joined))
    prompt = sent[-1] if len(sent) > before else ""
    ok = ("يرجى رفعي ادمن" in prompt and "تحقق" in (markups[-1] if markups else []))
    print(f"{'PASS' if ok else 'FAIL'}  إضافة البوت للمجموعة -> رسالة ارفعني أدمن")
    failures += 0 if ok else 1

    # زرار تحقق والبوت مش أدمن
    bot_admin["ok"] = False
    answers.clear()
    before = len(sent)
    await dp.feed_update(bot, private_call(f"grp:verify:{CHAT_ID}", uid=USER_ID))
    ok = (answers and answers[-1][1] and "أدمن" in answers[-1][0]
          and not any("ارسل امر تفعيل" in x for x in sent[before:]))
    print(f"{'PASS' if ok else 'FAIL'}  البوت مش أدمن -> تحقق مرفوض")
    failures += 0 if ok else 1

    # أدمن بس ناقصه صلاحية
    bot_admin["ok"] = True
    bot_admin["missing"] = ["can_delete_messages"]
    answers.clear()
    await dp.feed_update(bot, private_call(f"grp:verify:{CHAT_ID}", uid=USER_ID))
    ok = answers and answers[-1][1] and "حذف الرسائل" in answers[-1][0]
    print(f"{'PASS' if ok else 'FAIL'}  أدمن ناقص صلاحية -> بيقول الناقص")
    failures += 0 if ok else 1
    bot_admin["missing"] = []

    # أدمن بكل الصلاحيات -> رسالة التفعيل
    answers.clear()
    before = len(sent)
    await dp.feed_update(bot, private_call(f"grp:verify:{CHAT_ID}", uid=USER_ID))
    ok = any("ارسل امر تفعيل" in x for x in sent[before:])
    print(f"{'PASS' if ok else 'FAIL'}  أدمن بكل الصلاحيات -> «ارسل امر تفعيل»")
    failures += 0 if ok else 1

    # تفعيل -> رسالة المجموعة + كارت معلومات المجموعة في الخاص
    db.deactivate(CHAT_ID)
    photos_sent.clear()
    photo_chats.clear()
    before = len(sent)
    await dp.feed_update(bot, msg("تفعيل", uid=USER_ID))
    group_msgs = [x for x in sent[before:] if "تم التفعيل" in x]
    group_msg = group_msgs[0] if group_msgs else ""
    card = photos_sent[-1] if photos_sent else ("", "")
    ok = (db.is_active(CHAT_ID) and "تم التفعيل" in group_msg
          and card[0] == "GROUP_BIG" and USER_ID in photo_chats
          and "مجموعة الاختبار" in card[1] and "وصف المجموعة" in card[1]
          and "42" in card[1])
    print(f"{'PASS' if ok else 'FAIL'}  التفعيل -> رسالة + كارت معلومات في الخاص")
    failures += 0 if ok else 1

    # ---------------- المرحلة 11: لوحة تحكم المطور ----------------
    print("\n--- اختبار لوحة المطور ---")
    import devpanel as _dp

    db.activate(CHAT_ID, "مجموعة الاختبار")
    db.save_user(OWNER_ID, "المطور", "owner_x")
    db.save_user(777, "عضو", "")
    db.save_user(888, "سامر", "samer_x")
    db.save_user(4242, "سارة", "sara_x")
    _dp.set_dev_mode(False)
    _dp.clear_pending(OWNER_ID)

    def peer_from(uid: int) -> Message:
        return Message(message_id=9, date=datetime.now(),
                       chat=Chat(id=CHAT_ID, type="supergroup"),
                       from_user=User(id=uid, is_bot=False, first_name=f"عضو{uid}"),
                       text="اهلا")

    def last_since(mark: int) -> str:
        return sent[-1] if len(sent) > mark else ""

    # /admin للمالك: إحصائيات + خمس أزرار
    markups.clear()
    before = len(sent)
    await dp.feed_update(bot, private_msg("/admin", uid=OWNER_ID))
    panel = last_since(before)
    buttons = markups[-1] if markups else []
    def _has(word: str) -> bool:
        return any(word in b for b in buttons)

    ok = ("عدد مستخدمين البوت" in panel and "عدد المجموعات" in panel
          and "عدد المحظورين" in panel and "SourceHouda" in panel
          and len(buttons) == 6
          and _has("اذاعه") and _has("المجموعات") and _has("حظر مستخدم")
          and _has("الاشتراك الاجباري")
          and _has("وضع التطوير") and _has("مطورين السورس"))
    print(f"{'PASS' if ok else 'FAIL'}  /admin للمالك -> الإحصائيات والستة أزرار")
    failures += 0 if ok else 1

    # غير المالك: رفض
    before = len(sent)
    await dp.feed_update(bot, private_msg("/admin", uid=USER_ID))
    ok = "لمالك البوت" in last_since(before)
    print(f"{'PASS' if ok else 'FAIL'}  /admin لغير المالك -> رفض")
    failures += 0 if ok else 1

    # أزرار الإذاعة: عاديه/بالتثبيت ثم خاص/مجموعات
    await dp.feed_update(bot, private_call("d:bc", uid=OWNER_ID))
    kinds = markups[-1] if markups else []
    await dp.feed_update(bot, private_call("d:bc:normal", uid=OWNER_ID))
    auds = markups[-1] if markups else []
    ok = ("اذاعه عاديه" in kinds and "اذاعه بالتثبيت" in kinds
          and any("اذاعه للمستخدمين في الخاص" in b for b in auds)
          and any("اذاعه في المجموعات" in b for b in auds))
    print(f"{'PASS' if ok else 'FAIL'}  الإذاعة -> النوع ثم الوجهة")
    failures += 0 if ok else 1

    # إذاعة للمستخدمين في الخاص + تقرير العدد + مثال الرسالة
    await dp.feed_update(bot, private_call("d:bc:a:normal:private", uid=OWNER_ID))
    copied.clear()
    before = len(sent)
    await dp.feed_update(bot, private_msg("رسالة الإذاعة", uid=OWNER_ID))
    targets = {to for to, _frm, _mid in copied}
    report = next((x for x in sent[before:] if "وصلت" in x), "")
    ok = ({USER_ID, 777, 888} <= targets and "وصلت" in report
          and "فشلت" in report and copied[-1][0] == OWNER_ID)
    print(f"{'PASS' if ok else 'FAIL'}  إذاعة للخاص -> وصلت للكل والتقرير والمثال")
    failures += 0 if ok else 1

    # إذاعة للمجموعات بالتثبيت
    await dp.feed_update(bot, private_call("d:bc", uid=OWNER_ID))
    await dp.feed_update(bot, private_call("d:bc:pin", uid=OWNER_ID))
    await dp.feed_update(bot, private_call("d:bc:a:pin:groups", uid=OWNER_ID))
    copied.clear()
    pinned.clear()
    before = len(sent)
    await dp.feed_update(bot, private_msg("إذاعة للمجموعات", uid=OWNER_ID))
    report = next((x for x in sent[before:] if "وصلت" in x), "")
    ok = (any(to == CHAT_ID for to, _f, _m in copied) and CHAT_ID in pinned
          and "بالتثبيت" in report)
    print(f"{'PASS' if ok else 'FAIL'}  إذاعة للمجموعات بالتثبيت -> اتبعتت واتثبتت")
    failures += 0 if ok else 1

    # المجموعات: قايمة أزرار
    markups.clear()
    await dp.feed_update(bot, private_call("d:gr", uid=OWNER_ID))
    ok = any("مجموعة الاختبار" in b for b in (markups[-1] if markups else []))
    print(f"{'PASS' if ok else 'FAIL'}  المجموعات -> قايمة أزرار بأسماء المجموعات")
    failures += 0 if ok else 1

    # معلومات المجموعة: صورة + اسم + ايدي + رابط + أعضاء + زرارين
    markups.clear()
    photos_sent.clear()
    await dp.feed_update(bot, private_call(f"d:gr:{CHAT_ID}", uid=OWNER_ID))
    cap = photos_sent[-1][1] if photos_sent else ""
    buttons = markups[-1] if markups else []
    ok = (bool(photos_sent) and photos_sent[-1][0] == "GROUP_BIG"
          and "مجموعة الاختبار" in cap and str(CHAT_ID) in cap
          and "t.me/+testlink" in cap and "42" in cap
          and any("حظر المجموعة" in b for b in buttons)
          and any("خروج من المجموعة" in b for b in buttons))
    print(f"{'PASS' if ok else 'FAIL'}  معلومات المجموعة -> صورة واسم وايدي ورابط وزرارين")
    failures += 0 if ok else 1

    # حظر المجموعة: البوت مابيردش، وفك الحظر بيرجع
    await dp.feed_update(bot, private_call(f"d:gb:{CHAT_ID}", uid=OWNER_ID))
    banned_group = _dp.group_banned(CHAT_ID)
    before = len(sent)
    await dp.feed_update(bot, msg("الاوامر"))
    silent = len(sent) == before
    await dp.feed_update(bot, private_call(f"d:gb:{CHAT_ID}", uid=OWNER_ID))
    before = len(sent)
    await dp.feed_update(bot, msg("الاوامر"))
    ok = banned_group and silent and not _dp.group_banned(CHAT_ID) and len(sent) > before
    print(f"{'PASS' if ok else 'FAIL'}  حظر المجموعة -> ساكت، وفك الحظر بيرجع يرد")
    failures += 0 if ok else 1

    # حظر مستخدم بالايدي
    markups.clear()
    await dp.feed_update(bot, private_call("d:ban", uid=OWNER_ID))
    ban_buttons = markups[-1] if markups else []
    await dp.feed_update(bot, private_call("d:ban:new", uid=OWNER_ID))
    banned_in.clear()
    await dp.feed_update(bot, private_msg("777", uid=OWNER_ID))
    before = len(sent)
    await dp.feed_update(bot, msg("الاوامر", uid=777))
    ok = (any("المستخدمين المحظورين" in b for b in ban_buttons)
          and any("حظر مستخدم" in b for b in ban_buttons)
          and 777 in _dp.banned_users()
          and any(u == 777 for _c, u in banned_in)
          and len(sent) == before)
    print(f"{'PASS' if ok else 'FAIL'}  حظر بالايدي -> اتحظر واتكتم والبوت تجاهله")
    failures += 0 if ok else 1

    # قايمة المحظورين + رفع العقوبة
    markups.clear()
    await dp.feed_update(bot, private_call("d:ban:list", uid=OWNER_ID))
    listed = markups[-1] if markups else []
    await dp.feed_update(bot, private_call("d:ban:u:777", uid=OWNER_ID))
    detail = markups[-1] if markups else []
    await dp.feed_update(bot, private_call("d:ban:un:777", uid=OWNER_ID))
    before = len(sent)
    await dp.feed_update(bot, msg("الاوامر", uid=777))
    ok = (any("777" in b for b in listed)
          and any("رفع العقوبه عنه" in b for b in detail)
          and 777 not in _dp.banned_users() and len(sent) > before)
    print(f"{'PASS' if ok else 'FAIL'}  المحظورين -> قايمة ورفع العقوبة بيرجّعه")
    failures += 0 if ok else 1

    # حظر باليوزر
    await dp.feed_update(bot, private_call("d:ban:new", uid=OWNER_ID))
    await dp.feed_update(bot, private_msg("@samer_x", uid=OWNER_ID))
    ok = 888 in _dp.banned_users()
    print(f"{'PASS' if ok else 'FAIL'}  حظر باليوزر @samer_x -> اتحدد واتحظر")
    failures += 0 if ok else 1
    await dp.feed_update(bot, private_call("d:ban:un:888", uid=OWNER_ID))

    # وضع التطوير
    markups.clear()
    await dp.feed_update(bot, private_call("d:dev", uid=OWNER_ID))
    dev_buttons = markups[-1] if markups else []
    await dp.feed_update(bot, private_call("d:dev:on", uid=OWNER_ID))
    markup_links.clear()
    before = len(sent)
    await dp.feed_update(bot, msg("الاوامر", uid=USER_ID))
    dev_msg = last_since(before)
    urls = [u for row in markup_links[-1:] for _t, u in row if u]
    before2 = len(sent)
    await dp.feed_update(bot, private_msg("/admin", uid=OWNER_ID))
    owner_ok = "عدد مستخدمين البوت" in last_since(before2)
    await dp.feed_update(bot, private_call("d:dev:off", uid=OWNER_ID))
    before3 = len(sent)
    await dp.feed_update(bot, msg("الاوامر", uid=USER_ID))
    ok = (any("تفعيل وضع التطوير" in b for b in dev_buttons)
          and any("تعطيل وضع التطوير" in b for b in dev_buttons)
          and "وضع التطوير" in dev_msg and "https://t.me/SourceHouda" in urls
          and owner_ok and not _dp.dev_mode() and len(sent) > before3)
    print(f"{'PASS' if ok else 'FAIL'}  وضع التطوير -> بيحجب الناس والمطور لسه شغال")
    failures += 0 if ok else 1

    # مطورين السورس من اللوحة
    markups.clear()
    await dp.feed_update(bot, private_call("d:sdev", uid=OWNER_ID))
    sdev_buttons = markups[-1] if markups else []
    await dp.feed_update(bot, private_call("d:sdev:add", uid=OWNER_ID))
    await dp.feed_update(bot, private_msg("777", uid=OWNER_ID))
    ok = (any("رفع مطور سورس" in b for b in sdev_buttons)
          and any("تنزيل مطور سورس" in b for b in sdev_buttons)
          and 777 in _dp.source_devs())
    print(f"{'PASS' if ok else 'FAIL'}  مطورين السورس -> رفع من اللوحة")
    failures += 0 if ok else 1

    # رفع مطور سورس باليوزر وبالرد + الرد الحرفي
    before = len(sent)
    await dp.feed_update(bot, msg("رفع مطور سورس @samer_x", uid=OWNER_ID))
    by_user = last_since(before)
    before = len(sent)
    await dp.feed_update(bot, msg("رفع مطور سورس", reply_to=peer_from(4242), uid=OWNER_ID))
    by_reply = last_since(before)
    ok = (by_user.strip() == "تم رفعته مطور سورس @samer_x"
          and by_reply.strip() == "تم رفعته مطور سورس @sara_x"
          and 888 in _dp.source_devs() and 4242 in _dp.source_devs())
    print(f"{'PASS' if ok else 'FAIL'}  «رفع مطور سورس» باليوزر وبالرد -> الرد الحرفي")
    failures += 0 if ok else 1

    # قايمة مرقمة
    before = len(sent)
    await dp.feed_update(bot, msg("مطورين السورس", uid=USER_ID))
    listing = last_since(before)
    ok = "1." in listing and "2." in listing and "@samer_x" in listing
    print(f"{'PASS' if ok else 'FAIL'}  «مطورين السورس» -> قايمة مرقمة")
    failures += 0 if ok else 1

    # تنزيل مطور سورس بالأمر
    before = len(sent)
    await dp.feed_update(bot, msg("تنزيل مطور سورس 4242", uid=OWNER_ID))
    ok = ("تم تنزيله من مطورين السورس @sara_x" in last_since(before)
          and 4242 not in _dp.source_devs())
    print(f"{'PASS' if ok else 'FAIL'}  «تنزيل مطور سورس» بالايدي")
    failures += 0 if ok else 1

    # حماية مطور السورس: كتم/حظر/طرد
    before = len(sent)
    await dp.feed_update(bot, msg("كتم", reply_to=peer_from(777), uid=OWNER_ID))
    mute_msg = last_since(before)
    before = len(sent)
    await dp.feed_update(bot, msg("حظر", reply_to=peer_from(777), uid=OWNER_ID))
    ban_msg = last_since(before)
    before = len(sent)
    await dp.feed_update(bot, msg("طرد", reply_to=peer_from(777), uid=OWNER_ID))
    kick_msg = last_since(before)
    ok = ("لا يمكنك كتم مطور السورس" in mute_msg
          and "لا يمكنك حظر مطور السورس" in ban_msg
          and "لا يمكنك طرد مطور السورس" in kick_msg)
    print(f"{'PASS' if ok else 'FAIL'}  حماية مطور السورس -> كتم وحظر وطرد مرفوضين")
    failures += 0 if ok else 1

    # مطور سورس ميقدرش يعاقب مطور سورس
    before = len(sent)
    await dp.feed_update(bot, msg("كتم", reply_to=peer_from(777), uid=888))
    ok = "عفوا لا يمكنك كتم او طرد مستخدم من نفس رتبتك" in last_since(before)
    print(f"{'PASS' if ok else 'FAIL'}  مطور سورس ضد مطور سورس -> مرفوض")
    failures += 0 if ok else 1

    # خروج من المجموعة بتأكيد
    markups.clear()
    await dp.feed_update(bot, private_call(f"d:gl:{CHAT_ID}", uid=OWNER_ID))
    confirm = markups[-1] if markups else []
    left.clear()
    await dp.feed_update(bot, private_call(f"d:glc:{CHAT_ID}", uid=OWNER_ID))
    ok = any("أيوه اخرج" in b for b in confirm) and CHAT_ID in left
    print(f"{'PASS' if ok else 'FAIL'}  خروج من المجموعة -> تأكيد وبعدين خروج")
    failures += 0 if ok else 1
    db.activate(CHAT_ID, "مجموعة الاختبار")
    _dp.remove_source_dev(777)
    _dp.remove_source_dev(888)
    _dp.remove_user_ban(777)
    _dp.remove_user_ban(888)
    _dp.clear_pending(OWNER_ID)

    # ---------------- المرحلة 12: الاشتراك الإجباري ----------------
    print("\n--- اختبار الاشتراك الاجباري ---")
    import forcesub as _fs
    import cache as _cache2

    _fs.clear("groups")
    _fs.clear("bot")
    _cache2.clear()

    def channel_titles() -> list[str]:
        return [i["title"] for i in _fs.load("groups")] + \
               [i["title"] for i in _fs.load("bot")]

    # زرار الاشتراك الاجباري في اللوحة + النوعين
    markups.clear()
    await dp.feed_update(bot, private_call("d:sub", uid=OWNER_ID))
    sub_buttons = markups[-1] if markups else []
    ok = (any("كل المجموعات" in b for b in sub_buttons)
          and any("في البوت" in b for b in sub_buttons))
    print(f"{'PASS' if ok else 'FAIL'}  /admin -> الاشتراك الاجباري -> النوعين")
    failures += 0 if ok else 1

    # تخزين قناة لكل المجموعات باليوزر
    await dp.feed_update(bot, private_call("d:sub:groups", uid=OWNER_ID))
    before = len(sent)
    await dp.feed_update(bot, private_msg("@SourceHouda", uid=OWNER_ID))
    added = last_since(before)
    ok = (_fs.handles("groups") == ["@SourceHouda"] and "اتضافت" in added
          and "كل المجموعات" in added)
    print(f"{'PASS' if ok else 'FAIL'}  تخزين قناة الاشتراك باليوزر")
    failures += 0 if ok else 1

    # تخزين قناة بالايدي
    await dp.feed_update(bot, private_call("d:sub:groups", uid=OWNER_ID))
    await dp.feed_update(bot, private_msg("-1009999", uid=OWNER_ID))
    ok = _fs.handles("groups") == ["@SourceHouda", "-1009999"]
    print(f"{'PASS' if ok else 'FAIL'}  تخزين قناة الاشتراك بالايدي")
    failures += 0 if ok else 1

    # بوابة المجموعات: مسح الرسالة + تنبيه فيه منشن وزرار القناة
    _fs.clear("groups")
    _fs.add("groups", "@SourceHouda", "قناة السورس", "https://t.me/SourceHouda")
    _cache2.clear()
    sub_state["value"] = False
    deleted.clear()
    markups.clear()
    markup_links.clear()
    before = len(sent)
    await dp.feed_update(bot, msg("الاوامر"))
    warn = last_since(before)
    urls = [u for row in markup_links[-1:] for _t, u in row if u]
    ok = (bool(deleted) and "يجب عليك الاشتراك في قناة السورس اولا" in warn
          and "tg://user?id=555" in warn
          and "https://t.me/SourceHouda" in urls
          and any("قناة السورس" in b for b in (markups[-1] if markups else []))
          and "الاوامر" not in warn)
    print(f"{'PASS' if ok else 'FAIL'}  مجموعة: رسالة غير مشترك بتتمسح ويتنبّه بمنشن")
    failures += 0 if ok else 1

    # لسه مش مشترك -> بيتكرر كل رسالة
    deleted.clear()
    before = len(sent)
    await dp.feed_update(bot, msg("الاوامر"))
    ok = bool(deleted) and "يجب عليك الاشتراك" in last_since(before)
    print(f"{'PASS' if ok else 'FAIL'}  لسه مش مشترك -> التنبيه بيتكرر")
    failures += 0 if ok else 1

    # زرار تحقق في المجموعة لسه مش مشترك
    answers.clear()
    await dp.feed_update(bot, private_call(f"gsub:check:{CHAT_ID}", uid=USER_ID))
    ok = bool(answers) and answers[-1][1] and "لسه مش مشترك" in answers[-1][0]
    print(f"{'PASS' if ok else 'FAIL'}  «تحقق» في المجموعة قبل الاشتراك -> تنبيه")
    failures += 0 if ok else 1

    # اشترك -> الرسايل تعدي عادي
    sub_state["value"] = True
    _fs.forget(USER_ID)
    _cache2.clear()
    deleted.clear()
    before = len(sent)
    await dp.feed_update(bot, msg("الاوامر"))
    ok = not deleted and "الاوامر" not in last_since(before) and len(sent) > before
    print(f"{'PASS' if ok else 'FAIL'}  بعد الاشتراك -> الرسالة عدت والبوت رد")
    failures += 0 if ok else 1

    # بوابة البوت في الخاص: قناة واحدة + تحقق
    _fs.clear("bot")
    _fs.add("bot", "@SourceHouda", "قناة السورس", "https://t.me/SourceHouda")
    _cache2.clear()
    sub_state["value"] = False
    markups.clear()
    markup_links.clear()
    before = len(sent)
    await dp.feed_update(bot, private_msg("/start"))
    gate = last_since(before)
    gate_buttons = markups[-1] if markups else []
    ok = ("يرجى الاشتراك في قناة السورس اولا لاستخدام البوت" in gate
          and any("قناة السورس" in b for b in gate_buttons)
          and gate_buttons[-1] == "تحقق"
          and "انا بوت حمايه المجموعات" not in gate)
    print(f"{'PASS' if ok else 'FAIL'}  بوابة الخاص بقناة واحدة -> رسالة وزرار وتحقق")
    failures += 0 if ok else 1

    # قناتين -> زرارين تحت بعض + تحقق في الآخر
    _fs.add("bot", "-1009999", "مجموعة الاختبار", "https://t.me/+testlink")
    sub_extra["value"] = False
    _cache2.clear()
    markups.clear()
    before = len(sent)
    await dp.feed_update(bot, private_msg("/start"))
    gate_buttons = markups[-1] if markups else []
    ok = (len(gate_buttons) == 3 and gate_buttons[-1] == "تحقق"
          and any("قناة السورس" in b for b in gate_buttons)
          and any("مجموعة الاختبار" in b for b in gate_buttons))
    print(f"{'PASS' if ok else 'FAIL'}  بوابة الخاص بقناتين -> زرارين تحت بعض وتحقق")
    failures += 0 if ok else 1

    # تحقق بعد الاشتراك -> ترحيب
    sub_state["value"] = True
    sub_extra["value"] = True
    _fs.forget(USER_ID)
    _cache2.clear()
    before = len(sent)
    await dp.feed_update(bot, private_call("sub:check", uid=USER_ID))
    ok = "انا بوت حمايه المجموعات" in last_since(before)
    print(f"{'PASS' if ok else 'FAIL'}  «تحقق» بعد الاشتراك -> الترحيب")
    failures += 0 if ok else 1

    # أمر المجموعة: اشتراك اجباري + تراجع
    _fs.clear("groups")
    markups.clear()
    before = len(sent)
    await dp.feed_update(bot, msg("اشتراك اجباري", uid=OWNER_ID))
    ask = last_since(before)
    ask_buttons = markups[-1] if markups else []
    ok = ("ارسل قناة الاشتراك الاجباري" in ask
          and any("تراجع" in b for b in ask_buttons))
    print(f"{'PASS' if ok else 'FAIL'}  «اشتراك اجباري» -> يطلب القناة وزرار تراجع")
    failures += 0 if ok else 1

    # تراجع من حد تاني -> الأمر ليس لك
    answers.clear()
    await dp.feed_update(bot, private_call(f"subcancel:{CHAT_ID}:{OWNER_ID}", uid=USER_ID))
    ok = answers and answers[-1][1] and "الامر ليس لك" in answers[-1][0]
    print(f"{'PASS' if ok else 'FAIL'}  «تراجع» من حد تاني -> الامر ليس لك")
    failures += 0 if ok else 1

    # تراجع من صاحب الأمر -> يتلغي
    answers.clear()
    before = len(sent)
    await dp.feed_update(bot, private_call(f"subcancel:{CHAT_ID}:{OWNER_ID}", uid=OWNER_ID))
    ok = "تم التراجع" in last_since(before) and not _fs.handles("groups")
    print(f"{'PASS' if ok else 'FAIL'}  «تراجع» من صاحب الأمر -> اتلغى")
    failures += 0 if ok else 1

    # إضافة القناة بعد الأمر -> «تم اضافة اشتراك اجباري»
    before = len(sent)
    await dp.feed_update(bot, msg("اضف اشتراك اجباري", uid=OWNER_ID))
    asked = "ارسل قناة الاشتراك الاجباري" in last_since(before)
    before = len(sent)
    await dp.feed_update(bot, msg("@SourceHouda", uid=OWNER_ID))
    ok = (asked and last_since(before).strip() == "تم اضافة اشتراك اجباري"
          and _fs.handles("groups") == ["@SourceHouda"])
    print(f"{'PASS' if ok else 'FAIL'}  «اضف اشتراك اجباري» + القناة -> تم الاضافة")
    failures += 0 if ok else 1

    # ازالة الاشتراك الاجباري: الإداري يمسح الكل
    _fs.add("groups", "-1009999", "مجموعة الاختبار", "https://t.me/+testlink")
    before = len(sent)
    await dp.feed_update(bot, msg("ازاله اشتراك اجباري", uid=OWNER_ID))
    cleared = last_since(before)
    ok = (not _fs.handles("groups") and "ازالة الاشتراك الاجباري" in cleared
          and "2" in cleared)
    print(f"{'PASS' if ok else 'FAIL'}  «ازاله اشتراك اجباري» -> مسح الكل وعددهم")
    failures += 0 if ok else 1

    # عضو عادي مينفعش يمسح
    _fs.add("groups", "@SourceHouda", "قناة السورس", "https://t.me/SourceHouda")
    before = len(sent)
    await dp.feed_update(bot, msg("مسح اشتراك اجباري", uid=USER_ID))
    denied = last_since(before)
    ok = bool(_fs.handles("groups")) and "للإدارة بس" in denied
    print(f"{'PASS' if ok else 'FAIL'}  «ازاله اشتراك اجباري» لعضو عادي -> مرفوض")
    failures += 0 if ok else 1
    _fs.clear("groups")

    # مش لاقي القناة
    await dp.feed_update(bot, msg("اشتراك اجباري", uid=OWNER_ID))
    before = len(sent)
    await dp.feed_update(bot, msg("@nope_channel", uid=OWNER_ID))
    ok = "مش لاقي القناة" in last_since(before)
    print(f"{'PASS' if ok else 'FAIL'}  قناة مش موجودة -> رسالة واضحة")
    failures += 0 if ok else 1

    # تنظيف
    _fs.clear("groups")
    _fs.clear("bot")
    _cache2.clear()
    sub_state["value"] = True
    sub_extra["value"] = True
    db.activate(CHAT_ID, "مجموعة الاختبار")

    # ---------------- المرحلة 13: زرار الرجوع في كل شاشة ----------------
    print("\n--- اختبار زرار الرجوع في كل شاشة ---")
    db.save_user(777, "عضو", "")
    if 777 not in _dp.banned_users():
        _dp.add_user_ban(777)
    if 777 not in _dp.source_devs():
        _dp.add_source_dev(777)

    async def open_screen(data: str):
        markups.clear()
        markup_data.clear()
        before = len(sent)
        await dp.feed_update(bot, private_call(data, uid=OWNER_ID))
        labels = markups[-1] if markups else []
        datas = markup_data[-1] if markup_data else []
        return labels, datas, last_since(before)

    def back_target(labels: list[str], datas: list[str]) -> str | None:
        for label, data in zip(labels, datas):
            if "رجوع" in label:
                return data
        return None

    # (الشاشة, بياناتها, علامة الشاشة الأب)
    screens = [
        ("اذاعه", "d:bc", "لوحة تحكم المطور"),
        ("نوع الإذاعة", "d:bc:normal", "اختار نوع الإذاعة"),
        ("وجهة الإذاعة", "d:bc:a:normal:private", "اختار نوع الإذاعة"),
        ("المجموعات", "d:gr", "لوحة تحكم المطور"),
        ("معلومات مجموعة", f"d:gr:{CHAT_ID}", "اختار مجموعة"),
        ("تأكيد الخروج", f"d:gl:{CHAT_ID}", "مجموعة الاختبار"),
        ("حظر مستخدم", "d:ban", "لوحة تحكم المطور"),
        ("قايمة المحظورين", "d:ban:list", "حظر مستخدم"),
        ("حظر مستخدم (طلب الايدي)", "d:ban:new", "حظر مستخدم"),
        ("مستخدم محظور", "d:ban:u:777", "المحظورين"),
        ("وضع التطوير", "d:dev", "لوحة تحكم المطور"),
        ("مطورين السورس", "d:sdev", "لوحة تحكم المطور"),
        ("رفع مطور سورس (طلب اليوزر)", "d:sdev:add", "مطورين السورس"),
        ("تنزيل مطور سورس (القايمة)", "d:sdev:del", "مطورين السورس"),
        ("الاشتراك الاجباري", "d:sub", "لوحة تحكم المطور"),
        ("الاشتراك الاجباري (النوع)", "d:sub:groups", "الاشتراك الاجباري"),
    ]

    dead = []
    for name, data, parent_mark in screens:
        labels, datas, _text = await open_screen(data)
        target = back_target(labels, datas)
        if target is None:
            dead.append((name, "مفيش زرار رجوع"))
            continue
        _labels2, _datas2, parent_text = await open_screen(target)
        if parent_mark not in parent_text:
            dead.append((name, f"الرجوع راح لـ {target} ومجابش «{parent_mark}»"))

    ok = not dead
    print(f"{'PASS' if ok else 'FAIL'}  كل شاشة فيها زرار رجوع بيرجع مستوى واحد"
          f"({len(screens)} شاشة){'' if ok else ' — ' + str(dead[:3])}")
    failures += 0 if ok else 1

    # الرجوع من قسم بيرجع للوحة نفسها
    labels, datas, _t = await open_screen("d:sub")
    target = back_target(labels, datas)
    _l, _d, home_text = await open_screen(target)
    ok = "لوحة تحكم المطور" in home_text and "مطورين السورس" in home_text
    print(f"{'PASS' if ok else 'FAIL'}  «رجوع» من قسم بيرجع للوحة /admin")
    failures += 0 if ok else 1

    # تنظيف
    _dp.clear_pending(OWNER_ID)
    _dp.remove_user_ban(777)
    _dp.remove_source_dev(777)

    # ---------------- المرحلة 10: التخزين (Postgres / SQLite) ----------------
    print("\n--- اختبار التخزين ---")

    # كل استعلامات البوت صالحة لـ Postgres (بدون سيرفر: تحليل نحوي)
    uniq = sorted(set(recorder.sqls))
    ok = len(uniq) > 40
    print(f"{'PASS' if ok else 'FAIL'}  استعلامات اتسجلت من التشغيل الفعلي: {len(uniq)}")
    failures += 0 if ok else 1

    try:
        import pglast

        bad = []
        for sql in uniq:
            try:
                # %s مكان الباراميتر، بنحط NULL عشان نحلل الصيغة نفسها
                pglast.parse_sql(db.to_pg(sql).replace("%s", "NULL"))
            except Exception as exc:  # noqa: BLE001
                bad.append((sql[:70], str(exc)[:60]))
        ok = not bad
        print(f"{'PASS' if ok else 'FAIL'}  كل الاستعلامات تنفع Postgres: {bad[:2] if bad else 'تمام'}")
    except ImportError:
        ok = "?" not in db.to_pg(uniq[0]) if uniq else False
        print(f"{'PASS' if ok else 'FAIL'}  تحويل الاستعلامات لـ %s (pglast مش متسطبة)")
    failures += 0 if ok else 1

    # ---------------- المرحلة 8ج: الحظر والكتم (نداءات البوت مباشرة) ----------
    print("\n--- اختبار الحظر والكتم ---")
    # تنظيف أي خطوة معلّقة من الاختبارات اللي فاتت (اشتراك اجباري / اسم بديل)
    import forcesub_cmds as _fsc
    import aliasflow as _af2
    _fsc.PENDING.clear()
    _af2.clear(CHAT_ID, OWNER_ID)
    target_msg = Message(message_id=77, date=datetime.now(),
                         chat=Chat(id=CHAT_ID, type="supergroup"),
                         from_user=User(id=4242, is_bot=False, first_name="سارة"),
                         text="رسالة مخالفة")

    def clear_mod() -> None:
        banned_in.clear()
        deleted.clear()
        restricted.clear()
        sent.clear()

    clear_mod()
    await dp.feed_update(bot, msg("حظر", reply_to=target_msg, uid=OWNER_ID))
    ok = (CHAT_ID, 4242) in banned_in and any("تم حظر" in x for x in sent)
    print(f"{'PASS' if ok else 'FAIL'}  الحظر بينادي ban_chat_member صح: {banned_in}")
    failures += 0 if ok else 1

    # الكتم: قايمة المكتومين بس — من غير أي تقييد صلاحيات
    clear_mod()
    db.remove_from_list(CHAT_ID, 4242, "muted")
    await dp.feed_update(bot, msg("كتم", reply_to=target_msg, uid=OWNER_ID))
    ok = (db.is_muted(CHAT_ID, 4242) and 77 in deleted
          and not restricted and any("تم كتم" in x for x in sent))
    print(f"{'PASS' if ok else 'FAIL'}  الكتم: قايمة المكتومين + مسح رسالته، من غير تقييد")
    failures += 0 if ok else 1

    # كل رسالة من المكتوم بتتحذف فورًا قبل أي حاجة
    clear_mod()
    before = len(sent)
    await dp.feed_update(bot, msg("رسالة من مكتوم", uid=4242))
    ok = deleted == [10] and len(sent) == before
    print(f"{'PASS' if ok else 'FAIL'}  رسالة المكتوم اتحذفت قبل أي رد: {deleted}")
    failures += 0 if ok else 1

    # قايمة المكتومين فيها العضو
    before = len(sent)
    await dp.feed_update(bot, msg("المكتومين", uid=OWNER_ID))
    ok = any("4242" in x for x in sent[before:])
    print(f"{'PASS' if ok else 'FAIL'}  قايمة المكتومين فيها العضو")
    failures += 0 if ok else 1

    # فك الكتم: يخرج من القايمة ورسالته مش بتتحذف تاني
    clear_mod()
    await dp.feed_update(bot, msg("الغاء الكتم", reply_to=target_msg, uid=OWNER_ID))
    ok = (not db.is_muted(CHAT_ID, 4242) and not restricted
          and any("فك الكتم" in x for x in sent))
    print(f"{'PASS' if ok else 'FAIL'}  فك الكتم بيشيله من القايمة")
    failures += 0 if ok else 1

    clear_mod()
    await dp.feed_update(bot, msg("رسالة بعد فك الكتم", uid=4242))
    ok = not deleted
    print(f"{'PASS' if ok else 'FAIL'}  بعد فك الكتم رسالته مش بتتحذف")
    failures += 0 if ok else 1

    # كتم لمدة: بيخرج من القايمة لوحده بعد المدة
    db.add_mute(CHAT_ID, 4242, 5)
    ok = db.is_muted(CHAT_ID, 4242)
    print(f"{'PASS' if ok else 'FAIL'}  كتم لمدة -> العضو في القايمة")
    failures += 0 if ok else 1
    db.execute("UPDATE lists SET reason='mute:1' WHERE chat_id=? AND user_id=? "
               "AND kind='muted'", (CHAT_ID, 4242))
    ok = (not db.is_muted(CHAT_ID, 4242)
          and not db.in_list(CHAT_ID, 4242, "muted"))
    print(f"{'PASS' if ok else 'FAIL'}  الكتم المنتهي بيتشال لوحده")
    failures += 0 if ok else 1

    # مسح المكتومين: القايمة بتفضى والحذف بيتوقف
    db.add_mute(CHAT_ID, 4242)
    clear_mod()
    await dp.feed_update(bot, msg("مسح المكتومين", uid=OWNER_ID))
    ok = (not db.in_list(CHAT_ID, 4242, "muted") and not db.get_list(CHAT_ID, "muted"))
    print(f"{'PASS' if ok else 'FAIL'}  مسح المكتومين فضّى القايمة")
    failures += 0 if ok else 1

    clear_mod()
    await dp.feed_update(bot, msg("رسالة بعد المسح", uid=4242))
    ok = not deleted
    print(f"{'PASS' if ok else 'FAIL'}  بعد مسح القايمة الحذف اتوقف")
    failures += 0 if ok else 1

    # التقييد: أمر منفصل، بيقفل الصلاحيات في تيليجرام
    clear_mod()
    db.remove_from_list(CHAT_ID, 4242, "restricted")
    await dp.feed_update(bot, msg("تقييد", reply_to=target_msg, uid=OWNER_ID))
    ok = (bool(restricted) and restricted[-1] == (4242, False)
          and not db.is_muted(CHAT_ID, 4242)
          and any("تم تقييد" in x for x in sent))
    print(f"{'PASS' if ok else 'FAIL'}  التقييد: restrict_chat_member، من غير كتم")
    failures += 0 if ok else 1

    clear_mod()
    await dp.feed_update(bot, msg("فك التقييد", reply_to=target_msg, uid=OWNER_ID))
    ok = (bool(restricted) and restricted[-1][1] is True
          and any("فك التقييد" in x for x in sent))
    print(f"{'PASS' if ok else 'FAIL'}  فك التقييد بيرجع الصلاحيات")
    failures += 0 if ok else 1

    clear_mod()
    await dp.feed_update(bot, msg("تقييد لمدة 30", reply_to=target_msg, uid=OWNER_ID))
    ok = (bool(restricted) and restricted[-1] == (4242, False)
          and db.in_list(CHAT_ID, 4242, "restricted"))
    print(f"{'PASS' if ok else 'FAIL'}  تقييد لمدة -> تقييد بوقت")
    failures += 0 if ok else 1

    # تنظيف
    db.remove_from_list(CHAT_ID, 4242, "muted")
    db.remove_from_list(CHAT_ID, 4242, "restricted")

    clear_mod()
    await dp.feed_update(bot, msg("طرد", reply_to=target_msg, uid=OWNER_ID))
    ok = (CHAT_ID, 4242) in banned_in and any("تم طرد" in x for x in sent)
    print(f"{'PASS' if ok else 'FAIL'}  الطرد = حظر + فك حظر")
    failures += 0 if ok else 1

    clear_mod()
    await dp.feed_update(bot, msg("الغاء الحظر", reply_to=target_msg, uid=OWNER_ID))
    ok = any("فك الحظر" in x for x in sent)
    print(f"{'PASS' if ok else 'FAIL'}  فك الحظر شغال")
    failures += 0 if ok else 1

    # فشل من تيليجرام -> نص تيليجرام الحقيقي مش رسالة عامة
    ban_fail["value"] = True
    clear_mod()
    await dp.feed_update(bot, msg("حظر", reply_to=target_msg, uid=OWNER_ID))
    ok = any("not enough rights" in x for x in sent)
    print(f"{'PASS' if ok else 'FAIL'}  فشل الحظر -> نص تيليجرام الحقيقي")
    failures += 0 if ok else 1
    ban_fail["value"] = False

    # مفيش أي نداء على دوال مش موجودة في Chat (سبب خطأ ban_member)
    from aiogram.types import Chat as _Chat
    still_there = [n for n in ("ban_member", "restrict_member", "unban_member",
                               "promote_member")
                   if hasattr(_Chat, n)]
    ok = not still_there
    print(f"{'PASS' if ok else 'FAIL'}  Chat فعلاً مفيهوش الدوال دي: {still_there or 'تمام'}")
    failures += 0 if ok else 1

    here = os.path.dirname(os.path.abspath(__file__))
    bad_calls = []
    for fname in sorted(os.listdir(here)):
        if not fname.endswith(".py") or fname == "selfcheck.py":
            continue
        src = open(os.path.join(here, fname), encoding="utf-8").read()
        for call in ("chat.ban_member", "chat.unban_member", "chat.restrict_member",
                     "chat.promote_member", "chat.delete_message", "chat.get_member"):
            if call in src:
                bad_calls.append(f"{fname}: {call}")
    ok = not bad_calls
    print(f"{'PASS' if ok else 'FAIL'}  مفيش نداءات على دوال مش موجودة في Chat: {bad_calls or 'تمام'}")
    failures += 0 if ok else 1

    # بنية الجداول: نفس الجداول بالظبط في النسختين
    import re as _re

    def tables(sql: str) -> set:
        return set(_re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", sql))

    pg = db.pg_schema()
    ok = (tables(pg) == tables(db.SCHEMA) and "users_json" in tables(pg)
          and "AUTOINCREMENT" not in pg and "datetime(" not in pg
          and "?" not in pg and "BIGSERIAL PRIMARY KEY" in pg
          and len(tables(pg)) == 15)
    print(f"{'PASS' if ok else 'FAIL'}  نفس الـ15 جدول في Postgres: {sorted(tables(pg))[:4]}…")
    failures += 0 if ok else 1

    try:
        import pglast as _pg

        ok = len(_pg.parse_sql(pg)) >= 15
        print(f"{'PASS' if ok else 'FAIL'}  DDL بتاع Postgres بيتحلل صح")
    except ImportError:
        ok = pg.count("CREATE TABLE IF NOT EXISTS") == 15
        print(f"{'PASS' if ok else 'FAIL'}  DDL بتاع Postgres (15 جدول)")
    failures += 0 if ok else 1

    # مرآة JSON في الداتابيز
    db.save_user_json(4242, '{"id": 4242}')
    ok = db.load_user_json(4242) == '{"id": 4242}'
    print(f"{'PASS' if ok else 'FAIL'}  جدول users_json بيخزن ويرجع")
    failures += 0 if ok else 1

    real_is_pg = db.is_postgres
    db.is_postgres = lambda: True
    try:
        _uj.write(4242, {"id": 4242, "photos": 4, "updated_at": "x"})
        stored = db.load_user_json(4242) or ""
        ok = "\"photos\": 4" in stored
    finally:
        db.is_postgres = real_is_pg
    print(f"{'PASS' if ok else 'FAIL'}  ملف JSON بيتكتب في الداتابيز لو Postgres")
    failures += 0 if ok else 1

    # DATABASE_URL غلط -> البوت بيقف بخطأ واضح، مش بيكمل بملفات محلية
    from config import cfg as _cfg
    real_url = _cfg.database_url
    _cfg.database_url = "postgresql://u:p@127.0.0.1:1/none"
    try:
        try:
            db._make_backend()
            ok = False
        except RuntimeError as exc:
            ok = "DATABASE_URL" in str(exc)
    finally:
        _cfg.database_url = real_url
    print(f"{'PASS' if ok else 'FAIL'}  DATABASE_URL غلط -> وقف بخطأ واضح")
    failures += 0 if ok else 1

    # تشغيل حقيقي: DATABASE_URL غلط -> العملية بتخرج بكود خطأ
    import subprocess
    root = os.path.dirname(os.path.abspath(__file__))
    env = dict(os.environ)
    env.update({"TOKEN": "123456:TEST",
                "DATABASE_URL": "postgresql://u:p@127.0.0.1:1/none"})
    env.pop("DB_PATH", None)
    proc = subprocess.run([sys.executable, "main.py"], cwd=root, env=env,
                          capture_output=True, text=True, timeout=90)
    out = (proc.stdout or "") + (proc.stderr or "")
    ok = proc.returncode == 2 and "DATABASE_URL" in out
    print(f"{'PASS' if ok else 'FAIL'}  البوت بيقف بكود {proc.returncode} لو القاعدة مش متاحة")
    failures += 0 if ok else 1

    # التوكن من أول main.py لو المتغيرات مش متظبطة
    import config as _cfgmod
    import main as _mainmod

    saved_token = os.environ.pop("TOKEN", None)
    saved_admin = os.environ.pop("ADMIN_ID", None)
    old_values = (_mainmod.BOT_TOKEN, _mainmod.OWNER_ID)
    try:
        _mainmod.BOT_TOKEN = "111:FROM_MAIN"
        _mainmod.OWNER_ID = 424242
        c = _cfgmod.Config.load()
        ok = c.token == "111:FROM_MAIN" and c.admins == [424242]
    finally:
        _mainmod.BOT_TOKEN, _mainmod.OWNER_ID = old_values
        if saved_token is not None:
            os.environ["TOKEN"] = saved_token
        if saved_admin is not None:
            os.environ["ADMIN_ID"] = saved_admin
    print(f"{'PASS' if ok else 'FAIL'}  BOT_TOKEN/OWNER_ID من أول main.py لما المتغيرات فاضية")
    failures += 0 if ok else 1

    # من غير توكن خالص -> رسالة عربية واضحة وخروج بكود 1
    env2 = dict(os.environ)
    for key in ("TOKEN", "BOT_TOKEN", "ADMIN_ID", "DATABASE_URL"):
        env2.pop(key, None)
    proc = subprocess.run([sys.executable, "main.py"], cwd=root, env=env2,
                          capture_output=True, text=True, timeout=90)
    out = (proc.stdout or "") + (proc.stderr or "")
    ok = (proc.returncode == 1 and "BOT_TOKEN" in out and "main.py" in out
          and "مفيش توكن" in out)
    print(f"{'PASS' if ok else 'FAIL'}  من غير توكن -> رسالة عربي تقول حط التوكن في main.py")
    failures += 0 if ok else 1

    # من غير DATABASE_URL -> SQLite زي الأول
    ok = real_url == "" and db.backend().name == "sqlite"
    print(f"{'PASS' if ok else 'FAIL'}  من غير DATABASE_URL -> SQLite")
    failures += 0 if ok else 1

    # ---------------- المرحلة 14: المشاكل السبعة اللي اتصلحت ----------------
    print("\n--- اختبار إصلاحات المستخدم ---")
    import re as _re
    import cards as _cd

    EMOJI_RX = _re.compile(
        "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\u2190-\u21FF"
        "\u2300-\u23FF\u2900-\u297F\u25A0-\u25FF\uFE0F\u200D]")

    bad_triggers = [t for t in TRIGGERS if EMOJI_RX.search(t)]
    ok = not bad_triggers
    print(f"{'PASS' if ok else 'FAIL'}  مفيش إيموجي في أي أمر: {bad_triggers[:5]}")
    failures += 0 if ok else 1

    short = [t for t in TRIGGERS if len(t.strip()) < 2]
    ok = not short
    print(f"{'PASS' if ok else 'FAIL'}  مفيش أمر بحرف واحد: {short[:5]}")
    failures += 0 if ok else 1

    ok = ("ا" not in TRIGGERS and "ز" not in TRIGGERS and "1" not in TRIGGERS
          and "بوت" in TRIGGERS)
    print(f"{'PASS' if ok else 'FAIL'}  حرف (ا) مش أمر، و(بوت) لسه شغال")
    failures += 0 if ok else 1

    import texts as _tx
    emoji_texts = [n for n in dir(_tx)
                   if not n.startswith("_")
                   and isinstance(getattr(_tx, n), (str, dict, tuple, list))
                   and EMOJI_RX.search(repr(getattr(_tx, n)))]
    ok = not emoji_texts
    print(f"{'PASS' if ok else 'FAIL'}  مفيش إيموجي في نصوص البوت: {emoji_texts[:5]}")
    failures += 0 if ok else 1

    ok = ("غ1" not in TRIGGERS and "غ2" not in TRIGGERS and "غ3" in TRIGGERS)
    print(f"{'PASS' if ok else 'FAIL'}  غ1 و غ2 اتشالوا من الأوامر")
    failures += 0 if ok else 1

    import play as _pl
    ok = "غ1" not in _pl.AUDIO_CLIPS and "غ2" not in _pl.AUDIO_CLIPS
    print(f"{'PASS' if ok else 'FAIL'}  غ1 و غ2 اتشالوا من قايمة المقاطع")
    failures += 0 if ok else 1

    # أسباب صلاحيات حقيقية بدل الرسالة العامة
    import helpers as _hp
    bot_admin["ok"] = False
    reason = await _hp.mod_reason(bot, CHAT_ID, RuntimeError("Bad Request: no rights"),
                                  "can_restrict_members", 777)
    ok = "مش أدمن" in reason
    print(f"{'PASS' if ok else 'FAIL'}  البوت مش أدمن -> سبب واضح: {reason}")
    failures += 0 if ok else 1

    bot_admin["ok"] = True
    bot_admin["missing"] = ["can_restrict_members"]
    reason = await _hp.mod_reason(bot, CHAT_ID, RuntimeError("Bad Request: no rights"),
                                  "can_restrict_members", 777)
    ok = "حظر الأعضاء" in reason and "مش مفعّلة" in reason
    print(f"{'PASS' if ok else 'FAIL'}  صلاحية ناقصة -> اسمها بالعربي: {reason}")
    failures += 0 if ok else 1

    bot_admin["missing"] = []
    reason = await _hp.mod_reason(bot, CHAT_ID, RuntimeError("Bad Request: user is admin"),
                                  "can_restrict_members", OWNER_ID)
    ok = "مشرف" in reason or "مالك" in reason
    print(f"{'PASS' if ok else 'FAIL'}  الهدف مشرف -> سبب واضح: {reason}")
    failures += 0 if ok else 1

    reason = await _hp.mod_reason(bot, CHAT_ID, RuntimeError("Bad Request: chat not found"),
                                  "", 777)
    ok = "تيليجرام رفض" in reason and "chat not found" in reason
    print(f"{'PASS' if ok else 'FAIL'}  رفض تيليجرام بيوصل نصه: {reason}")
    failures += 0 if ok else 1

    # إصدار المكتبة
    import aiogram as _ai
    ok = tuple(int(x) for x in _ai.__version__.split(".")[:2]) >= (3, 34)
    print(f"{'PASS' if ok else 'FAIL'}  aiogram {_ai.__version__} (المطلوب 3.34+)")
    failures += 0 if ok else 1

    ok = sys.version_info >= (3, 11)
    print(f"{'PASS' if ok else 'FAIL'}  بايثون {sys.version.split()[0]} (3.11+ مطلوب لـ aiogram 3.34)")
    failures += 0 if ok else 1

    ok = ("aiogram==3.34.0" in _source_of("requirements.txt")
          and "railway.json" not in _source_of("requirements.txt"))
    print(f"{'PASS' if ok else 'FAIL'}  requirements.txt فيه aiogram 3.34.0")
    failures += 0 if ok else 1

    total = STATS['checks']
    await bot.session.close()
    print(f"\nنتيجة: {total - failures}/{total} نجحت")
    return failures


if __name__ == "__main__":
    sys.exit(1 if asyncio.run(run()) else 0)
