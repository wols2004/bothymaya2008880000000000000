"""لوحة تحكم المطور (/admin) + رتبة مطور السورس.

كل الحالة بتتخزن في نفس طبقة التخزين (settings / lists / ranks بـ chat_id=0)
عشان تفضل موجودة على Postgres كمان:

- وضع التطوير: settings(0, 'devmode:on')
- المحظورين: lists(0, uid, 'gbanned')
- المجموعات المحظورة: lists(0, chat_id, 'gbanned_group')
- مطورين السورس: ranks(0, uid, 'sourcedev')
"""
from __future__ import annotations

import html
import logging
from typing import Any

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

import db
from config import cfg

log = logging.getLogger(__name__)

DEFAULT_SOURCE_URL = "https://t.me/SourceHouda"

DEV_MODE_TEXT = "عفوا عزيزي البوت في وضع التطوير الان تابع كل التحديثات هنا"

# رسايل حماية مطور السورس
PROTECT_TEXT = {
    "ban": "لا يمكنك حظر مطور السورس",
    "mute": "لا يمكنك كتم مطور السورس",
    "restrict": "لا يمكنك كتم مطور السورس",
    "kick": "لا يمكنك طرد مطور السورس",
}
PEER_TEXT = {
    "ban": "عفوا لا يمكنك حظر مستخدم من نفس رتبتك",
    "mute": "عفوا لا يمكنك كتم او طرد مستخدم من نفس رتبتك",
    "restrict": "عفوا لا يمكنك كتم او طرد مستخدم من نفس رتبتك",
    "kick": "عفوا لا يمكنك كتم او طرد مستخدم من نفس رتبتك",
}

GROUPS_PER_PAGE = 8
BANNED_PER_PAGE = 10

# خطوات مؤقتة (مينتظر رسالة من المطور: محتوى إذاعة / ايدي حظر / يوزر مطور)
PENDING: dict[int, dict[str, Any]] = {}


def pending(user_id: int) -> dict[str, Any] | None:
    return PENDING.get(int(user_id))


def set_pending(user_id: int, **state: Any) -> None:
    PENDING[int(user_id)] = dict(state)


def clear_pending(user_id: int) -> None:
    PENDING.pop(int(user_id), None)


# ------------------------------------------------------------- الحالة

def source_url() -> str:
    return (cfg.source_link or DEFAULT_SOURCE_URL).strip()


def dev_mode() -> bool:
    return db.get(0, "devmode:on", "0") == "1"


def set_dev_mode(on: bool) -> None:
    db.set_(0, "devmode:on", "1" if on else "0")


def is_source_dev(user_id: int) -> bool:
    return db.rank_of(0, int(user_id)) == "sourcedev"


def source_devs() -> list[int]:
    return db.rank_list(0, "sourcedev")


def add_source_dev(user_id: int, by: int = 0) -> None:
    db.set_rank(0, int(user_id), "sourcedev", by)


def remove_source_dev(user_id: int) -> bool:
    existed = is_source_dev(user_id)
    db.set_rank(0, int(user_id), "", 0)
    return existed


def user_banned(user_id: int) -> bool:
    return db.in_list(0, int(user_id), "gbanned")


def banned_users() -> list[int]:
    return db.get_list(0, "gbanned")


def add_user_ban(user_id: int, reason: str = "") -> None:
    db.add_to_list(0, int(user_id), "gbanned", reason)


def remove_user_ban(user_id: int) -> bool:
    return db.remove_from_list(0, int(user_id), "gbanned")


def group_banned(chat_id: int) -> bool:
    return db.in_list(0, int(chat_id), "gbanned_group")


def banned_groups() -> list[int]:
    return db.get_list(0, "gbanned_group")


def add_group_ban(chat_id: int, title: str = "") -> None:
    db.add_to_list(0, int(chat_id), "gbanned_group", title)


def remove_group_ban(chat_id: int) -> bool:
    return db.remove_from_list(0, int(chat_id), "gbanned_group")


def punish_block(op: str, actor: int, target: int) -> str | None:
    """حماية مطورين السورس من الكتم/الحظر/الطرد."""
    if op not in PROTECT_TEXT:
        return None
    if not is_source_dev(target):
        return None
    if is_source_dev(actor) and not cfg.is_owner(actor):
        return PEER_TEXT[op]
    return PROTECT_TEXT[op]


# --------------------------------------------------------- الإحصائيات

