"""أوامر الأساسية: البداية، المساعدة، اللوحة، المصدر."""
from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, Message

import cards, db, devcard, helpmenu, keyboards, onboarding, texts
from config import cfg
from helpers import Ctx, mention, staff

router = Router(name="core")

ACTIONS: dict[str, object] = {}


def action(name: str):
    def deco(fn):
        ACTIONS[name] = fn
        return fn
    return deco


@action("start")
async def cmd_start(ctx: Ctx) -> None:
    if ctx.is_group:
        if not db.is_active(ctx.chat_id):
            await ctx.reply(texts.ACTIVATION_NEEDED)
            return
        await ctx.reply(f"البوت شغال هنا.\n{texts.HELP_HEADER.format(bot=cfg.bot_name)}"
                        "اكتب «الاوامر» أو «الاعدادات».")
        return
    await send_private_start(ctx.bot, ctx.message, ctx.message.from_user)


async def private_gate_kb(missed: list[str]):
    """أزرار قنوات البوت (اسم كل قناة) + «تحقق» في الآخر."""
    from aiogram.types import InlineKeyboardButton
    from aiogram.utils.keyboard import InlineKeyboardBuilder

    import forcesub

    kb = InlineKeyboardBuilder()
    for button in forcesub.join_buttons("bot", missed):
        kb.row(button)
    kb.row(InlineKeyboardButton(text="تحقق", callback_data="sub:check"))
    return kb.as_markup()


async def send_private_start(bot, message, user) -> None:
    """بوابة الاشتراك: مفيش ترحيب غير بعد ما يتأكد إنه مشترك فعلاً."""
    import forcesub

    if cfg.is_owner(user.id):
        me = await bot.get_me()
        await onboarding.send_welcome(message, user, me.username or cfg.bot_name)
        return
    if forcesub.has_channels("bot"):
        missed = await forcesub.missing(bot, "bot", user.id)
        if missed:
            await message.answer(forcesub.PRIVATE_GATE,
                                 reply_markup=await private_gate_kb(missed))
            return
        me = await bot.get_me()
        await onboarding.send_welcome(message, user, me.username or cfg.bot_name)
        return
    if not await onboarding.is_subscribed(bot, user.id):
        await onboarding.send_gate(message)
        return
    me = await bot.get_me()
    await onboarding.send_welcome(message, user, me.username or cfg.bot_name)


@router.callback_query(F.data == "sub:check")
async def cb_sub_check(call: CallbackQuery) -> None:
    """زرار «تحقق» بعد ما يشترك: بيعيد الفحص الحقيقي ويكمل الترحيب."""
    if call.message is None:
        await call.answer()
        return
    import forcesub

    if forcesub.has_channels("bot"):
        missed = await forcesub.missing(call.bot, "bot", call.from_user.id)
        if missed:
            await call.answer("لسه مش مشترك في القناة.", show_alert=True)
            return
        forcesub.forget(call.from_user.id)
    elif not await onboarding.is_subscribed(call.bot, call.from_user.id):
        await call.answer("لسه مش مشترك في القناة.", show_alert=True)
        return
    me = await call.bot.get_me()
    try:
        await call.message.edit_text(
            onboarding.welcome_text(call.from_user.first_name),
            reply_markup=onboarding.welcome_kb(me.username or cfg.bot_name))
    except Exception:  # noqa: BLE001
        await call.message.answer(
            onboarding.welcome_text(call.from_user.first_name),
            reply_markup=onboarding.welcome_kb(me.username or cfg.bot_name))
    await call.answer("تم التحقق")


@router.callback_query(F.data.startswith("grp:verify:"))
async def cb_group_verify(call: CallbackQuery) -> None:
    """زرار «تحقق» في المجموعة: بيتأكد إن البوت أدمن وصلاحياته كاملة."""
    try:
        chat_id = int(call.data.split(":")[2])
    except (ValueError, IndexError):
        await call.answer("زرار غير معروف.")
        return
    ok, missing = await onboarding.admin_rights(call.bot, chat_id)
    if ok:
        await call.answer("البوت أدمن")
        if call.message:
            await call.message.answer(
                "مرحبا ارسل امر تفعيل لكي يتفعل")
        return
    await call.answer("ناقص: " + "، ".join(missing), show_alert=True)


