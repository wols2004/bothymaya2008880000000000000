"""الترفيه: اللعبة، الحيوانات، التحشيش، الوقت، الرياضيات، الزخرفة."""
from __future__ import annotations

import ast
import operator
import random
from datetime import datetime, timezone, timedelta

import db, game, texts
from helpers import Ctx, mention, name_of, require_target

ACTIONS: dict[str, object] = {}


def action(name: str):
    def deco(fn):
        ACTIONS[name] = fn
        return fn
    return deco


CAIRO = timezone(timedelta(hours=2))

AUDIO_CLIPS = {
    "غ3": "https://t.me/QQ7_W/242",
    "غ4": "https://t.me/QQ7_W/241",
    "غ5": "https://t.me/QQ7_W/240",
    "غ6": "https://t.me/QQ7_W/239",
    "غ7": "https://t.me/QQ7_W/237",
    "غ8": "https://t.me/QQ7_W/236",
    "غ9": "https://t.me/QQ7_W/235",
    "غ10": "https://t.me/QQ7_W/234",
    "غ11": "https://t.me/QQQ_YQ/377",
    "غ12": "https://t.me/QQQ_YQ/374",
    "غ13": "https://t.me/QQQ_YQ/373",
    "غ14": "https://t.me/QQQ_YQ/370",
    "غ15": "https://t.me/QQQ_YQ/368",
}

HASHISH = (
    "{name}، النكتة دي قديمة زي جدك.",
    "{name} بيضحك لوحده تاني.",
    "{name} اتكلم، والجروب كله سكت.",
    "{name} قال حاجة، محدش فهمها، ومحدش سأل.",
    "{name} عنده موهبة إنه يفضل يتكلم من غير ما يقول حاجة.",
    "{name} نزل دمه في الشات.",
)

QUESTIONS = (
    ("إيه أطول نهر في العالم؟", "النيل"),
    ("إيه عاصمة اليابان؟", "طوكيو"),
    ("كام عدد أيام السنة الكبيسة؟", "366"),
    ("إيه أكبر كوكب في المجموعة الشمسية؟", "المشتري"),
    ("مين كتب «الحرافيش»؟", "نجيب محفوظ"),
    ("إيه الرمز الكيميائي للذهب؟", "Au"),
    ("في أي قارة تقع مصر؟", "أفريقيا"),
    ("كام لاعب في فريق كرة القدم؟", "11"),
)

MEANINGS = {
    "الحب": "شعور بيخليك تفكر في حد أكتر من نفسك.",
    "الصداقة": "إنك تلاقي حد يحتملك من غير مقابل.",
    "الوفاء": "إنك تفضل زي ما انت مع اللي بيحبك.",
    "الصبر": "إنك تستحمل عشان توصل.",
    "الطموح": "إنك تحلم بحاجة وتشتغل عليها.",
    "الوقت": "الحاجة الوحيدة اللي مش بترجع.",
}

INSULTS = (
    "{name}، كلامك ده محتاج ترجمة.",
    "{name} بيتكلم، والدنيا بتسمع.",
    "{name}، خليك في حالك أحسن.",
    "{name} عنده رأي، ومحدش طلبه.",
)


# ------------------------------------------------------------------ اللعبة

@action("game_start")
async def g_start(ctx: Ctx) -> None:
    if not ctx.is_group:
        await ctx.reply("اللعبة بتشتغل جوه المجموعة.")
        return
    if db.get(ctx.chat_id, "set:games", "1") != "1":
        await ctx.reply("الألعاب متعطلة هنا.")
        return
    answer = game.start(ctx.chat_id)
    if answer is None:
        await ctx.reply("فيه جولة شغالة بالفعل.")
        return
    await ctx.reply(f"أسرع واحد يكتب: <code>{answer}</code>\nعندك 60 ثانية.")


@action("points")
async def g_points(ctx: Ctx) -> None:
    pts = db.counter(ctx.chat_id, f"points:{ctx.user_id}")
    await ctx.reply(f"نقاطك: <code>{pts}</code>")


