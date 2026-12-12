"""تجميع الراوترات — كل الملفات جنب بعضها في فولدر واحد."""
from __future__ import annotations

from aiogram import Router

import core
import devpanel_screens
import dispatch
import forcesub_cmds
import panel

router = Router(name="root")
router.include_router(core.router)
router.include_router(devpanel_screens.router)
router.include_router(forcesub_cmds.router)
router.include_router(panel.router)
router.include_router(dispatch.router)

__all__ = ["router"]
