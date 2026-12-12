"""نقطة التشغيل."""

# ══════════════════════════════════════════════════════════════════════
#  ✏️  حط بياناتك هنا وبس
#
#  BOT_TOKEN = التوكن اللي بتجيبه من BotFather
#  OWNER_ID  = ايديك في تيليجرام
#
#  السطرين دول بيتستخدموا لما متغيرات البيئة TOKEN / ADMIN_ID مش متظبطة.
#  لو ظبطت المتغيرات (زي Railway) فهي اللي تكسب.
# ══════════════════════════════════════════════════════════════════════
BOT_TOKEN = "9149367019:AAHCYwVJ_cBOpXf45uz56dVBCrb00B-OXro"                 # ← حط توكن البوت هنا
OWNER_ID = 8422032426          # ← ايديك

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramUnauthorizedError
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand

import db, middleware, onboarding
from config import cfg
from routes import router

log = logging.getLogger("bot")


def build() -> tuple[Bot, Dispatcher]:
    bot = Bot(
        token=cfg.token,
        default=DefaultBotProperties(
            parse_mode=ParseMode.HTML,
            link_preview_is_disabled=True,
        ),
    )
    dp = Dispatcher()
    dp.message.outer_middleware(middleware.MuteMiddleware())
    dp.message.outer_middleware(middleware.SyncMiddleware())
    dp.message.outer_middleware(middleware.GuardMiddleware())
    dp.message.outer_middleware(middleware.ForcedSubMiddleware())
    dp.message.outer_middleware(middleware.ForceSubMiddleware())
    dp.message.outer_middleware(middleware.LockMiddleware())
    dp.include_router(router)
    return bot, dp


COMMANDS = [
    BotCommand(command="start", description="تشغيل البوت"),
    BotCommand(command="help", description="كل الأوامر"),
    BotCommand(command="id", description="الايدي"),
    BotCommand(command="panel", description="لوحة التحكم"),
    BotCommand(command="source", description="السورس"),
]


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
    )
    if not cfg.token:
        log.error(
            "مفيش توكن للبوت. افتح ملف main.py وحط التوكن في السطر اللي "
            "مكتوب عليه  BOT_TOKEN = \"\"  (فوق خالص)، وبعدها شغّل البوت تاني. "
            "أو ظبط متغير البيئة TOKEN.")
        raise SystemExit(1)

    try:
        db.init()
    except RuntimeError as exc:
        # فشل الاتصال بقاعدة البيانات: بنوقف بدل ما نشتغل بملفات محلية
        log.error("%s", exc)
        raise SystemExit(2) from exc
    log.info("التخزين: %s", "Postgres (DATABASE_URL)" if db.is_postgres()
             else f"SQLite ({cfg.db_path})")
    bot, dp = build()

    try:
        me = await bot.get_me()
    except TelegramUnauthorizedError:
        log.error("التوكن غلط. راجع BOT_TOKEN في أول ملف main.py "
                  "(أو متغير البيئة TOKEN).")
        await bot.session.close()
        raise SystemExit(1)
    except Exception as exc:  # noqa: BLE001
        log.error("مش قادر أوصل لتليجرام: %s", exc)
        await bot.session.close()
        raise SystemExit(1)

    log.info("البوت شغال: @%s (id=%s)", me.username, me.id)
    try:
        await bot.set_my_commands(COMMANDS)
    except Exception as exc:  # noqa: BLE001
        log.warning("set_my_commands failed: %s", exc)

    for admin in cfg.admins:
        try:
            await bot.send_message(
                admin,
                f"البوت اشتغل.\n@{me.username}\n"
                f"الأوامر المسجلة: {_trigger_count()}")
        except Exception:  # noqa: BLE001
            pass

    try:
        await onboarding.startup_check(bot)
    except Exception:  # noqa: BLE001
        pass

    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()


def _trigger_count() -> int:
    from registry import TRIGGERS
    return len(TRIGGERS)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
