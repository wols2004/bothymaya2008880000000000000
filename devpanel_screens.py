"""هاندلرات لوحة تحكم المطور (/admin) وأوامر مطورين السورس."""
from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, ChatPermissions, Message

import db, devpanel
from config import cfg
from helpers import Ctx, staff

log = logging.getLogger(__name__)
router = Router(name="devpanel")

ACTIONS: dict[str, object] = {}


def action(name: str):
    def deco(fn):
        ACTIONS[name] = fn
        return fn
    return deco


# ------------------------------------------------------------ أوامر

@action("admin_panel")
async def cmd_admin(ctx: Ctx) -> None:
    """/admin في الخاص: لوحة تحكم المالك."""
    if ctx.is_group:
        await ctx.reply("لوحة المطور بتشتغل في الخاص بس.")
        return
    if not cfg.is_owner(ctx.user_id):
        await ctx.reply("لوحة المطور لمالك البوت بس.")
        return
    devpanel.clear_pending(ctx.user_id)
    await ctx.message.answer(devpanel.panel_text(), reply_markup=devpanel.home_kb())


async def _resolve_target(ctx: Ctx) -> tuple[int, str] | None:
    """الهدف: بالرد، أو بالايدي، أو بـ @يوزر في نص الأمر."""
    rt = ctx.message.reply_to_message
    if rt is not None and rt.from_user is not None:
        return rt.from_user.id, devpanel.label_of(rt.from_user.id)
    raw = ctx.rest.strip()
    if not raw:
        await ctx.reply("اعمل رد على العضو، أو اكتب الايدي أو @اليوزر بعد الأمر.")
        return None
    uid, label = await devpanel.resolve_user(ctx.bot, raw)
    if uid is None:
        await ctx.reply(f"مش لاقي المستخدم {label}.")
        return None
    return uid, label


@action("sdev_promote")
async def cmd_sdev_promote(ctx: Ctx) -> None:
    """«رفع مطور سورس» بالرد أو بالايدي أو اليوزر."""
    if not ctx.is_group:
        await ctx.reply("الأمر ده جوه المجموعة.")
        return
    if not await staff(ctx):
        return
    target = await _resolve_target(ctx)
    if target is None:
        return
    uid, label = target
    devpanel.add_source_dev(uid, ctx.user_id)
    db.log(ctx.chat_id, "sdev_promote", ctx.user_id, uid)
    await ctx.reply(f"تم رفعته مطور سورس {label}")


@action("sdev_demote")
async def cmd_sdev_demote(ctx: Ctx) -> None:
    if not ctx.is_group:
        await ctx.reply("الأمر ده جوه المجموعة.")
        return
    if not await staff(ctx):
        return
    target = await _resolve_target(ctx)
    if target is None:
        return
    uid, label = target
    if not devpanel.remove_source_dev(uid):
        await ctx.reply(f"{label} مش مطور سورس أصلاً.")
        return
    db.log(ctx.chat_id, "sdev_demote", ctx.user_id, uid)
    await ctx.reply(f"تم تنزيله من مطورين السورس {label}")


@action("sdev_list")
async def cmd_sdev_list(ctx: Ctx) -> None:
    """«مطورين السورس»: قايمة مرقمة."""
    ids = devpanel.source_devs()
    if not ids:
        await ctx.reply("مطورين السورس: فاضية.")
        return
    lines = [f"<b>مطورين السورس</b> ({len(ids)})"]
    for i, uid in enumerate(ids, 1):
        lines.append(f"{i}. {devpanel.label_of(uid)} — <code>{uid}</code>")
    await ctx.reply("\n".join(lines))


# --------------------------------------------------- رسالة خطوة مؤقتة

def _is_pending(message: Message) -> bool:
    user = message.from_user
    if user is None or message.chat.type != "private":
        return False
    if (message.text or "").strip().startswith(("/admin", "/start")):
        return False
    return cfg.is_owner(user.id) and devpanel.pending(user.id) is not None