def stats() -> dict[str, int]:
    return {
        "users": int(db.scalar("SELECT COUNT(*) FROM users", (), 0)),
        "groups": int(db.scalar("SELECT COUNT(*) FROM groups", (), 0)),
        "banned": len(banned_users()),
        "devs": len(source_devs()),
    }


def panel_text() -> str:
    s = stats()
    return (
        "<b>لوحة تحكم المطور</b>\n\n"
        f" عدد مستخدمين البوت : <code>{s['users']}</code>\n"
        f" عدد المجموعات اللي فيها البوت : <code>{s['groups']}</code>\n"
        f" عدد المحظورين : <code>{s['banned']}</code>\n"
        f" مطورين السورس : <code>{s['devs']}</code>\n"
        f" السورس : {html.escape(source_url())}\n"
        f" وضع التطوير : {'مفعّل ' if dev_mode() else 'متعطّل '}"
    )


def group_info_text(chat_id: int, title: str, link: str, members: int) -> str:
    return (
        f"<b>{html.escape(title or 'بدون اسم')}</b>\n"
        f" الايدي : <code>{chat_id}</code>\n"
        f" الرابط : {html.escape(link or 'مش متاح')}\n"
        f" الأعضاء : <code>{members}</code>"
    )


# ----------------------------------------------------------- الكيبوردات