@action("points_sell")
async def g_sell(ctx: Ctx) -> None:
    """بيع نقاطي / بيع نقودي <عدد> — تخصم نقاط وتزود التفاعل 5 لكل نقطة."""
    pts = db.counter(ctx.chat_id, f"points:{ctx.user_id}")
    if pts < 1:
        await ctx.reply("مفيش نقاط تبيعها.")
        return
    digits = "".join(ch for ch in ctx.rest if ch.isdigit())
    amount = int(digits) if digits else 0
    if amount < 1 or amount > 300:
        await ctx.reply("اكتب: بيع نقاطي <عدد> (من 1 لـ 300)")
        return
    amount = min(amount, pts)
    db.bump_counter(ctx.chat_id, f"points:{ctx.user_id}", -amount)
    db.bump_member(ctx.chat_id, ctx.user_id, amount * 5)
    await ctx.reply(
        f"تم خصم ~ {{ {amount} }} من مجوهراتك\n"
        f" وتم زيادة تفاعلك بـ {amount * 5} رسالة")


# --------------------------------------------------------------- الحيوانات

@action("pet_up")
async def p_up(ctx: Ctx) -> None:
    target = await require_target(ctx)
    if target is None:
        return
    tid, tname = target
    db.set_(ctx.chat_id, f"pet:{ctx.arg}", str(tid))
    await ctx.reply(f"{mention(tid, tname)} بقى «{ctx.arg}» بتاعك")


@action("pet_down")
async def p_down(ctx: Ctx) -> None:
    target = await require_target(ctx)
    if target is None:
        return
    tid, tname = target
    db.set_(ctx.chat_id, f"pet:{ctx.arg}", "")
    await ctx.reply(f"{mention(tid, tname)} خرج من «{ctx.arg}»")


@action("pet_del")
async def p_del(ctx: Ctx) -> None:
    db.unset(ctx.chat_id, f"pet:{ctx.arg}")
    await ctx.reply(f"تم حذف «{ctx.arg}» من المجموعة.")


@action("pet_show")
async def p_show(ctx: Ctx) -> None:
    holder = db.get(ctx.chat_id, f"pet:{ctx.arg}", "")
    if not holder:
        await ctx.reply(f"مفيش «{ctx.arg}» هنا.")
        return
    await ctx.reply(f"«{ctx.arg}»: {mention(int(holder), name_of(int(holder)))}")


@action("pet_clear_all")
async def p_clear(ctx: Ctx) -> None:
    from registry_fun import PETS
    for name in PETS:
        db.unset(ctx.chat_id, f"pet:{name}")
    await ctx.reply("تم تنزيل الكل.")


# ------------------------------------------------------------------ ترفيه

@action("hashish")
async def f_hashish(ctx: Ctx) -> None:
    name = mention(ctx.user_id, ctx.message.from_user.first_name)
    await ctx.reply(random.choice(HASHISH).format(name=name))


@action("insult")
async def f_insult(ctx: Ctx) -> None:
    rt = ctx.message.reply_to_message
    if rt and rt.from_user:
        name = mention(rt.from_user.id, rt.from_user.full_name)
    else:
        name = mention(ctx.user_id, ctx.message.from_user.first_name)
    await ctx.reply(random.choice(INSULTS).format(name=name))


@action("games")
async def f_games(ctx: Ctx) -> None:
    await ctx.reply(
        "<b>الألعاب</b>\n"
        "• <code>سمايل</code> — جولة إيموجي\n"
        "• <code>لعبة</code> — جولة كلمات\n"
        "• <code>نقاطي</code> — نقاطك\n"
        "• <code>بيع نقاطي</code> — تحويل النقاط لتفاعل\n"
        "• <code>رفع كلب / حمار / زوجتي</code> — رتب ترفيهية")


@action("questions")
async def f_questions(ctx: Ctx) -> None:
    q, a = random.choice(QUESTIONS)
    await ctx.reply(f"{q}\n\n<i>الإجابة: {a}</i>")


@action("math")
async def f_math(ctx: Ctx) -> None:
    expr = (ctx.rest or "").strip()
    if not expr:
        await ctx.reply("اكتب: الرياضيات 12*8")
        return
    value = _safe_eval(expr)
    if value is None:
        await ctx.reply("مش قادر أحسب التعبير ده.")
        return
    await ctx.reply(f"<code>{expr}</code> = <b>{value}</b>")


_BIN = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod,
    ast.FloorDiv: operator.floordiv,
}