@router.message(_is_pending)
async def on_pending(message: Message, bot: Bot) -> None:
    state = devpanel.pending(message.from_user.id) or {}
    text = (message.text or "").strip()
    if text in ("الغاء", "إلغاء", "/cancel", "الغاء العملية"):
        devpanel.clear_pending(message.from_user.id)
        await message.answer("اتلغت.", reply_markup=devpanel.back_kb())
        return
    kind = state.get("kind")
    if kind in ("normal", "pin"):
        await _do_broadcast(message, bot, state)
    elif kind == "ban":
        await _do_ban_user(message, bot)
    elif kind == "sdev":
        await _do_add_dev(message, bot)
    elif kind in ("subgroups", "subbot"):
        await _do_add_channel(message, bot, state)
    else:
        devpanel.clear_pending(message.from_user.id)
        await message.answer("مش فاهم الخطوة. ابعت /admin من الأول.",
                             reply_markup=devpanel.back_kb())


async def _do_broadcast(message: Message, bot: Bot, state: dict) -> None:
    devpanel.clear_pending(message.from_user.id)
    kind = state.get("kind", "normal")
    aud = state.get("aud", "private")
    targets = devpanel.audience(aud)
    where = "المستخدمين في الخاص" if aud == "private" else "المجموعات"
    if not targets:
        await message.answer(f"مفيش {where} تتبعت لهم.",
                             reply_markup=devpanel.back_kb())
        return

    ok = fail = pinned = 0
    for tid in targets:
        try:
            res = await bot.copy_message(tid, message.chat.id, message.message_id)
            ok += 1
            if kind == "pin" and aud == "groups":
                mid = getattr(res, "message_id", None)
                if mid:
                    try:
                        await bot.pin_chat_message(tid, mid)
                        pinned += 1
                    except Exception:  # noqa: BLE001
                        pass
        except Exception:  # noqa: BLE001
            fail += 1
        await asyncio.sleep(0.05)

    head = "تمت الإذاعة" + (" بالتثبيت" if kind == "pin" else " عاديه")
    report = (f"{head}\nالوجهة: {where}\nوصلت: <code>{ok}</code>\n"
              f" فشلت: <code>{fail}</code>")
    if kind == "pin" and aud == "groups":
        report += f"\nاتثبتت في: <code>{pinned}</code>"
    await bot.send_message(message.chat.id, report,
                           reply_markup=devpanel.back_kb())
    # مثال الرسالة اللي اتبعتت
    try:
        await bot.copy_message(message.chat.id, message.chat.id,
                               message.message_id)
    except Exception:  # noqa: BLE001
        pass


async def _do_ban_user(message: Message, bot: Bot) -> None:
    devpanel.clear_pending(message.from_user.id)
    uid, label = await devpanel.resolve_user(bot, message.text or "")
    if uid is None:
        await message.answer(f"مش لاقي المستخدم {label}. ابعت الايدي أو "
                             f"@اليوزر تاني.", reply_markup=devpanel.ban_kb())
        return
    devpanel.add_user_ban(uid)
    done = 0
    for row in db.all_groups():
        chat_id = int(row["chat_id"])
        try:
            await bot.ban_chat_member(chat_id, uid)
            await bot.restrict_chat_member(
                chat_id, uid, ChatPermissions(can_send_messages=False))
            done += 1
        except Exception:  # noqa: BLE001
            continue
    db.log(0, "gban", message.from_user.id, uid)
    await message.answer(
        f"تم حظر {label}\n"
        f" اتحظر واتكتم في <code>{done}</code> مجموعة\n"
        f" من دلوقتي البوت مش هيرد عليه في أي مكان",
        reply_markup=devpanel.ban_kb())


async def _do_add_dev(message: Message, bot: Bot) -> None:
    devpanel.clear_pending(message.from_user.id)
    uid, label = await devpanel.resolve_user(bot, message.text or "")
    if uid is None:
        await message.answer(f"مش لاقي المستخدم {label}. ابعت الايدي أو "
                             f"@اليوزر تاني.", reply_markup=devpanel.sdev_kb())
        return
    devpanel.add_source_dev(uid, message.from_user.id)
    await message.answer(f"تم رفعته مطور سورس {label}",
                         reply_markup=devpanel.sdev_kb())


