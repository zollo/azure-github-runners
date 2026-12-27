from dataclasses import replace
from datetime import UTC, datetime

import pytest
from conftest import NOW

from ghrunners.config import Pool, PoolSchedule
from ghrunners.launcher import Launcher
from ghrunners.pool import top_up
from ghrunners.schedule import pool_size

OFFICE_HOURS = Pool(
    "zollo/app",
    (
        PoolSchedule("0 8 * * 1-5", 3, "America/New_York"),
        PoolSchedule("0 18 * * 1-5", 0, "America/New_York"),
    ),
)


@pytest.mark.parametrize(
    ("moment", "size"),
    [
        (datetime(2026, 12, 28, 12, 59, tzinfo=UTC), 0),  # Monday, 07:59 in New York
        (datetime(2026, 12, 28, 13, 0, tzinfo=UTC), 3),
        (datetime(2026, 12, 28, 22, 59, tzinfo=UTC), 3),
        (datetime(2026, 12, 28, 23, 0, tzinfo=UTC), 0),
        (datetime(2026, 12, 27, 15, 0, tzinfo=UTC), 0),  # Sunday
    ],
)
def test_pool_size(moment, size):
    assert pool_size(OFFICE_HOURS, moment) == size


def test_tops_up_with_ready_runners_only(make_settings, config, github, compute):
    pool = Pool("zollo/app", (PoolSchedule("* * * * *", 3),))
    settings = make_settings(replace(config, pool=pool, maximum_count=10))
    compute.add("idle")
    github.add("idle", online=True)
    compute.add("busy")
    github.add("busy", online=True, busy=True)
    compute.add("booting", age=1)
    github.add("booting", online=False)
    compute.add("dead")
    github.add("dead", online=False)
    top_up(settings, github, compute, Launcher(settings, github, compute), NOW)
    assert len(compute.launched) == 1


def test_never_exceeds_the_maximum(make_settings, config, github, compute):
    pool = Pool("zollo/app", (PoolSchedule("* * * * *", 5),))
    settings = make_settings(replace(config, pool=pool, maximum_count=2))
    compute.add("busy")
    github.add("busy", busy=True)
    top_up(settings, github, compute, Launcher(settings, github, compute), NOW)
    assert len(compute.launched) == 1
