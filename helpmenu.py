"""قائمة الأوامر بالأزرار — نفس شكل البوت المرجعي.

«الاوامر» بيرد بنص فيه الأقسام مرقّمة، وتحته أزرار. كل زرار بيفتح قسمه،
والأوامر اللي بتظهر جوه القسم بتتولد من سجل الأوامر نفسه، فمفيش أمر مخترع.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

import locks
from config import cfg
from registry import TRIGGERS
import registry_extra  # noqa: F401  (الأوامر الإضافية)
import registry_fun  # noqa: F401

RULE = ""


def _ok(cmd: str) -> bool:
    return cmd in TRIGGERS


def _keep(cmds: list[str]) -> list[str]:
    seen: list[str] = []
    for c in cmds:
        if _ok(c) and c not in seen:
            seen.append(c)
    return seen


def _lock_cmds() -> list[str]:
    out: list[str] = []
    for spec in locks.LOCKS:
        out.append(f"قفل {spec.name}")
        out.append(f"فتح {spec.name}")
    return _keep(out)


@dataclass
class Section:
    key: str
    badge: str
    title: str
    intro: str
    commands: list[str] = field(default_factory=list)
    note: str = ""

    def body(self) -> str:
        lines = [f"<b>• {self.title}</b>", RULE, self.intro, ""]
        lines += [f"• <code>{c}</code>" for c in self.commands]
        if self.note:
            lines += ["", self.note]
        return "\n".join(lines)


SECTIONS: dict[str, Section] = {}


def _add(section: Section) -> None:
    SECTIONS[section.key] = section


_add(Section(
    "protect", "م1", "اوامر الحمايه",
    "اقفال وفتح انواع الرسايل — البوت لازم يكون أدمن.",
    _lock_cmds() + _keep(["قفل الكل", "فتح الكل"]),
    "زيادة عقاب: <code>قفل الروابط بالطرد</code> أو <code>بالكتم</code> أو "
    "<code>بالتحذير</code>.",
))

_add(Section(
    "admin", "م2", "اوامر الادمنيه",
    "حظر وكتم وتقييد ورد على الأعضاء.",
    _keep([
        "رفع ادمن", "تنزيل ادمن", "مسح الادمنيه", "الادمنية",
        "حظر", "الغاء الحظر", "كتم", "الغاء الكتم", "تقييد", "الغاء التقييد",
        "طرد", "المحظورين", "المكتومين", "المقيدين",
        "مسح المحظورين", "مسح المكتومين", "مسح المقيدين",
        "تثبيت", "الغاء التثبيت", "حذف", "تصميت الكل", "رفع التصميت",
        "كتم لمدة", "تقييد لمدة", "كشف",
    ]),
    "الحظر والكتم والتقييد بالرد على رسالة العضو.",
))

_add(Section(
    "manager", "م3", "اوامر المدراء",
    "رتبة المدير ومهامها.",
    _keep([
        "رفع مدير", "تنزيل مدير", "مسح المدراء", "المدراء",
        "منع", "الغاء فلتر", "قائمة المنع", "مسح قائمة المنع",
        "تنظيف", "/rmsg", "اضف رسائل",
    ]),
))

_add(Section(
    "creator", "م4", "اوامر المنتشئين",
    "رتب المنشئين — منشئ ومنشئ اساسي.",
    _keep([
        "رفع منشئ", "تنزيل منشئ", "مسح المنشئين", "المنشئين",
        "رفع منشئ اساسي", "تنزيل منشئ اساسي", "مسح المنشئين الاساسي",
        "قائمه المنشئين الاساسي",
    ]),
))

_add(Section(
    "owner", "م5", "اوامر المالكين",
    "إعدادات المجموعة والإذاعة.",
    _keep([
        "الاعدادات", "تفعيل", "الاحصائيات", "عرض المجموعات", "المشتركين",
        "اذاعه", "اذاعه بالتوجيه", "تحديث",
        "ضع اسم", "ضع وصف", "وضع صورة", "حذف الصورة",
        "القوانين", "ضع قوانين", "مسح القوانين",
        "رابط المجموعة", "رابط الحذف", "مغادرة",
    ]),
))

_add(Section(
    "fun", "م6", "اوامر التسليه",
    "ألعاب ونقاط وترفيه.",
    _keep([
        "سمايل", "لعبة", "نقاطي", "بيع نقاطي", "بيع نقودي",
        "الالعاب", "تحشيش", "اسئله", "الرياضيات", "الوقت", "معاني",
        "عكس", "زخرفة", "قائمه الالعاب",
        "رفع كلب", "تنزيل كلب", "حذف كلب",
        "رفع حمار", "تنزيل حمار", "رفع زوجتي", "تنزيل زوجتي",
        "رفع ملك", "تنزيل ملك", "رفع وزير", "تنزيل وزير",
    ]),
    "مقاطع صوت: <code>غ3</code> لحد <code>غ15</code>.",
))

_add(Section(
    "dev", "م المطور", "اوامر المطور",
    "أوامر مالك البوت.",
    _keep([
        "اذاعه", "اذاعه خاص", "اذاعه بالتوجيه", "الاحصائيات",
        "عرض المجموعات", "المشتركين", "كشف البوت", "تحديث السورس",
        "السورس", "الردود العامه", "اضف رد عام", "مسح الردود العامه",
        "اسم البوت", "وصف البوت",
    ]),
    "الإذاعة والأوامر العامة لمالك البوت بس.",
))

_add(Section(
    "games", "الالعاب", "اوامر الالعاب",
    "لعبة السرعة والرتب الترفيهية.",
    _keep([
        "سمايل", "سمايلات", "لعبة", "نقاطي", "بيع نقاطي",
        "رفع كلب", "تنزيل كلب", "حذف كلب",
        "رفع حمار", "تنزيل حمار", "حذف حمار",
        "رفع زوجتي", "تنزيل زوجتي", "حذف زوجتي",
        "رفع مطي", "تنزيل مطي", "رفع ملك", "تنزيل ملك",
        "رفع وزير", "تنزيل وزير", "رفع اثول", "تنزيل اثول",
        "تنزيل من الكل",
    ]),
    "البوت بينزل كلمة، أسرع واحد يكتبها بياخد نقطة.",
))

_add(Section(
    "toggles", "التفعيل / التعطيل", "اوامر التفعيل والتعطيل",
    "تشغيل وتعطيل خصائص المجموعة.",
    _keep([
        "تفعيل الترحيب", "تعطيل الترحيب", "تفعيل الردود", "تعطيل الردود",
        "تفعيل الاشتراك الاجباري", "تعطيل الاشتراك الاجباري",
        "تفعيل الالعاب", "تعطيل الالعاب", "تفعيل تحشيش", "تعطيل تحشيش",
        "تفعيل الايدي", "تعطيل الايدي", "تفعيل القوانين", "تعطيل القوانين",
        "تفعيل البحث", "تعطيل البحث", "تفعيل الزخرفة", "تعطيل الزخرفة",
        "تفعيل الاعضاء", "تعطيل الاعضاء", "تفعيل الطرد", "تعطيل الطرد",
        "تفعيل التنبيه", "تعطيل التنبيه", "تفعيل التواصل", "تعطيل التواصل",
    ]),
))


def main_text() -> str:
    lines = ["<b>• اوامر البوت الرئيسيه</b>", RULE]
    for s in SECTIONS.values():
        if s.key in ("games", "toggles"):
            continue
        lines.append(f"• {{ {s.badge} }} {s.title}")
    lines += ["", "<i>دوس على الزرار اللي تحت عشان تشوف أوامر القسم.</i>"]
    return "\n".join(lines)


def main_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    order = ["protect", "admin", "manager", "creator", "owner", "fun", "dev"]
    labels = {"protect": "{1}", "admin": "{2}", "manager": "{3}",
              "creator": "{4}", "owner": "{5}", "fun": "{6}",
              "dev": "{ م المطور }"}
    for key in order[:6]:
        kb.button(text=labels[key], callback_data=f"h:s:{key}")
    kb.adjust(2, 2, 2)

    extra = InlineKeyboardBuilder()
    extra.button(text=labels["dev"], callback_data="h:s:dev")
    extra.button(text="{ الالعاب }", callback_data="h:s:games")
    extra.adjust(2)
    for row in extra.export():
        kb.row(*row)

    kb.row(InlineKeyboardButton(text="{ اوامر التسليه }",
                                callback_data="h:s:fun"))
    kb.row(InlineKeyboardButton(text="{ الفتح / القفل }",
                                callback_data="h:s:protect"),
           InlineKeyboardButton(text="{ التفعيل / التعطيل }",
                                callback_data="h:s:toggles"))
    kb.row(InlineKeyboardButton(text="قناه السورس", url=cfg.source_link))
    return kb.as_markup()


def section_kb(key: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    keys = list(SECTIONS)
    if key in keys:
        idx = keys.index(key)
        prev_key = keys[idx - 1] if idx > 0 else keys[-1]
        next_key = keys[idx + 1] if idx < len(keys) - 1 else keys[0]
        kb.button(text="السابق", callback_data=f"h:s:{prev_key}")
        kb.button(text="القائمة", callback_data="h:main")
        kb.button(text="التالي", callback_data=f"h:s:{next_key}")
        kb.adjust(3)
    else:
        kb.button(text="القائمة", callback_data="h:main")
    return kb.as_markup()


def section_text(key: str) -> str | None:
    s = SECTIONS.get(key)
    return None if s is None else s.body()
