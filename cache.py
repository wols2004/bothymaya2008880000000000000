"""كاش بسيط في الذاكرة عشان كل رسالة متحتاجش استعلام لكل إعداد.

البوت بيتعامل مع مئات الرسائل، وقراءة إعدادات المجموعة من SQLite كل مرة
بتضيع وقت. الكاش ده بيعيش 30 ثانية وبيتمسح فورًا مع أي تعديل.
"""
from __future__ import annotations

import time
from typing import Any

TTL = 30.0
_store: dict[Any, tuple[float, Any]] = {}


def get(key: Any, loader) -> Any:
    hit = _store.get(key)
    now = time.time()
    if hit is not None and now - hit[0] < TTL:
        return hit[1]
    value = loader()
    _store[key] = (now, value)
    return value


async def get_async(key: Any, loader) -> Any:
    """نفس الكاش لكن مع لودر غير متزامن (مكالمات تيليجرام)."""
    hit = _store.get(key)
    now = time.time()
    if hit is not None and now - hit[0] < TTL:
        return hit[1]
    value = await loader()
    _store[key] = (now, value)
    return value


def invalidate(key: Any) -> None:
    _store.pop(key, None)


def invalidate_prefix(prefix: str) -> None:
    for k in list(_store):
        if isinstance(k, str) and k.startswith(prefix):
            _store.pop(k, None)


def clear() -> None:
    _store.clear()
