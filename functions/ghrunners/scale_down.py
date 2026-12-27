"""Scale down: remove runners that are finished, idle, or never came up."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime, timedelta

from .compute import TAG_IDLE_SINCE, TAG_ORPHAN_SINCE, Compute, Vm
from .config import RunnerConfig, Settings
from .github import GitHub, Runner, RunnerBusyError
from .messages import TerminateMessage
from .schedule import pool_size
from .scope import Scope

log = logging.getLogger(__name__)


def scale_down(settings: Settings, github: GitHub, compute: Compute, now: datetime) -> None:
    by_owner: dict[str, list[Vm]] = defaultdict(list)
    for vm in compute.list_vms():
        if vm.deleting:
            continue
        if vm.bypass_removal:
            log.info("%s is tagged to bypass removal", vm.name)
            continue
        by_owner[vm.owner].append(vm)

    keep = {
        (config.name, config.pool.owner.lower()): pool_size(config.pool, now)
        for config in settings.runner_configs.values()
        if config.pool
    }

    for owner, vms in by_owner.items():
        scope = Scope.parse(owner)
        runners: dict[str, Runner] | None
        try:
            runners = github.list_runners(scope)
        except Exception:
            # Without GitHub's view, a VM may be running a job. Only the
            # lifetime limit applies.
            log.exception("Could not list the runners of %s", owner)
            runners = None
        # Newest first, so that the oldest idle runners are the ones to go.
        for vm in sorted(vms, key=lambda vm: vm.created, reverse=True):
            try:
                _evaluate(settings, github, compute, scope, vm, runners, keep, now)
            except Exception:
                log.exception("Could not evaluate %s", vm.name)


def _evaluate(
    settings: Settings,
    github: GitHub,
    compute: Compute,
    scope: Scope,
    vm: Vm,
    runners: dict[str, Runner] | None,
    keep: dict[tuple[str, str], int],
    now: datetime,
) -> None:
    # The configuration may have been removed from Terraform while VMs remain.
    config = settings.runner_configs.get(vm.config) or RunnerConfig(name=vm.config, labels=())
    age = vm.age_minutes(now)

    if age > config.maximum_lifetime_minutes:
        log.warning("%s exceeded the maximum lifetime", vm.name)
        compute.delete(vm.name)
        return
    if runners is None:
        return

    runner = runners.get(vm.name)

    if runner and runner.online and runner.busy:
        _clear_markers(compute, vm)
        return

    if runner is None or not runner.online:
        if vm.provisioning_state == "Failed" or compute.is_powered_off(vm.name):
            log.info("%s has finished or failed", vm.name)
            _remove(github, compute, scope, vm, runner, force=True)
        elif age >= config.boot_time_minutes and _confirmed(
            settings, compute, vm, TAG_ORPHAN_SINCE, now
        ):
            log.warning("%s is running, but its runner is gone or offline", vm.name)
            _remove(github, compute, scope, vm, runner, force=True)
        return

    # Online and idle.
    pool = (config.name, vm.owner.lower())
    if keep.get(pool, 0) > 0:
        keep[pool] -= 1
        _clear_markers(compute, vm)
        return
    if age < config.minimum_running_time_minutes:
        return
    if _confirmed(settings, compute, vm, TAG_IDLE_SINCE, now):
        _remove(github, compute, scope, vm, runner, force=False)


def _confirmed(settings: Settings, compute: Compute, vm: Vm, tag: str, now: datetime) -> bool:
    """True once a condition has held for the confirmation time.

    GitHub's view of a runner can lag behind, so one reading is not enough to
    delete a VM that may be running a job.
    """
    try:
        since = datetime.fromisoformat(vm.tags[tag])
    except (KeyError, ValueError):
        compute.set_tag(vm, tag, now.isoformat())
        return False
    return now - since >= timedelta(seconds=settings.idle_confirmation_seconds)


def _clear_markers(compute: Compute, vm: Vm) -> None:
    for tag in (TAG_IDLE_SINCE, TAG_ORPHAN_SINCE):
        if tag in vm.tags:
            compute.set_tag(vm, tag, None)


def _remove(
    github: GitHub,
    compute: Compute,
    scope: Scope,
    vm: Vm,
    runner: Runner | None,
    force: bool,
) -> None:
    """Unregister the runner, then delete the VM.

    Unless forced, the VM stays when GitHub says that the runner is busy: it
    may have picked up a job since the runners were listed.
    """
    if runner:
        try:
            if not force:
                current = github.get_runner(scope, runner.id)
                if current and current.busy:
                    raise RunnerBusyError(vm.name)
            github.delete_runner(scope, runner.id)
        except RunnerBusyError:
            if not force:
                log.info("%s picked up a job, keeping it", vm.name)
                _clear_markers(compute, vm)
                return
    compute.delete(vm.name)
    log.info("Deleted %s", vm.name)


def terminate(compute: Compute, message: TerminateMessage) -> None:
    """Delete an ephemeral runner's VM as soon as its job has completed."""
    vm = compute.get_vm(message.vm_name)
    if vm is None or vm.deleting or not vm.ephemeral or vm.bypass_removal:
        return
    if vm.owner.lower() not in (message.owner.lower(), f"{message.owner}/{message.repo}".lower()):
        log.warning("%s does not belong to %s/%s", vm.name, message.owner, message.repo)
        return
    compute.delete(vm.name)
    log.info("Deleted %s, its job has completed", vm.name)
