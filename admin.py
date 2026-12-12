"""أوامر الإدارة: الأقفال، الرتب، الحظر والكتم."""
from __future__ import annotations

import logging

from aiogram.types import ChatPermissions

import cache, db, game, keyboards, locks, ranks, texts, userjson
from helpers import (Ctx, arg_after, can_act_on, mention, mod_reason, name_of,
                     require_target, staff)

log = logging.getLogger(__name__)

ACTIONS: dict[str, object] = {}


def action(name: str):
    def deco(fn):
        ACTIONS[name] = fn
        return fn
    return deco


# ------------------------------------------------------------------ الأقفال

@action("lock")
async def do_lock(ctx: Ctx) -> None:
    await _set_lock(ctx, True)


@action("unlock")
async def do_unlock(ctx: Ctx) -> None:
    await _set_lock(ctx, False)


async def _set_lock(ctx: Ctx, on: bool) -> None:
    if not await staff(ctx):
        return
    key, _, mode = ctx.arg.partition(":")
    mode = mode or "delete"

    if key == "*":
        for spec in locks.LOCKS:
            db.set_(ctx.chat_id, f"lock:{spec.key}", locks.value(on, mode))
        cache.invalidate(f"settings:{ctx.chat_id}")
        db.log(ctx.chat_id, "lock_all" if on else "unlock_all", ctx.user_id)
        await ctx.reply(
            ("تم قفل كل الأنواع" if on else "تم فتح كل الأنواع")
            + f"\nالعقاب: {locks.MODE_LABELS.get(mode, mode)}")
        return

    spec = locks.LOCKS_BY_KEY.get(key)
    if spec is None:
        await ctx.reply("نوع غير معروف.")
        return

    db.set_(ctx.chat_id, f"lock:{key}", locks.value(on, mode))
    cache.invalidate(f"settings:{ctx.chat_id}")
    db.log(ctx.chat_id, "lock" if on else "unlock", ctx.user_id, detail=f"{key}:{mode}")
    template = texts.LOCKED if on else texts.UNLOCKED
    await ctx.reply(template.format(
        name=spec.name,
        actor=mention(ctx.user_id, ctx.message.from_user.first_name),
        mode=locks.MODE_LABELS.get(mode, mode),
    ))


# ------------------------------------------------------------------- الرتب

@action("promote")
async def do_promote(ctx: Ctx) -> None:
    await _rank_change(ctx, "promote")


@action("demote")
async def do_demote(ctx: Ctx) -> None:
    await _rank_change(ctx, "demote")


async def _rank_change(ctx: Ctx, op: str) -> None:
    if not await staff(ctx):
        return
    target = await require_target(ctx)
    if target is None:
        return
    tid, tname = target
    if not can_act_on(ctx, tid):
        await ctx.reply("مش ممكن تعدّل رتبتك بنفسك.")
        return
    if not await ranks.can_manage(ctx.message, ctx.user_id, tid):
        await ctx.reply(texts.RANK_PROTECTED)
        return

    rank_key = ctx.arg
    rank = ranks.RANK_BY_KEY.get(rank_key)
    if rank is None:
        await ctx.reply("رتبة غير معروفة.")
        return

    if op == "promote":
        db.set_rank(ctx.chat_id, tid, rank_key, ctx.user_id)
    else:
        db.set_rank(ctx.chat_id, tid, "", ctx.user_id)
    db.log(ctx.chat_id, op, ctx.user_id, tid, rank_key)
    # مرآة JSON: الرتبة اتغيرت
    try:
        userjson.refresh(ctx.chat_id, tid,
                         rank=rank_key if op == "promote" else "",
                         rank_label=rank.name if op == "promote" else "عضو")
    except Exception:  # noqa: BLE001  (الملف مش هيوقف أي حاجة)
        pass
    await ctx.reply(texts.RANK_DONE[op].format(
        target=mention(tid, tname),
        rank=rank.name,
        actor=mention(ctx.user_id, ctx.message.from_user.first_name),
        count="",
    ))


