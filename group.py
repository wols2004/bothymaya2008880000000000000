"""الترحيب، الاشتراك الإجباري، الردود، الإذاعة، الإحصائيات، الإعدادات."""
from __future__ import annotations

import asyncio
import logging

from aiogram.types import BufferedInputFile

import cache, cards, db, keyboards, ranks, texts
from config import cfg
from helpers import Ctx, arg_after, mention, name_of, require_target, staff

log = logging.getLogger(__name__)

ACTIONS: dict[str, object] = {}


def action(name: str):
    def deco(fn):
        ACTIONS[name] = fn
        return fn
    return deco


# ------------------------------------------------------------------ الترحيب

@action("welcome_show")
async def w_show(ctx: Ctx) -> None:
    g = db.get_group(ctx.chat_id)
    state = "مفعّل" if g.get("welcome_on") else "متعطّل"
    text = g.get("welcome_text") or texts.WELCOME_DEFAULT
    await ctx.reply(
        f"<b>الترحيب</b>\nالحالة: {state}\nالنص:\n<code>{text}</code>\n\n"
        "المتغيرات: {name} {username} {id} {chat}")


@action("welcome_on")
async def w_on(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    db.set_group_field(ctx.chat_id, "welcome_on", 1)
    await ctx.reply("تم تفعيل الترحيب.")


@action("welcome_off")
async def w_off(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    db.set_group_field(ctx.chat_id, "welcome_on", 0)
    await ctx.reply("تم تعطيل الترحيب.")


@action("welcome_set")
async def w_set(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    new = ctx.rest.strip()
    if not new:
        await ctx.reply("اكتب: وضع ترحيب أهلاً {name} في {chat}")
        return
    db.set_group_field(ctx.chat_id, "welcome_text", new)
    await ctx.reply(f"تم تحديث نص الترحيب:\n<code>{new}</code>")


# ---------------------------------------------------------- الاشتراك الإجباري

@action("sub_on")
async def s_on(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    channel = db.get(0, "forcesub:channel", "") or cfg.force_sub_channel
    if not channel:
        await ctx.reply("ابعت: تعيين قناة الاشتراك @channel")
        return
    db.set_(0, "forcesub:on", "1")
    await ctx.reply(f"تم تفعيل الاشتراك الإجباري على @{channel.lstrip('@')}")


@action("sub_off")
async def s_off(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    db.set_(0, "forcesub:on", "0")
    await ctx.reply("تم تعطيل الاشتراك الإجباري.")


@action("sub_show")
async def s_show(ctx: Ctx) -> None:
    channel = db.get(0, "forcesub:channel", "") or cfg.force_sub_channel
    on = db.get(0, "forcesub:on", "1" if cfg.force_sub_channel else "0") == "1"
    await ctx.reply(
        f"<b>الاشتراك الإجباري</b>\n"
        f"الحالة: {'مفعّل ' if on else 'متعطّل '}\n"
        f"القناة: {('@' + channel.lstrip('@')) if channel else 'غير محددة'}")


@action("sub_set")
async def s_set(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    raw = ctx.rest.strip() or arg_after(ctx.message, 2)
    channel = raw.split()[0] if raw else ""
    channel = channel.lstrip("@").strip()
    if not channel:
        await ctx.reply("مثال: تعيين قناة الاشتراك @mychannel")
        return
    db.set_(0, "forcesub:channel", channel)
    db.set_(0, "forcesub:on", "1")
    await ctx.reply(f"القناة اتحددت: @{channel}\nالاشتراك الإجباري مفعّل.")


@action("sub_clear")
async def s_clear(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    db.unset(0, "forcesub:channel")
    db.set_(0, "forcesub:on", "0")
    await ctx.reply("تم مسح قناة الاشتراك وتعطيل الاشتراك الإجباري.")


# ------------------------------------------------------------------ الردود

@action("reply_add")
async def r_add(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    general = "عام" in ctx.text
    body = ctx.rest.strip()
    if not body:
        await ctx.reply("الصيغة: اضف رد <الكلمة> <الرد>")
        return
    parts = body.split(maxsplit=1)
    if len(parts) < 2:
        await ctx.reply("الصيغة: اضف رد <الكلمة> <الرد>")
        return
    trigger, response = parts[0], parts[1]
    db.add_reply(0 if general else ctx.chat_id, trigger, response)
    await ctx.reply(f"تم إضافة الرد: <code>{trigger}</code>")


@action("reply_del")
async def r_del(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    general = "عام" in ctx.text
    trigger = ctx.rest.strip()
    if not trigger:
        await ctx.reply("الصيغة: حذف رد <الكلمة>")
        return
    ok = db.del_reply(0 if general else ctx.chat_id, trigger.split()[0])
    await ctx.reply("تم الحذف." if ok else "الرد مش موجود.")


@action("reply_list")
async def r_list(ctx: Ctx) -> None:
    rows = db.list_replies(ctx.chat_id)
    if not rows:
        await ctx.reply("مفيش ردود هنا.")
        return
    lines = [f"<b>الردود</b> ({len(rows)})"]
    for row in rows[:40]:
        lines.append(f"• <code>{row['trigger']}</code> {str(row['response'])[:60]}")
    await ctx.reply("\n".join(lines))


@action("reply_clear")
async def r_clear(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    n = db.clear_replies(ctx.chat_id)
    await ctx.reply(f"تم مسح {n} رد.")


@action("greply_list")
async def gr_list(ctx: Ctx) -> None:
    rows = db.list_replies(0, general=True)
    if not rows:
        await ctx.reply("مفيش ردود عامة.")
        return
    lines = [f"<b>الردود العامة</b> ({len(rows)})"]
    for row in rows[:40]:
        lines.append(f"• <code>{row['trigger']}</code> {str(row['response'])[:60]}")
    await ctx.reply("\n".join(lines))


@action("greply_clear")
async def gr_clear(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    n = db.clear_replies(0, general=True)
    await ctx.reply(f"تم مسح {n} رد عام.")


@action("greply_add")
async def gr_add(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    body = ctx.rest.strip()
    parts = body.split(maxsplit=1)
    if len(parts) < 2:
        await ctx.reply("الصيغة: اضف رد عام <الكلمة> <الرد>")
        return
    db.add_reply(0, parts[0], parts[1])
    await ctx.reply(f"رد عام جديد: <code>{parts[0]}</code>")


@action("greply_del")
async def gr_del(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    trigger = ctx.rest.strip()
    if not trigger:
        await ctx.reply("الصيغة: حذف رد عام <الكلمة>")
        return
    ok = db.del_reply(0, trigger.split()[0])
    await ctx.reply("تم الحذف." if ok else "الرد مش موجود.")


@action("reply_on")
async def r_on(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    db.set_(ctx.chat_id, "replies:on", "1")
    cache.invalidate(f"settings:{ctx.chat_id}")
    await ctx.reply("تم تفعيل الردود.")


@action("reply_off")
async def r_off(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    db.set_(ctx.chat_id, "replies:on", "0")
    cache.invalidate(f"settings:{ctx.chat_id}")
    await ctx.reply("تم تعطيل الردود.")


# ------------------------------------------------------ الأوامر المضافة

@action("cmd_list")
async def c_list(ctx: Ctx) -> None:
    aliases = db.list_aliases(ctx.chat_id)
    rows = db.list_commands(ctx.chat_id)
    if not aliases and not rows:
        await ctx.reply("مفيش أوامر مضافة ولا أسماء بديلة.")
        return
    lines: list[str] = []
    if aliases:
        lines.append(f"<b>أسماء بديلة</b> ({len(aliases)})")
        for row in aliases[:40]:
            lines.append(f"• <code>{row['alias']}</code> <code>{row['target']}</code>")
    if rows:
        if lines:
            lines.append("")
        lines.append(f"<b>أوامر مضافة</b> ({len(rows)})")
        for row in rows[:40]:
            lines.append(f"• <code>{row['trigger']}</code>")
    await ctx.reply("\n".join(lines))


@action("cmd_clear")
async def c_clear(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    rows = db.list_commands(ctx.chat_id)
    aliases = db.clear_aliases(ctx.chat_id)
    db.execute("DELETE FROM custom_commands WHERE chat_id=?", (ctx.chat_id,))
    await ctx.reply(f"تم مسح {len(rows)} أمر مضاف و{aliases} اسم بديل.")


@action("cmd_edit")
async def c_edit(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    import aliasflow

    body = ctx.rest.strip()
    head, _, tail = body.partition(" ")

    # حذف: بيشيل الاسم البديل أو الأمر المضاف
    if ctx.text.strip().startswith("حذف"):
        if not body:
            await ctx.reply("الصيغة: حذف امر <الكلمة>")
            return
        if db.del_alias(ctx.chat_id, head):
            await ctx.reply(f"تم حذف الاسم البديل <code>{head}</code>.")
        elif db.del_command(ctx.chat_id, head):
            await ctx.reply(f"تم حذف الأمر المضاف <code>{head}</code>.")
        else:
            await ctx.reply("مفيش أمر مضاف ولا اسم بديل بالكلمة دي.")
        return

    # «اضف امر» لوحده -> حوار الخطوتين (اسم بديل لأمر موجود)
    if not body:
        aliasflow.start(ctx.chat_id, ctx.user_id)
        await ctx.reply(texts.ALIAS_ASK_OLD)
        return

    # «اضف امر <كلمة>» بس -> الصيغة
    if not tail.strip():
        await ctx.reply(texts.CMD_FORMULA)
        return

    # «اضف امر <كلمة> <رد>» -> أمر مضاف برد ثابت (زي الأول)
    from dispatch import INDEX, normalize

    word = normalize(head)
    if INDEX.get(word) is not None or db.get_alias(ctx.chat_id, word):
        await ctx.reply(
            f"«{word}» أمر موجود بالفعل في البوت .\n"
            "عشان تعمل له اسم بديل اكتب «اضف امر» لوحده وامشي بالخطوتين .")
        return
    db.add_command(ctx.chat_id, head, tail.strip())
    await ctx.reply(f"أمر جديد: <code>{head}</code>")


# ------------------------------------------------------------------ الإذاعة

@action("broadcast")
async def b_all(ctx: Ctx) -> None:
    await _broadcast(ctx, mode="text")


@action("broadcast_forward")
async def b_forward(ctx: Ctx) -> None:
    await _broadcast(ctx, mode="forward")


@action("broadcast_private")
async def b_private(ctx: Ctx) -> None:
    await _broadcast(ctx, mode="private")


async def _broadcast(ctx: Ctx, mode: str) -> None:
    if not cfg.is_owner(ctx.user_id):
        await ctx.reply("الإذاعة لمالك البوت بس.")
        return
    text = ctx.rest.strip()
    if mode != "forward" and not text:
        await ctx.reply("اكتب: اذاعه <النص>")
        return
    if mode == "private":
        rows = db.q("SELECT user_id FROM users")
        targets = [int(r["user_id"]) for r in rows]
    else:
        rows = db.active_groups()
        targets = [int(r["chat_id"]) for r in rows]

    await ctx.reply(texts.BROADCAST_START.format(count=len(targets)))
    ok = fail = 0
    for tid in targets:
        try:
            if mode == "forward":
                await ctx.bot.copy_message(tid, ctx.chat_id, ctx.message.message_id)
            else:
                await ctx.bot.send_message(tid, text)
            ok += 1
        except Exception:  # noqa: BLE001
            fail += 1
        await asyncio.sleep(0.05)
    await ctx.reply(texts.BROADCAST_DONE.format(ok=ok, fail=fail))


# --------------------------------------------------------------- الإحصائيات

def build_stats(chat_id: int) -> str:
    on_locks = sum(
        1 for k, v in db.all_settings(chat_id).items()
        if k.startswith("lock:") and v.startswith("on"))
    return texts.STATS.format(
        groups=len(db.active_groups()),
        total=len(db.all_groups()),
        users=int(db.scalar("SELECT count(*) FROM users", (), 0)),
        locks=on_locks,
        messages=db.counter(chat_id, "messages"),
    )


@action("stats")
async def a_stats(ctx: Ctx) -> None:
    await ctx.reply(build_stats(ctx.chat_id))


@action("groups")
async def a_groups(ctx: Ctx) -> None:
    rows = db.active_groups()
    if not rows:
        await ctx.reply("مفيش مجموعات مفعّلة.")
        return
    lines = [f"<b>المجموعات</b> ({len(rows)})"]
    for r in rows[:40]:
        lines.append(f"• {r['title'] or 'بدون اسم'} — <code>{r['chat_id']}</code>")
    await ctx.reply("\n".join(lines))


@action("members")
async def a_members(ctx: Ctx) -> None:
    if not ctx.is_group:
        await ctx.reply("الأمر ده جوه المجموعة.")
        return
    try:
        n = await ctx.bot.get_chat_member_count(ctx.chat_id)
    except Exception:  # noqa: BLE001
        n = 0
    await ctx.reply(f"عدد الأعضاء: <code>{n}</code>")


@action("mediacount")
async def a_mediacount(ctx: Ctx) -> None:
    await ctx.reply(f"رسايل المجموعة: <code>{db.counter(ctx.chat_id, 'messages')}</code>")


@action("mymessages")
async def a_mymessages(ctx: Ctx) -> None:
    n = db.messages_count(ctx.chat_id, ctx.user_id)
    await ctx.reply(f"رسايلك هنا: <code>{n}</code>")


@action("mycontacts")
async def a_mycontacts(ctx: Ctx) -> None:
    n = db.messages_count(ctx.chat_id, ctx.user_id)
    await ctx.reply(f"نشاطك في المجموعة: <code>{n}</code> رسالة")


# ------------------------------------------------------------------ معلومات

@action("id")
async def a_id(ctx: Ctx) -> None:
    """كارت الايدي: صورة البروفايل + المعلومات بالعربي + زرار تفاعل."""
    rt = ctx.message.reply_to_message
    user = rt.from_user if (rt and rt.from_user) else ctx.message.from_user
    if user is None:
        return
    chat_rank = db.rank_of(ctx.chat_id, user.id) if ctx.is_group else ""
    status = await ranks.telegram_status(ctx.message, user.id) if ctx.is_group else "member"
    rank = cards.rank_label(chat_rank, status)
    msgs = db.messages_count(ctx.chat_id, user.id) if ctx.is_group else 0
    await cards.send_card(
        ctx.bot, ctx.message, user,
        ctx.message.chat.title or "المجموعة",
        rank, msgs,
    )


@action("set_react_emoji")
async def a_set_react_emoji(ctx: Ctx) -> None:
    """اضف تفاعل <ايموجي> — بيغيّر إيموجي زرار الكارت لكل الناس."""
    if not await staff(ctx):
        return
    value = ctx.rest.strip().split()[0] if ctx.rest.strip() else ""
    if not cards.is_single_emoji(value):
        await ctx.reply("اكتب إيموجي واحد بس. مثال: <code>اضف تفاعل </code>")
        return
    cards.set_emoji(value)
    db.set_(0, "react_emoji_by", str(ctx.user_id))
    await ctx.reply(f"زرار التفاعل بقى: {value}\nهيتغير في الكروت الجديدة "
                    f"وفي أي كارت قديم أول ما زراره يتحدث.")


@action("grouplink")
async def a_grouplink(ctx: Ctx) -> None:
    if not ctx.is_group:
        return
    try:
        link = await ctx.bot.export_chat_invite_link(ctx.chat_id)
        await ctx.reply(f"رابط المجموعة:\n{link}")
    except Exception:  # noqa: BLE001
        await ctx.reply("محتاج صلاحية إنشاء رابط دعوة.")


@action("delink")
async def a_delink(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    try:
        link = await ctx.bot.export_chat_invite_link(ctx.chat_id)
        await ctx.bot.revoke_chat_invite_link(ctx.chat_id, link)
        await ctx.reply("تم إبطال الرابط القديم وإنشاء غيره.")
    except Exception:  # noqa: BLE001
        await ctx.reply("محتاج صلاحية إدارة الروابط.")


@action("rules")
async def a_rules(ctx: Ctx) -> None:
    text = db.get_group(ctx.chat_id).get("rules_text") or ""
    await ctx.reply(f"<b>القوانين</b>\n{text}" if text else "مفيش قوانين متسجلة.")


@action("rules_set")
async def a_rules_set(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    body = ctx.rest.strip()
    if not body:
        await ctx.reply("اكتب: ضع قوانين <النص>")
        return
    db.set_group_field(ctx.chat_id, "rules_text", body)
    await ctx.reply("تم حفظ القوانين.")


@action("rules_clear")
async def a_rules_clear(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    db.set_group_field(ctx.chat_id, "rules_text", "")
    await ctx.reply("تم مسح القوانين.")


@action("mytitle")
async def a_mytitle(ctx: Ctx) -> None:
    try:
        member = await ctx.bot.get_chat_member(ctx.chat_id, ctx.user_id)
        title = getattr(member, "custom_title", None) or "مفيش"
        await ctx.reply(f"لقبك: {title}")
    except Exception:  # noqa: BLE001
        await ctx.reply("مش قادر أجيب اللقب.")


@action("histitle")
async def a_histitle(ctx: Ctx) -> None:
    target = await require_target(ctx)
    if target is None:
        return
    tid, tname = target
    try:
        member = await ctx.bot.get_chat_member(ctx.chat_id, tid)
        title = getattr(member, "custom_title", None) or "مفيش"
        await ctx.reply(f"لقب {mention(tid, tname)}: {title}")
    except Exception:  # noqa: BLE001
        await ctx.reply("مش قادر أجيب اللقب.")


@action("myphoto")
async def a_myphoto(ctx: Ctx) -> None:
    try:
        photos = await ctx.bot.get_user_profile_photos(ctx.user_id, limit=1)
        if not photos.total_count:
            await ctx.reply("مفيش صورة بروفايل.")
            return
        await ctx.bot.send_photo(
            ctx.chat_id, photos.photos[0][-1].file_id,
            caption=f"صورة {mention(ctx.user_id, ctx.message.from_user.first_name)}")
    except Exception:  # noqa: BLE001
        await ctx.reply("مش قادر أجيب الصورة.")


# ------------------------------------------------------------- إعدادات البوت

@action("set_name")
async def s_name(ctx: Ctx) -> None:
    from helpers import owner_only
    if not await owner_only(ctx):
        return
    name = ctx.rest.strip()
    if not name:
        await ctx.reply("اكتب: وضع اسم <الاسم>")
        return
    try:
        await ctx.bot.set_my_name(name[:64])
        await ctx.reply(f"اسم البوت بقى: {name[:64]}")
    except Exception:  # noqa: BLE001
        await ctx.reply("مش قادر أغير الاسم.")


@action("set_desc")
async def s_desc(ctx: Ctx) -> None:
    from helpers import owner_only
    if not await owner_only(ctx):
        return
    desc = ctx.rest.strip()
    if not desc:
        await ctx.reply("اكتب: وضع وصف <الوصف>")
        return
    try:
        await ctx.bot.set_my_description(desc[:512])
        await ctx.reply("تم تحديث الوصف.")
    except Exception:  # noqa: BLE001
        await ctx.reply("مش قادر أغير الوصف.")


@action("set_photo")
async def s_photo(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    rt = ctx.message.reply_to_message
    photo = None
    if rt and rt.photo:
        photo = rt.photo[-1]
    elif ctx.message.photo:
        photo = ctx.message.photo[-1]
    if photo is None:
        await ctx.reply("اعمل رد على صورة عايز تحطها.")
        return
    try:
        buf = await ctx.bot.download(photo)
        await ctx.bot.set_chat_photo(
            ctx.chat_id,
            photo=BufferedInputFile(buf.read(), filename="photo.jpg"))
        await ctx.reply("تم تغيير صورة المجموعة.")
    except Exception:  # noqa: BLE001
        await ctx.reply("محتاج صلاحية تغيير معلومات المجموعة.")


@action("del_photo")
async def s_del_photo(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    try:
        await ctx.bot.delete_chat_photo(ctx.chat_id)
        await ctx.reply("تم حذف صورة المجموعة.")
    except Exception:  # noqa: BLE001
        await ctx.reply("محتاج صلاحية تغيير معلومات المجموعة.")


@action("set_cliche")
async def s_cliche(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    body = ctx.rest.strip()
    if not body:
        await ctx.reply("اكتب: وضع كلايش <النص>")
        return
    db.set_(ctx.chat_id, "cliche", body)
    await ctx.reply("تم حفظ الكليشة.")


@action("dev_sig")
async def s_dev_sig(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    body = ctx.rest.strip()
    if not body:
        await ctx.reply("اكتب: تغير كليشة مطور <النص>")
        return
    db.set_(ctx.chat_id, "dev_sig", body)
    await ctx.reply("تم حفظ كليشة المطور.")


@action("contact_reply")
async def s_contact_reply(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    body = ctx.rest.strip()
    if not body:
        await ctx.reply("اكتب: تعين رد التواصل <النص>")
        return
    db.set_(ctx.chat_id, "contact_reply", body)
    await ctx.reply("تم حفظ رد التواصل.")


@action("contact_reply_clear")
async def s_contact_clear(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    db.unset(ctx.chat_id, "contact_reply")
    await ctx.reply("تم حذف رد التواصل.")


@action("start_msg")
async def s_start_msg(ctx: Ctx) -> None:
    body = ctx.rest.strip()
    if body:
        if not await staff(ctx):
            return
        db.set_(ctx.chat_id, "start_msg", body)
        await ctx.reply("تم حفظ رسالة البداية.")
        return
    text = db.get(ctx.chat_id, "start_msg", "")
    await ctx.reply(f"رسالة البداية:\n{text}" if text else "مفيش رسالة بداية مخصصة.")


@action("toggle")
async def a_toggle(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    raw = ctx.arg
    off = raw.startswith("!")
    key = raw[1:] if off else raw
    on = not off
    db.set_(ctx.chat_id, f"set:{key}", "1" if on else "0")
    cache.invalidate(f"settings:{ctx.chat_id}")
    label = {"id_enabled": "الايدي", "search": "البحث", "decoration": "الزخرفة",
             "rules_on": "القوانين", "auto_kick": "الطرد", "selfkick": "اطردني",
             "tafaal": "تفال", "hina": "هينه", "songs": "الأغاني",
             "games": "الألعاب", "notify": "التنبيه", "contact": "التواصل",
             "download": "التحميل", "verify": "التحقق", "join_gate": "الدخول",
             "formats": "الصيغ", "link_perm": "الروابط", "service_keep": "الإشعارات",
             "inline_on": "الانلاين", "porn_on": "الاباحي",
             "add_members": "إضافة الأعضاء", "start_msg": "رسالة البداية",
             "hashish": "التحشيش"}.get(key, key)
    await ctx.reply(f"{' تم تفعيل' if on else ' تم تعطيل'} {label}.")


@action("delete_account")
async def a_delete_account(ctx: Ctx) -> None:
    db.execute("DELETE FROM members WHERE user_id=?", (ctx.user_id,))
    db.execute("DELETE FROM users WHERE user_id=?", (ctx.user_id,))
    await ctx.reply("تم حذف بياناتك من البوت.")


# ------------------------------------------------ اسم ووصف المجموعة (ضع اسم)

@action("set_group_name")
async def g_set_name(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    new = ctx.rest.strip() or arg_after(ctx.message, 2)
    if not new:
        await ctx.reply("اكتب: ضع اسم <اسم المجموعة>")
        return
    try:
        await ctx.bot.set_chat_title(ctx.chat_id, new[:128])
        await ctx.reply("تم وضع اسم للمجموعة")
    except Exception:  # noqa: BLE001
        await ctx.reply("محتاج صلاحية تغيير معلومات المجموعة.")


@action("set_group_desc")
async def g_set_desc(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    new = ctx.rest.strip() or arg_after(ctx.message, 2)
    if not new:
        await ctx.reply("اكتب: ضع وصف <وصف المجموعة>")
        return
    try:
        await ctx.bot.set_chat_description(ctx.chat_id, new[:255])
        await ctx.reply("تم وضع الوصف")
    except Exception:  # noqa: BLE001
        await ctx.reply("محتاج صلاحية تغيير معلومات المجموعة.")


# ------------------------------------------------------- تنظيف / /rmsg

@action("purge")
async def g_purge(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    digits = "".join(ch for ch in ctx.rest if ch.isdigit())
    count = int(digits) if digits else 0
    if count < 1:
        await ctx.reply("اكتب: تنظيف <العدد> (من 1 لـ 300)")
        return
    count = min(count, 300)
    last_id = ctx.message.message_id
    removed = 0
    for mid in range(last_id, last_id - count, -1):
        try:
            await ctx.bot.delete_message(ctx.chat_id, mid)
            removed += 1
        except Exception:  # noqa: BLE001
            continue
        await asyncio.sleep(0.02)
    try:
        await ctx.message.delete()
    except Exception:  # noqa: BLE001
        pass
    await ctx.reply(f"تم مسح {removed} من الرسائل")


# ------------------------------------------------------- اضف رسائل

@action("add_messages")
async def g_add_messages(ctx: Ctx) -> None:
    if not await staff(ctx):
        return
    target = await require_target(ctx)
    if target is None:
        return
    tid, tname = target
    digits = "".join(ch for ch in ctx.rest if ch.isdigit())
    amount = int(digits) if digits else 0
    if amount < 1:
        await ctx.reply("الصيغة: اضف رسائل <العدد> بالرد على العضو")
        return
    db.bump_member(ctx.chat_id, tid, amount)
    await ctx.reply(f"تم اضافة {amount} رسالة لـ {mention(tid, tname)}")