async def _do_add_channel(message: Message, bot: Bot, state: dict) -> None:
    import forcesub

    devpanel.clear_pending(message.from_user.id)
    kind = "groups" if state.get("kind") == "subgroups" else "bot"
    info = await forcesub.resolve(bot, message.text or "")
    if info is None:
        await message.answer("مش لاقي القناة دي. ابعت @اسم القناة أو الايدي.",
                             reply_markup=devpanel.sub_kind_kb(kind))
        return
    added = forcesub.add(kind, info["handle"], info["title"], info["url"])
    where = "كل المجموعات" if kind == "groups" else "البوت في الخاص"
    head = ("اتضافت" if added else "القناة دي متضافة قبل كده:")
    await message.answer(f"{head} {info['title']} ({info['handle']})\n"
                         f" الاشتراك الاجباري في: {where}",
                         reply_markup=devpanel.sub_kind_kb(kind))


async def _lift_ban(bot: Bot, uid: int) -> int:
    devpanel.remove_user_ban(uid)
    done = 0
    for row in db.all_groups():
        chat_id = int(row["chat_id"])
        try:
            await bot.unban_chat_member(chat_id, uid)
            await bot.restrict_chat_member(
                chat_id, uid,
                ChatPermissions(can_send_messages=True,
                                can_send_media_messages=True,
                                can_send_other_messages=True,
                                can_add_web_page_previews=True))
            done += 1
        except Exception:  # noqa: BLE001
            continue
    return done


# ------------------------------------------------------------- كولباكات

async def _guard(call: CallbackQuery) -> bool:
    if not cfg.is_owner(call.from_user.id):
        await call.answer("لوحة المطور لمالك البوت بس.", show_alert=True)
        return False
    return True


async def _show(call: CallbackQuery, text: str, kb) -> None:
    """يعدّل رسالة اللوحة، ولو مش ممكن يبعت رسالة جديدة."""
    try:
        await call.message.edit_text(text, reply_markup=kb,
                                     disable_web_page_preview=True)
    except Exception:  # noqa: BLE001
        await call.message.answer(text, reply_markup=kb,
                                  disable_web_page_preview=True)