def _btn(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def home_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(_btn("اذاعه", "d:bc"))
    kb.row(_btn("المجموعات", "d:gr"))
    kb.row(_btn("حظر مستخدم", "d:ban"))
    kb.row(_btn("الاشتراك الاجباري", "d:sub"))
    kb.row(_btn("وضع التطوير", "d:dev"))
    kb.row(_btn("مطورين السورس", "d:sdev"))
    return kb.as_markup()


def sub_text() -> str:
    import forcesub

    def fmt(kind: str) -> str:
        items = forcesub.load(kind)
        if not items:
            return "فاضية"
        return "، ".join(i["title"] or i["handle"] for i in items)

    return (
        "<b>الاشتراك الاجباري</b>\n\n"
        f" كل المجموعات : {html.escape(fmt('groups'))}\n"
        f" البوت في الخاص : {html.escape(fmt('bot'))}\n\n"
        "اختار النوع اللي عايز تظبطه:"
    )


def sub_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(_btn("اشتراك اجباري في كل المجموعات", "d:sub:groups"))
    kb.row(_btn("اشتراك اجباري في البوت", "d:sub:bot"))
    kb.row(_btn("رجوع", "d:home"))
    return kb.as_markup()


def sub_kind_kb(kind: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(_btn("مسح القايمة", f"d:sub:clear:{kind}"))
    kb.row(_btn("رجوع", "d:sub"))
    return kb.as_markup()


def back_kb(target: str = "d:home") -> InlineKeyboardMarkup:
    """زرار رجوع لمستوى واحد فوق."""
    kb = InlineKeyboardBuilder()
    kb.row(_btn("رجوع" if target == "d:home" else "رجوع", target))
    return kb.as_markup()


def bcast_type_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(_btn("اذاعه عاديه", "d:bc:normal"))
    kb.row(_btn("اذاعه بالتثبيت", "d:bc:pin"))
    kb.row(_btn("رجوع", "d:home"))
    return kb.as_markup()


def bcast_aud_kb(kind: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(_btn("اذاعه للمستخدمين في الخاص", f"d:bc:a:{kind}:private"))
    kb.row(_btn("اذاعه في المجموعات", f"d:bc:a:{kind}:groups"))
    kb.row(_btn("رجوع", "d:bc"))
    return kb.as_markup()


def groups_kb(page: int = 0) -> InlineKeyboardMarkup:
    rows = db.all_groups()
    start = page * GROUPS_PER_PAGE
    chunk = rows[start:start + GROUPS_PER_PAGE]
    kb = InlineKeyboardBuilder()
    for row in chunk:
        title = (row["title"] or str(row["chat_id"]))[:40]
        kb.row(_btn(f"{title}", f"d:gr:{row['chat_id']}"))
    nav = InlineKeyboardBuilder()
    if page > 0:
        nav.button(text="السابق", callback_data=f"d:gr:{page - 1}:p")
    if start + GROUPS_PER_PAGE < len(rows):
        nav.button(text="التالي", callback_data=f"d:gr:{page + 1}:p")
    nav.button(text="رجوع", callback_data="d:home")
    nav.adjust(2, 1)
    for row in nav.export():
        kb.row(*row)
    return kb.as_markup()


def group_kb(chat_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(_btn("حظر المجموعة", f"d:gb:{chat_id}"))
    kb.row(_btn("خروج من المجموعة", f"d:gl:{chat_id}"))
    kb.row(_btn("رجوع", "d:gr"))
    return kb.as_markup()


def leave_confirm_kb(chat_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(_btn("أيوه اخرج", f"d:glc:{chat_id}"))
    kb.row(_btn("رجوع", f"d:gr:{chat_id}"))
    return kb.as_markup()


def ban_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(_btn("المستخدمين المحظورين", "d:ban:list"))
    kb.row(_btn("حظر مستخدم", "d:ban:new"))
    kb.row(_btn("رجوع", "d:home"))
    return kb.as_markup()


def banned_kb(page: int = 0) -> InlineKeyboardMarkup:
    ids = banned_users()
    start = page * BANNED_PER_PAGE
    chunk = ids[start:start + BANNED_PER_PAGE]
    kb = InlineKeyboardBuilder()
    for uid in chunk:
        kb.row(_btn(f"{label_of(uid)}", f"d:ban:u:{uid}"))
    nav = InlineKeyboardBuilder()
    if page > 0:
        nav.button(text="السابق", callback_data=f"d:ban:list:{page - 1}")
    if start + BANNED_PER_PAGE < len(ids):
        nav.button(text="التالي", callback_data=f"d:ban:list:{page + 1}")
    nav.button(text="رجوع", callback_data="d:ban")
    nav.adjust(2, 1)
    for row in nav.export():
        kb.row(*row)
    return kb.as_markup()


def banned_user_kb(user_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(_btn("رفع العقوبه عنه", f"d:ban:un:{user_id}"))
    kb.row(_btn("رجوع", "d:ban:list"))
    return kb.as_markup()


def dev_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(_btn("تفعيل وضع التطوير", "d:dev:on"))
    kb.row(_btn("تعطيل وضع التطوير", "d:dev:off"))
    kb.row(_btn("رجوع", "d:home"))
    return kb.as_markup()


def dev_mode_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="قناة السورس", url=source_url()))
    return kb.as_markup()


def sdev_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.row(_btn("رفع مطور سورس", "d:sdev:add"))
    kb.row(_btn("تنزيل مطور سورس", "d:sdev:del"))
    kb.row(_btn("رجوع", "d:home"))
    return kb.as_markup()


def sdev_list_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for uid in source_devs():
        kb.row(_btn(f"{label_of(uid)}", f"d:sdev:rm:{uid}"))
    kb.row(_btn("رجوع", "d:sdev"))
    return kb.as_markup()


# ------------------------------------------------------------- أدوات

def label_of(user_id: int) -> str:
    """@username لو معروف، وإلا الايدي."""
    row = db.one("SELECT username, first_name FROM users WHERE user_id=?",
                 (int(user_id),))
    if row is not None and row["username"]:
        return f"@{row['username']}"
    if row is not None and row["first_name"]:
        return f"{row['first_name']} ({user_id})"
    return str(user_id)


def find_by_username(username: str) -> int | None:
    name = username.lstrip("@").strip()
    if not name:
        return None
    row = db.one("SELECT user_id FROM users WHERE lower(username)=lower(?)", (name,))
    return None if row is None else int(row["user_id"])


async def resolve_user(bot, raw: str) -> tuple[int | None, str]:
    """ايدي أو @يوزر -> (user_id, اللي بيتكتب في الرد)."""
    text = (raw or "").strip()
    if not text:
        return None, ""
    token = text.split()[0]
    if token.lstrip("-").isdigit():
        uid = int(token)
        return uid, (label_of(uid) if label_of(uid) != str(uid) else str(uid))
    handle = token if token.startswith("@") else f"@{token}"
    uid = find_by_username(handle)
    if uid is not None:
        return uid, handle
    try:
        chat = await bot.get_chat(handle)
        return int(chat.id), handle
    except Exception:  # noqa: BLE001
        return None, handle


def audience(aud: str) -> list[int]:
    """قايمة الأهداف: كل المستخدمين في الخاص أو كل المجموعات."""
    banned = set(banned_groups())
    if aud == "private":
        rows = db.q("SELECT user_id FROM users ORDER BY seen_at")
        return [int(r["user_id"]) for r in rows if int(r["user_id"]) not in banned]
    rows = db.all_groups()
    return [int(r["chat_id"]) for r in rows if int(r["chat_id"]) not in banned]