def _safe_eval(expr: str):
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError:
        return None

    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
            return _BIN[type(node.op)](walk(node.left), walk(node.right))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -walk(node.operand)
        raise ValueError

    try:
        return walk(tree)
    except Exception:  # noqa: BLE001
        return None


@action("time")
async def f_time(ctx: Ctx) -> None:
    now = datetime.now(CAIRO)
    days = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
    await ctx.reply(
        f"<b>الوقت</b>\n"
        f" {now.strftime('%H:%M:%S')}\n"
        f" {days[now.weekday()]}\n"
        f" {now.strftime('%Y-%m-%d')}")


@action("meanings")
async def f_meanings(ctx: Ctx) -> None:
    word = (ctx.rest or "").strip()
    if word and word in MEANINGS:
        await ctx.reply(f"<b>{word}</b>: {MEANINGS[word]}")
        return
    lines = ["<b>المعاني</b>"]
    for w, m in MEANINGS.items():
        lines.append(f"• <b>{w}</b>: {m}")
    await ctx.reply("\n".join(lines))


@action("flip")
async def f_flip(ctx: Ctx) -> None:
    body = (ctx.rest or "").strip()
    if not body:
        await ctx.reply("اكتب: عكس <نص>")
        return
    await ctx.reply("" + body[::-1])


@action("decorate")
async def f_decorate(ctx: Ctx) -> None:
    body = (ctx.rest or "").strip()
    if not body:
        await ctx.reply("اكتب: زخرفة <نص>")
        return
    marks = "٭•"
    decorated = " ".join(f"{m}{ch}" for ch, m in zip(body, (marks * 10)))
    await ctx.reply(f"{decorated}")


@action("mention_all")
async def f_mention_all(ctx: Ctx) -> None:
    from helpers import staff
    if not await staff(ctx):
        return
    body = (ctx.rest or "").strip() or "تنبيه للجميع"
    rows = db.q("SELECT user_id FROM members WHERE chat_id=? LIMIT 30", (ctx.chat_id,))
    mentions = " ".join(mention(int(r["user_id"]), name_of(int(r["user_id"])))
                        for r in rows)
    await ctx.reply(f"{body}\n\n{mentions}")


@action("audio_clip")
async def f_audio(ctx: Ctx) -> None:
    url = AUDIO_CLIPS.get(ctx.text.strip())
    if not url:
        return
    try:
        await ctx.message.reply_audio(url)
    except Exception:  # noqa: BLE001
        await ctx.reply("مش قادر أبعت المقطع.")


@action("auto_reply")
async def f_auto(ctx: Ctx) -> None:
    if db.get(ctx.chat_id, "replies:on", "1") != "1":
        return
    await ctx.reply(ctx.arg)


# ردود بتتقلب بالترتيب: كل مرة حد يكتب الكلمة، البوت يرد باللي بعدها
ROTATING: dict[str, list[str]] = {
    "bot": [
        "يارب يكون حاجه مهمه",
        "عاوز اي دلوقتي مني انت",
        "اسمي حودا يا اعمى",
        "اتفضل قول عاوز اي دلوقتي",
    ],
}


@action("auto_rotate")
async def f_rotate(ctx: Ctx) -> None:
    if db.get(ctx.chat_id, "replies:on", "1") != "1":
        return
    lines = ROTATING.get(ctx.arg) or []
    if not lines:
        return
    # العدّاد لكل مجموعة لوحده، والتزويد والقراءة في خطوة واحدة
    n = db.bump_counter_get(ctx.chat_id, f"rotate:{ctx.arg}")
    await ctx.reply(lines[(n - 1) % len(lines)])


@action("fun_generic")
async def f_generic(ctx: Ctx) -> None:
    await ctx.reply("تحت أمرك.")


@action("come_here")
async def f_come_here(ctx: Ctx) -> None:
    if not ctx.is_group:
        return
    me = await ctx.bot.get_me()
    await ctx.reply(f"موجود، لو محتاجني خاص: @{me.username}")


@action("game_word")
async def g_word(ctx: Ctx) -> None:
    """كلمة من كلمات الجولة (زي «تدان»).

    الميدلوير بيسجل النقطة لو الجولة شغالة والإجابة صح، فمفيش رد هنا —
    نفس سلوك الأصل: الكلمة ملهاش رد غير وقت الجولة.
    """
    return None