@router.callback_query(F.data == "d:home")
async def cb_home(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    devpanel.clear_pending(call.from_user.id)
    await _show(call, devpanel.panel_text(), devpanel.home_kb())
    await call.answer()


# ------------------------------------------------------------------ إذاعة

@router.callback_query(F.data == "d:bc")
async def cb_bcast(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    devpanel.clear_pending(call.from_user.id)
    await _show(call, "<b>الإذاعة</b>\nاختار نوع الإذاعة:", devpanel.bcast_type_kb())
    await call.answer()


@router.callback_query(F.data.in_({"d:bc:normal", "d:bc:pin"}))
async def cb_bcast_type(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    kind = call.data.rsplit(":", 1)[1]
    label = "بالتثبيت" if kind == "pin" else "عاديه"
    await _show(call, f"<b>اذاعه {label}</b>\nتبعت لمين؟",
                devpanel.bcast_aud_kb(kind))
    await call.answer()


@router.callback_query(F.data.startswith("d:bc:a:"))
async def cb_bcast_aud(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    parts = call.data.split(":")
    kind, aud = parts[3], parts[4]
    devpanel.set_pending(call.from_user.id, kind=kind, aud=aud)
    where = "المستخدمين في الخاص" if aud == "private" else "المجموعات"
    await _show(call,
                f"ابعت دلوقتي الرسالة اللي عايز تذيعها {where}.\n"
                f"ينفع نص أو صورة أو فيديو أو مقطع صوتي أو ملف.\n"
                f" الإلغاء: اكتب «الغاء»",
                devpanel.back_kb("d:bc"))
    await call.answer()


# --------------------------------------------------------------- المجموعات

@router.callback_query(F.data == "d:gr")
async def cb_groups(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    rows = db.all_groups()
    await _show(call, f"<b>المجموعات</b> ({len(rows)})\nاختار مجموعة:",
                devpanel.groups_kb())
    await call.answer()


@router.callback_query(F.data.startswith("d:gr:"))
async def cb_group_item(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    parts = call.data.split(":")
    if len(parts) >= 4 and parts[3] == "p":
        page = int(parts[2] or 0)
        await call.message.edit_reply_markup(reply_markup=devpanel.groups_kb(page))
        await call.answer()
        return
    chat_id = int(parts[2])
    chat = None
    try:
        chat = await call.bot.get_chat(chat_id)
    except Exception:  # noqa: BLE001
        chat = None
    title = getattr(chat, "title", "") or db.get_group(chat_id).get("title", "")
    link = ""
    try:
        link = await call.bot.export_chat_invite_link(chat_id)
    except Exception:  # noqa: BLE001
        username = getattr(chat, "username", "") if chat else ""
        link = f"https://t.me/{username}" if username else ""
    members = 0
    try:
        members = await call.bot.get_chat_member_count(chat_id)
    except Exception:  # noqa: BLE001
        members = 0
    text = devpanel.group_info_text(chat_id, title, link, members)
    if devpanel.group_banned(chat_id):
        text += "\n<b>محظورة</b> — البوت مش بيرد فيها"
    photo = getattr(getattr(chat, "photo", None), "big_file_id", None) if chat else None
    if photo:
        try:
            await call.message.answer_photo(photo, caption=text,
                                            reply_markup=devpanel.group_kb(chat_id))
        except Exception:  # noqa: BLE001
            await call.message.answer(text, reply_markup=devpanel.group_kb(chat_id),
                                      disable_web_page_preview=True)
    else:
        await call.message.answer(text, reply_markup=devpanel.group_kb(chat_id),
                                  disable_web_page_preview=True)
    await call.answer()


@router.callback_query(F.data.startswith("d:gb:"))
async def cb_group_ban(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    chat_id = int(call.data.split(":")[2])
    if devpanel.group_banned(chat_id):
        devpanel.remove_group_ban(chat_id)
        db.activate(chat_id, db.get_group(chat_id).get("title", ""))
        await call.answer("اتشال حظر المجموعة")
    else:
        devpanel.add_group_ban(chat_id, db.get_group(chat_id).get("title", ""))
        db.deactivate(chat_id)
        await call.answer("تم حظر المجموعة")
    db.log(chat_id, "group_ban", call.from_user.id)
    await cb_group_item(call)


@router.callback_query(F.data.startswith("d:gl:"))
async def cb_group_leave_ask(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    chat_id = int(call.data.split(":")[2])
    await _show(call, f"متأكد إنك عايز تسيب المجموعة <code>{chat_id}</code>؟",
                devpanel.leave_confirm_kb(chat_id))
    await call.answer()


@router.callback_query(F.data.startswith("d:glc:"))
async def cb_group_leave(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    chat_id = int(call.data.split(":")[2])
    try:
        await call.bot.leave_chat(chat_id)
        done = "خرجت من المجموعة."
    except Exception as exc:  # noqa: BLE001
        log.info("leave failed for %s: %s", chat_id, exc)
        done = "مش قادر أخرج من المجموعة (اتأكد إني أدمن)."
    db.deactivate(chat_id)
    db.log(chat_id, "leave", call.from_user.id)
    await _show(call, done, devpanel.back_kb())
    await call.answer()


# ------------------------------------------------------------- حظر مستخدم

@router.callback_query(F.data == "d:ban")
async def cb_ban(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    devpanel.clear_pending(call.from_user.id)
    await _show(call, "<b>حظر مستخدم</b>\nاختار:", devpanel.ban_kb())
    await call.answer()


@router.callback_query(F.data.startswith("d:ban:list"))
async def cb_ban_list(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    parts = call.data.split(":")
    page = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
    ids = devpanel.banned_users()
    if not ids:
        await _show(call, "المحظورين: فاضية.", devpanel.ban_kb())
        await call.answer()
        return
    await _show(call, f"<b>المحظورين</b> ({len(ids)})\nاضغط على أي حد:",
                devpanel.banned_kb(page))
    await call.answer()


@router.callback_query(F.data == "d:ban:new")
async def cb_ban_new(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    devpanel.set_pending(call.from_user.id, kind="ban")
    await _show(call, "ابعت ايدي المستخدم أو @اليوزر عشان أحظره في كل "
                      "المجموعات.\nالإلغاء: اكتب «الغاء»",
                devpanel.back_kb("d:ban"))
    await call.answer()


@router.callback_query(F.data.startswith("d:ban:u:"))
async def cb_banned_user(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    uid = int(call.data.split(":")[3])
    await _show(call,
                f"<b>{devpanel.label_of(uid)}</b>\n"
                f" الايدي : <code>{uid}</code>\n"
                f" الحالة : محظور من البوت",
                devpanel.banned_user_kb(uid))
    await call.answer()


@router.callback_query(F.data.startswith("d:ban:un:"))
async def cb_unban_user(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    uid = int(call.data.split(":")[3])
    done = await _lift_ban(call.bot, uid)
    db.log(0, "gunban", call.from_user.id, uid)
    await _show(call,
                f"اترفعت العقوبه عن {devpanel.label_of(uid)}\n"
                f" اتفك عنه الحظر والكتم في <code>{done}</code> مجموعة",
                devpanel.ban_kb())
    await call.answer("اترفعت العقوبه")


# ------------------------------------------------------- الاشتراك الاجباري

@router.callback_query(F.data == "d:sub")
async def cb_sub(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    devpanel.clear_pending(call.from_user.id)
    await _show(call, devpanel.sub_text(), devpanel.sub_kb())
    await call.answer()


@router.callback_query(F.data.in_({"d:sub:groups", "d:sub:bot"}))
async def cb_sub_kind(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    kind = "groups" if call.data.endswith("groups") else "bot"
    devpanel.set_pending(call.from_user.id, kind=f"sub{kind}")
    where = "كل المجموعات" if kind == "groups" else "البوت في الخاص"
    await _show(call,
                f"ابعت @اسم القناة أو الايدي اللي عايز الاشتراك الاجباري "
                f"يتطبق عليها في {where}.\n"
                f" ينفع تضيف أكتر من قناة.\nالإلغاء: اكتب «الغاء»",
                devpanel.sub_kind_kb(kind))
    await call.answer()


@router.callback_query(F.data.startswith("d:sub:clear:"))
async def cb_sub_clear(call: CallbackQuery) -> None:
    import forcesub

    if not await _guard(call):
        return
    kind = call.data.split(":")[3]
    n = forcesub.clear(kind)
    await call.answer(f"اتشالت {n} قناة")
    await _show(call, devpanel.sub_text(), devpanel.sub_kb())


# ------------------------------------------------------------ وضع التطوير

@router.callback_query(F.data == "d:dev")
async def cb_dev(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    state = "مفعّل" if devpanel.dev_mode() else "متعطّل"
    await _show(call, f"<b>وضع التطوير</b>\nالحالة: {state}",
                devpanel.dev_kb())
    await call.answer()


@router.callback_query(F.data.in_({"d:dev:on", "d:dev:off"}))
async def cb_dev_toggle(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    on = call.data.endswith(":on")
    devpanel.set_dev_mode(on)
    db.log(0, "devmode", call.from_user.id, detail="on" if on else "off")
    await call.answer("وضع التطوير اتفعّل" if on else "وضع التطوير اتعطّل")
    await cb_dev(call)


# --------------------------------------------------------- مطورين السورس

@router.callback_query(F.data == "d:sdev")
async def cb_sdev(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    devpanel.clear_pending(call.from_user.id)
    ids = devpanel.source_devs()
    await _show(call, f"<b>مطورين السورس</b> ({len(ids)})",
                devpanel.sdev_kb())
    await call.answer()


@router.callback_query(F.data == "d:sdev:add")
async def cb_sdev_add(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    devpanel.set_pending(call.from_user.id, kind="sdev")
    await _show(call, "ابعت @اليوزر أو ايدي المستخدم اللي عايز ترفعه مطور "
                      "سورس.\nالإلغاء: اكتب «الغاء»",
                devpanel.back_kb("d:sdev"))
    await call.answer()


@router.callback_query(F.data == "d:sdev:del")
async def cb_sdev_del(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    ids = devpanel.source_devs()
    if not ids:
        await _show(call, "مطورين السورس: فاضية.", devpanel.sdev_kb())
        await call.answer()
        return
    await _show(call, "اضغط على اللي عايز تنزّله:", devpanel.sdev_list_kb())
    await call.answer()


@router.callback_query(F.data.startswith("d:sdev:rm:"))
async def cb_sdev_remove(call: CallbackQuery) -> None:
    if not await _guard(call):
        return
    uid = int(call.data.split(":")[3])
    label = devpanel.label_of(uid)
    devpanel.remove_source_dev(uid)
    db.log(0, "sdev_demote", call.from_user.id, uid)
    await _show(call, f"تم تنزيل {label} من مطورين السورس.",
                devpanel.sdev_kb())
    await call.answer("اتنزل")
