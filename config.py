"""إعدادات البوت — متغيرات البيئة، وإلا القيم اللي في أول main.py."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _from_main(name: str, default=None):
    """قيمة من أول ملف main.py (BOT_TOKEN / OWNER_ID) من غير import دائري."""
    import sys

    for key in ("main", "__main__"):
        module = sys.modules.get(key)
        if module is None:
            continue
        path = getattr(module, "__file__", "") or ""
        if key == "__main__" and not path.endswith("main.py"):
            continue
        if hasattr(module, name):
            return getattr(module, name)
    return default


def _int_list(raw: str) -> list[int]:
    out: list[int] = []
    for part in raw.replace(",", " ").split():
        part = part.strip()
        if part.lstrip("-").isdigit():
            out.append(int(part))
    return out


@dataclass
class Config:
    token: str
    admins: list[int] = field(default_factory=list)
    force_sub_channel: str = ""
    db_path: str = "data/bot.db"
    source_link: str = "https://t.me/SourceHouda"
    source_channel: str = ""
    database_url: str = ""
    bot_name: str = "بوت الحماية"

    @classmethod
    def load(cls) -> "Config":
        token = (os.getenv("TOKEN") or os.getenv("BOT_TOKEN")
                 or str(_from_main("BOT_TOKEN", "") or "")).strip()
        admins = _int_list(os.getenv("ADMIN_ID", "") + " " + os.getenv("ADMINS", ""))
        if not admins:
            owner = _from_main("OWNER_ID", 0)
            if str(owner).strip().isdigit():
                admins = [int(owner)]
        return cls(
            token=token,
            admins=admins,
            force_sub_channel=(os.getenv("FORCE_SUB_CHANNEL") or "").strip().lstrip("@"),
            db_path=os.getenv("DB_PATH", "data/bot.db"),
            source_link=os.getenv("SOURCE_LINK", "https://t.me/SourceHouda"),
            source_channel=(os.getenv("SOURCE_CHANNEL") or "").strip(),
            database_url=os.getenv("DATABASE_URL", "").strip(),
            bot_name=os.getenv("BOT_NAME", "بوت الحماية"),
        )

    def is_owner(self, user_id: int) -> bool:
        return user_id in self.admins


cfg = Config.load()
