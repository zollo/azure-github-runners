"""Pool schedules."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from croniter import croniter

from .config import Pool


def pool_size(pool: Pool, now: datetime) -> int:
    """The size that applies now: that of the schedule that fired last."""
    latest: tuple[datetime, int] | None = None
    for schedule in pool.schedules:
        local = now.astimezone(ZoneInfo(schedule.timezone))
        fired = croniter(schedule.cron, local).get_prev(datetime)
        # get_prev excludes the current moment itself.
        if croniter.match(schedule.cron, local):
            fired = local.replace(second=0, microsecond=0)
        if latest is None or fired > latest[0]:
            latest = (fired, schedule.size)
    return latest[1] if latest else 0
