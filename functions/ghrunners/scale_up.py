"""Scale up: turn queued jobs into runner VMs."""

from __future__ import annotations

import logging
import time

from .compute import Compute
from .config import RunnerConfig, Settings
from .github import GitHub
from .launcher import Launcher, runner_scope
from .messages import Queue, ScaleUpMessage

log = logging.getLogger(__name__)


def scale_up(
    settings: Settings,
    github: GitHub,
    compute: Compute,
    launcher: Launcher,
    queue: Queue,
    messages: list[ScaleUpMessage],
) -> None:
    """Handle one batch. A session holds messages of a single configuration."""
    by_config: dict[str, list[ScaleUpMessage]] = {}
    for message in messages:
        by_config.setdefault(message.runner_config, []).append(message)

    for name, group in by_config.items():
        config = settings.runner_configs.get(name)
        if config is None:
            log.error("Dropping %d messages for unknown configuration %s", len(group), name)
            continue
        _scale_up_config(settings, github, compute, launcher, queue, config, group)


def _scale_up_config(
    settings: Settings,
    github: GitHub,
    compute: Compute,
    launcher: Launcher,
    queue: Queue,
    config: RunnerConfig,
    messages: list[ScaleUpMessage],
) -> None:
    waiting = [message for message in messages if _still_queued(github, message)]
    if not waiting:
        return

    room = len(waiting)
    if config.maximum_count >= 0:
        try:
            vms = compute.list_vms()
        except Exception:
            log.exception("Could not count the runners of %s", config.name)
            for message in waiting:
                _defer(settings, queue, message)
            return
        current = sum(1 for vm in vms if vm.config == config.name and not vm.deleting)
        room = max(0, config.maximum_count - current)
        if room < len(waiting):
            log.info(
                "%s: %d of %d runners in use, %d jobs have to wait",
                config.name,
                current,
                config.maximum_count,
                len(waiting) - room,
            )

    starting, postponed = waiting[:room], waiting[room:]
    results = launcher.launch(config, [runner_scope(config, m.repository) for m in starting])

    for message, launched in zip(starting, results, strict=True):
        if not launched:
            postponed.append(message)
        elif config.job_retry_max_attempts > message.launches:
            # Another job may take this runner. Check later that the job started.
            queue.scale_up(message.launched(), config.job_retry_delay_seconds)
    for message in postponed:
        _defer(settings, queue, message)


def _still_queued(github: GitHub, message: ScaleUpMessage) -> bool:
    try:
        queued = github.is_job_queued(message.repository, message.job_id)
    except Exception:
        # Better one runner too many than a job that never starts, but don't
        # keep adding runners for a job that can't be checked.
        log.exception("Could not check job %s of %s", message.job_id, message.repository)
        return message.launches == 0
    if not queued:
        log.info("Job %s of %s is no longer queued", message.job_id, message.repository)
    return queued


def _defer(settings: Settings, queue: Queue, message: ScaleUpMessage) -> None:
    delay = min(300, 30 * 2 ** min(message.deferrals, 4))
    if time.time() + delay - message.queued_at > settings.job_retention_seconds:
        log.error("Giving up on job %s of %s", message.job_id, message.repository)
        return
    queue.scale_up(message.deferred(), delay)