@router.my_chat_member()
async def on_my_chat_member(event) -> None:
    """لما البوت يتضاف لمجموعة: نطلب رفعه أدمن بزرار تحقق."""
    status = str(getattr(event.new_chat_member, "status", ""))
    if status not in ("member", "administrator"):
        return
    chat = event.chat
    if chat.type not in ("group", "supergroup"):
        return
    name = getattr(event.from_user, "first_name", "") if event.from_user else ""
    try:
        await event.bot.send_message(
            chat.id, onboarding.admin_prompt(name),
            reply_markup=onboarding.group_admin_kb(chat.id))
    except Exception:  # noqa: BLE001
        pass


@action("help")
async def cmd_help(ctx: Ctx) -> None:
    await ctx.reply(helpmenu.main_text(), reply_markup=helpmenu.main_kb())


@router.callback_query(F.data == "h:main")
async def cb_help_main(call: CallbackQuery) -> None:
    if call.message:
        await call.message.edit_text(helpmenu.main_text(),
                                     reply_markup=helpmenu.main_kb())
    await call.answer()


@router.callback_query(F.data.startswith("h:s:"))
async def cb_help_section(call: CallbackQuery) -> None:
    key = call.data.split(":")[2]
    body = helpmenu.section_text(key)
    if body is None or call.message is None:
        await call.answer("قسم غير معروف.")
        return
    await call.message.edit_text(body, reply_markup=helpmenu.section_kb(key))
    await call.answer()


@action("devcard")
async def cmd_devcard(ctx: Ctx) -> None:
    """كارت المطور/السورس — الزرار بياخد الكلمة اللي المستخدم كتبها."""
    await devcard.send(ctx.bot, ctx.message, ctx.text)


@action("dev_set")
async def cmd_dev_set(ctx: Ctx) -> None:
    """تغيير بيانات كارت المطور: الاسم / البايو / اليوزر."""
    if not await staff(ctx):
        return
    text = (ctx.text or "").strip()
    value = ctx.rest.strip()
    if not value:
        await ctx.reply("اكتب النص بعد الأمر. مثال: وضع بايو https://example.com")
        return
    if "بايو" in text:
        devcard.set_bio(value)
        await ctx.reply(f"البايو اتخزن: {value}\n"
                        "(مش ظاهر على كارت المطور دلوقتي.)")
    elif "يوزر" in text or "معرف" in text:
        devcard.set_username(value)
        await ctx.reply(f"المعرف بقى: @{devcard.username()}")
    else:
        devcard.set_name(value)
        await ctx.reply(f"اسم المطور بقى: {value}")


@action("source")
async def cmd_source(ctx: Ctx) -> None:
    await cmd_devcard(ctx)


@action("dev")
async def cmd_dev(ctx: Ctx) -> None:
    await cmd_devcard(ctx)


@action("owner")
async def cmd_owner(ctx: Ctx) -> None:
    await cmd_devcard(ctx)


@action("activate")
async def cmd_activate(ctx: Ctx) -> None:
    if not ctx.is_group:
        await ctx.reply("التفعيل بيتم جوه المجموعة.")
        return
    db.activate(ctx.chat_id, ctx.message.chat.title or "")
    db.log(ctx.chat_id, "activate", ctx.user_id)
    await ctx.reply(texts.ACTIVATION_OK)
    # كارت معلومات المجموعة في الخاص للي فعّل
    await onboarding.send_group_info(ctx.bot, ctx.user_id, ctx.chat_id)


@action("leave")
async def cmd_leave(ctx: Ctx) -> None:
    if not ctx.is_group:
        return
    if not await staff(ctx):
        return
    await ctx.reply("مع السلامة.")
    try:
        await ctx.bot.leave_chat(ctx.chat_id)
    except Exception:  # noqa: BLE001
        pass


