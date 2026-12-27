"""Pool: keep a scheduled number of runners ready for work."""

from __future__ import annotations

import logging
from datetime import datetime

from .compute import Compute
from .config import Settings
from .github import GitHub
from .launcher import Launcher
from .schedule import pool_size
from .scope import Scope

log = logging.getLogger(__name__)


def top_up(
    settings: Settings, github: GitHub, compute: Compute, launcher: Launcher, now: datetime
) -> None:
    pools = [config for config in settings.runner_configs.values() if config.pool]
    if not pools:
        return
    vms = [vm for vm in compute.list_vms() if not vm.deleting]
    for config in pools:
        assert config.pool is not None
        target = pool_size(config.pool, now)
        if target == 0:
            continue
        scope = Scope.parse(config.pool.owner)
        try:
            runners = github.list_runners(scope)
        except Exception:
            log.exception("Could not list the runners of %s", scope)
            continue

        running = [vm for vm in vms if vm.config == config.name]
        available = 0
        for vm in running:
            if vm.owner.lower() != str(scope).lower():
                continue
            runner = runners.get(vm.name)
            booting = vm.age_minutes(now) < config.boot_time_minutes
            if runner and not runner.busy and (runner.online or booting):
                available += 1
            elif runner is None and booting and not config.ephemeral:
                # Persistent runners register only once they have booted.
                available += 1

        needed = target - available
        if config.maximum_count >= 0:
            needed = min(needed, config.maximum_count - len(running))
        if needed > 0:
            log.info("Pool %s: %d of %d ready, adding %d", config.name, available, target, needed)
            launcher.launch(config, [scope] * needed)
