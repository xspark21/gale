from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

TZ_LOCAL = ZoneInfo("America/Santiago")


def ahora_local() -> datetime:
    return datetime.now(TZ_LOCAL)


def hoy_local() -> date:
    return ahora_local().date()