@action("clear")
async def do_clear_rank(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    rank = ranks.RANK_BY_KEY.get(ctx.arg)
    if rank is None:
        await ctx.reply("رتبة غير معروفة.")
        return
    count = db.clear_rank(ctx.chat_id, rank.key)
    db.log(ctx.chat_id, "clear_rank", ctx.user_id, detail=rank.key)
    await ctx.reply(texts.RANK_DONE["clear"].format(
        rank=rank.name, count=count, target="", actor=""))


@action("clear_all")
async def do_clear_all_ranks(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    total = 0
    for r in ranks.RANKS:
        if r.key != "owner":
            total += db.clear_rank(ctx.chat_id, r.key)
    await ctx.reply(texts.RANK_DONE["clear_all"].format(count=total))


@action("show")
async def do_show_rank(ctx: Ctx) -> None:
    rank = ranks.RANK_BY_KEY.get(ctx.arg)
    if rank is None:
        return
    ids = db.rank_list(ctx.chat_id, rank.key)
    if not ids:
        await ctx.reply(f"قائمة {rank.name}: فاضية.")
        return
    lines = [f"<b>{rank.name}</b> ({len(ids)})"]
    for uid in ids[:50]:
        lines.append(f"• {mention(uid, name_of(uid))} — <code>{uid}</code>")
    if len(ids) > 50:
        lines.append(f"… و{len(ids) - 50} كمان")
    await ctx.reply("\n".join(lines))


@action("myrank")
async def do_myrank(ctx: Ctx) -> None:
    lvl = await ranks.effective_level(ctx.message, ctx.user_id)
    key = ranks.key_for_level(lvl)
    await ctx.reply(f"رتبتك: <b>{ranks.name_of(key)}</b>\nالمستوى: <code>{lvl}</code>")


@action("hisrank")
async def do_hisrank(ctx: Ctx) -> None:
    target = await require_target(ctx)
    if target is None:
        return
    tid, tname = target
    lvl = await ranks.effective_level(ctx.message, tid)
    await ctx.reply(f"رتبة {mention(tid, tname)}: <code>{lvl}</code>")


@action("whois")
async def do_whois(ctx: Ctx) -> None:
    target = await require_target(ctx)
    if target is None:
        return
    tid, tname = target
    status = await ranks.telegram_status(ctx.message, tid)
    bot_rank = db.rank_of(ctx.chat_id, tid) or "—"
    msgs = db.messages_count(ctx.chat_id, tid)
    row = db.one("SELECT username FROM users WHERE user_id=?", (tid,))
    username = f"@{row['username']}" if row and row["username"] else "—"
    await ctx.reply(
        f"<b>{tname}</b>\n"
        f" الايدي: <code>{tid}</code>\n"
        f" المعرف: {username}\n"
        f" حالة تيليجرام: {status}\n"
        f" رتبة البوت: {ranks.name_of(bot_rank) if bot_rank != '—' else '—'}\n"
        f" رسايله هنا: <code>{msgs}</code>"
    )


# --------------------------------------------------------------- الحظر/الكتم

@action("ban")
async def do_ban(ctx: Ctx) -> None:
    await _moderate(ctx, "ban")


@action("unban")
async def do_unban(ctx: Ctx) -> None:
    await _moderate(ctx, "unban")


@action("mute")
async def do_mute(ctx: Ctx) -> None:
    await _moderate(ctx, "mute")


@action("unmute")
async def do_unmute(ctx: Ctx) -> None:
    await _moderate(ctx, "unmute")


@action("restrict")
async def do_restrict(ctx: Ctx) -> None:
    await _moderate(ctx, "restrict")


@action("unrestrict")
async def do_unrestrict(ctx: Ctx) -> None:
    await _moderate(ctx, "unrestrict")


@action("kick")
async def do_kick(ctx: Ctx) -> None:
    await _moderate(ctx, "kick")


async def delete_replied(ctx: Ctx, target_id: int) -> None:
    """بيمسح رسالة العضو اللي اتكتم عليها فورًا (الأمر بيكون رد على رسالته)."""
    replied = getattr(ctx.message, "reply_to_message", None)
    if replied is None or replied.from_user is None:
        return
    if replied.from_user.id != target_id:
        return
    try:
        await ctx.bot.delete_message(ctx.chat_id, replied.message_id)
    except Exception as exc:  # noqa: BLE001
        log.info("delete muted message failed (%s)", exc)


async def _moderate(ctx: Ctx, op: str) -> None:
    if not ctx.is_group:
        return
    if not await staff(ctx):
        return
    target = await require_target(ctx)
    if target is None:
        return
    tid, tname = target
    if not can_act_on(ctx, tid):
        await ctx.reply("مش ممكن تنفذ ده على نفسك.")
        return
    import devpanel
    blocked = devpanel.punish_block(op, ctx.user_id, tid)
    if blocked:
        await ctx.reply(blocked)
        return
    if not await ranks.can_manage(ctx.message, ctx.user_id, tid):
        await ctx.reply(texts.RANK_PROTECTED)
        return

    bot, chat_id = ctx.bot, ctx.chat_id
    who = mention(tid, tname)
    try:
        if op == "ban":
            await bot.ban_chat_member(chat_id, tid)
            db.add_to_list(chat_id, tid, "banned")
            await ctx.reply(f"تم حظر {who}")
        elif op == "unban":
            await bot.unban_chat_member(chat_id, tid)
            db.remove_from_list(chat_id, tid, "banned")
            await ctx.reply(f"تم فك الحظر عن {who}")
        elif op == "mute":
            # الكتم = قايمة المكتومين: كل رسالة يبعتها بتتحذف فورًا
            db.add_mute(chat_id, tid)
            await delete_replied(ctx, tid)
            await ctx.reply(f"تم كتم {who}")
        elif op == "unmute":
            db.remove_from_list(chat_id, tid, "muted")
            await ctx.reply(f"تم فك الكتم عن {who}")
        elif op == "restrict":
            # التقييد = صلاحيات مقفولة في تيليجرام (أمر منفصل عن الكتم)
            await bot.restrict_chat_member(
                chat_id, tid, ChatPermissions(can_send_messages=False))
            db.add_to_list(chat_id, tid, "restricted")
            await delete_replied(ctx, tid)
            await ctx.reply(f"تم تقييد {who}")
        elif op == "unrestrict":
            await bot.restrict_chat_member(
                chat_id, tid,
                ChatPermissions(can_send_messages=True, can_send_media_messages=True,
                                can_send_other_messages=True,
                                can_add_web_page_previews=True),
            )
            db.remove_from_list(chat_id, tid, "restricted")
            await ctx.reply(f"تم فك التقييد عن {who}")
        elif op == "kick":
            await bot.ban_chat_member(chat_id, tid)
            await bot.unban_chat_member(chat_id, tid)
            await ctx.reply(f"تم طرد {who}")
    except Exception as exc:  # noqa: BLE001
        log.warning("moderate %s failed: %s", op, exc)
        await ctx.reply(await mod_reason(ctx.bot, ctx.chat_id, exc,
                                         "can_restrict_members", tid))
        return
    db.log(ctx.chat_id, op, ctx.user_id, tid)


@action("timed_mute")
async def do_timed_mute(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    target = await require_target(ctx)
    if target is None:
        return
    tid, tname = target
    import devpanel
    blocked = devpanel.punish_block("mute", ctx.user_id, tid)
    if blocked:
        await ctx.reply(blocked)
        return
    minutes = _minutes(ctx.text)
    db.add_mute(ctx.chat_id, tid, minutes)
    await delete_replied(ctx, tid)
    await ctx.reply(f"تم كتم {mention(tid, tname)} لمدة {minutes} دقيقة.")


@action("timed_restrict")
async def do_timed_restrict(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    target = await require_target(ctx)
    if target is None:
        return
    tid, tname = target
    import devpanel
    blocked = devpanel.punish_block("restrict", ctx.user_id, tid)
    if blocked:
        await ctx.reply(blocked)
        return
    minutes = _minutes(ctx.text)
    try:
        from datetime import datetime, timedelta, timezone
        until = datetime.now(timezone.utc) + timedelta(minutes=minutes)
        await ctx.bot.restrict_chat_member(
            ctx.chat_id, tid, ChatPermissions(can_send_messages=False),
            until_date=until)
        db.add_to_list(ctx.chat_id, tid, "restricted", f"{minutes}m")
        await delete_replied(ctx, tid)
        await ctx.reply(f"تم تقييد {mention(tid, tname)} لمدة {minutes} دقيقة.")
    except Exception as exc:  # noqa: BLE001
        log.warning("timed_restrict failed: %s", exc)
        await ctx.reply(await mod_reason(ctx.bot, ctx.chat_id, exc,
                                         "can_restrict_members", tid))


def _minutes(text: str) -> int:
    """المدة بالدقايق من نص الأمر (افتراضي 60، بحد أقصى أسبوع)."""
    digits = "".join(ch for ch in text if ch.isdigit())
    minutes = int(digits) if digits else 60
    return max(1, min(minutes, 10080))


# ------------------------------------------------------------------ القوايم

_LIST_NAMES = {
    "banned": "المحظورين",
    "muted": "المكتومين",
    "restricted": "المقيدين",
    "block": "قائمة المنع",
}


@action("list_banned")
async def l_banned(ctx: Ctx) -> None:
    await _show_list(ctx, "banned")


@action("list_muted")
async def l_muted(ctx: Ctx) -> None:
    await _show_list(ctx, "muted")


@action("list_restricted")
async def l_restricted(ctx: Ctx) -> None:
    await _show_list(ctx, "restricted")


@action("list_block")
async def l_block(ctx: Ctx) -> None:
    await _show_list(ctx, "block")


async def _show_list(ctx: Ctx, kind: str) -> None:
    ids = db.get_list(ctx.chat_id, kind)
    title = _LIST_NAMES.get(kind, kind)
    if not ids:
        await ctx.reply(f"{title}: فاضية.")
        return
    lines = [f"<b>{title}</b> ({len(ids)})"]
    for uid in ids[:50]:
        lines.append(f"• {mention(uid, name_of(uid))} — <code>{uid}</code>")
    if len(ids) > 50:
        lines.append(f"… و{len(ids) - 50} كمان")
    await ctx.reply("\n".join(lines))


@action("clear_banned")
async def c_banned(ctx: Ctx) -> None:
    await _clear_list(ctx, "banned")


@action("clear_muted")
async def c_muted(ctx: Ctx) -> None:
    await _clear_list(ctx, "muted")


@action("clear_restricted")
async def c_restricted(ctx: Ctx) -> None:
    await _clear_list(ctx, "restricted")


@action("clear_block")
async def c_block(ctx: Ctx) -> None:
    await _clear_list(ctx, "block")


async def _clear_list(ctx: Ctx, kind: str) -> None:
    if not await staff(ctx):
        return
    n = db.clear_list(ctx.chat_id, kind)
    await ctx.reply(f"تم مسح {_LIST_NAMES.get(kind, kind)} — العدد: {n}")


@action("block")
async def do_block(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    target = await require_target(ctx)
    if target is None:
        return
    tid, tname = target
    db.add_to_list(ctx.chat_id, tid, "block")
    try:
        await ctx.message.delete()
        await ctx.bot.ban_chat_member(ctx.chat_id, tid)
        await ctx.bot.unban_chat_member(ctx.chat_id, tid)
    except Exception:  # noqa: BLE001
        pass
    await ctx.reply(f"{mention(tid, tname)} اتضاف لقائمة المنع واتطرد.")


@action("unblock")
async def do_unblock(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    target = await require_target(ctx)
    if target is None:
        return
    tid, tname = target
    db.remove_from_list(ctx.chat_id, tid, "block")
    await ctx.reply(f"{mention(tid, tname)} اتشال من قائمة المنع.")


@action("pin")
async def do_pin(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    rt = ctx.message.reply_to_message
    if rt is None:
        await ctx.reply(texts.NEED_REPLY)
        return
    try:
        await ctx.bot.pin_chat_message(ctx.chat_id, rt.message_id,
                                       disable_notification=True)
        await ctx.reply("تم التثبيت.")
    except Exception as exc:  # noqa: BLE001
        log.warning("pin failed: %s", exc)
        await ctx.reply(await mod_reason(ctx.bot, ctx.chat_id, exc,
                                         "can_pin_messages"))


@action("unpin")
async def do_unpin(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    rt = ctx.message.reply_to_message
    try:
        await ctx.bot.unpin_chat_message(
            ctx.chat_id, rt.message_id if rt else None)
        await ctx.reply("تم إلغاء التثبيت.")
    except Exception as exc:  # noqa: BLE001
        log.warning("unpin failed: %s", exc)
        await ctx.reply(await mod_reason(ctx.bot, ctx.chat_id, exc,
                                         "can_pin_messages"))


@action("del")
async def do_del(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    rt = ctx.message.reply_to_message
    if rt is None:
        await ctx.reply(texts.NEED_REPLY)
        return
    try:
        await rt.delete()
        await ctx.message.delete()
    except Exception as exc:  # noqa: BLE001
        log.warning("delete failed: %s", exc)
        await ctx.reply(await mod_reason(ctx.bot, ctx.chat_id, exc,
                                         "can_delete_messages"))


@action("muteall")
async def do_muteall(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    try:
        await ctx.bot.set_chat_permissions(
            ctx.chat_id, ChatPermissions(can_send_messages=False))
        await ctx.reply("تم كتم المجموعة كلها.")
    except Exception as exc:  # noqa: BLE001
        log.warning("muteall failed: %s", exc)
        await ctx.reply(await mod_reason(ctx.bot, ctx.chat_id, exc,
                                         "can_restrict_members"))


@action("unmuteall")
async def do_unmuteall(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    try:
        await ctx.bot.set_chat_permissions(
            ctx.chat_id,
            ChatPermissions(can_send_messages=True, can_send_media_messages=True,
                            can_send_other_messages=True,
                            can_add_web_page_previews=True, can_send_polls=True))
        await ctx.reply("تم فك الكتم عن المجموعة.")
    except Exception as exc:  # noqa: BLE001
        log.warning("unmuteall failed: %s", exc)
        await ctx.reply(await mod_reason(ctx.bot, ctx.chat_id, exc,
                                         "can_restrict_members"))


@action("clear_media")
async def do_clear_media(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    rt = ctx.message.reply_to_message
    if rt is None:
        await ctx.reply("اعمل رد على أول رسالة ميديا عايز تمسحها.")
        return
    await ctx.reply("المسح بالجملة محتاج صلاحية admin في تيليجرام، "
                    "استخدم «حذف» بالرد على كل رسالة.")


@action("ban_all")
async def do_ban_all(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    await ctx.reply("حظر الجميع عملية خطيرة ومش مدعومة تلقائيًا. "
                    "استخدم «حظر» بالرد على العضو.")


@action("unban_all")
async def do_unban_all(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    n = db.clear_list(ctx.chat_id, "banned")
    await ctx.reply(f"تم مسح قائمة المحظورين ({n}).")


@action("ban_group")
async def do_ban_group(ctx: Ctx) -> None:
    from config import cfg
    if not cfg.is_owner(ctx.user_id):
        await ctx.reply("لمالك البوت بس.")
        return
    db.deactivate(ctx.chat_id)
    await ctx.reply("تم تعطيل البوت في المجموعة.")