@action("panel")
async def cmd_panel(ctx: Ctx) -> None:
    if not ctx.is_group:
        await ctx.reply("اللوحة بتشتغل جوه المجموعة.")
        return
    if not db.is_active(ctx.chat_id):
        await ctx.reply(texts.ACTIVATION_NEEDED)
        return
    if not await staff(ctx):
        return
    await ctx.reply(
        texts.PANEL_TITLE.format(chat=ctx.message.chat.title or ctx.chat_id),
        reply_markup=keyboards.panel_home(ctx.chat_id),
    )


@action("botinfo")
async def cmd_botinfo(ctx: Ctx) -> None:
    me = await ctx.bot.get_me()
    groups = len(db.active_groups())
    await ctx.reply(
        f"<b>{me.first_name}</b>\n"
        f"المعرف: @{me.username}\n"
        f"الايدي: <code>{me.id}</code>\n"
        f"المجموعات المفعّلة: <code>{groups}</code>\n"
        f"الأوامر المسجلة: <code>{len(__import__('registry', fromlist=['TRIGGERS']).TRIGGERS)}</code>"
    )


# ------------------------------------------------------------------ callbacks

@router.callback_query(F.data == "p:home")
async def cb_home(call: CallbackQuery) -> None:
    if call.message:
        await call.message.edit_text(
            texts.PANEL_TITLE.format(chat=call.message.chat.title or ""),
            reply_markup=keyboards.panel_home(call.message.chat.id),
        )
    await call.answer()


@router.callback_query(F.data == "p:stats")
async def cb_stats(call: CallbackQuery) -> None:
    from admin import build_stats
    if call.message:
        await call.message.edit_text(build_stats(call.message.chat.id),
                                     reply_markup=keyboards.back_home())
    await call.answer()


@router.callback_query(F.data == "p:ranks")
async def cb_ranks(call: CallbackQuery) -> None:
    from ranks import RANKS
    if not call.message:
        await call.answer()
        return
    rows = []
    for r in RANKS:
        n = len(db.rank_list(call.message.chat.id, r.key))
        rows.append(f"• {r.name}: <code>{n}</code>")
    await call.message.edit_text(
        texts.PANEL_RANKS.format(rows="\n".join(rows)),
        reply_markup=keyboards.back_home())
    await call.answer()


@router.callback_query(F.data.startswith("idr:"))
async def cb_id_reaction(call: CallbackQuery) -> None:
    """دوسة على زرار التفاعل: بتزود العدّاد وبتحدث نص الزرار للكل."""
    if call.message is None:
        await call.answer()
        return
    try:
        target = int(call.data.split(":", 1)[1])
    except (ValueError, IndexError):
        await call.answer("زرار غير معروف.")
        return
    fresh, count = db.add_reaction(call.message.chat.id, call.message.message_id,
                                   call.from_user.id, target)
    emoji = cards.current_emoji()
    if not fresh:
        await call.answer(f"انت متفاعل قبل كده ({count} {emoji})")
        return
    # الزرار جوه الكارت: بنعيد بناء الرسالة الغنية بالعدد الجديد.
    # لو الكارت في وضع الصورة الواحدة، الزرار عادي وبيتحدث لوحده.
    done = await cards.refresh_rich(call.bot, call.message.chat.id,
                                    call.message.message_id, target, count)
    if not done:
        try:
            await call.message.edit_reply_markup(
                reply_markup=cards.keyboard(target, count, emoji))
        except Exception:  # noqa: BLE001  (نفس النص = تيليجرام بيرفض التعديل)
            pass
    await call.answer(f"{count} {emoji}")



@router.callback_query(F.data == "p:no")
async def cb_no(call: CallbackQuery) -> None:
    if call.message:
        await call.message.edit_text(texts.CANCELLED,
                                     reply_markup=keyboards.back_home())
    await call.answer()
