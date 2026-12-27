"""Registers runners with GitHub and creates their VMs."""

from __future__ import annotations

import logging
import secrets
import time
from concurrent.futures import ThreadPoolExecutor

from .bootstrap import render
from .compute import Compute
from .config import RunnerConfig, Settings
from .github import GitHub
from .scope import Scope

log = logging.getLogger(__name__)

# Must stay below the queue's five-minute lock.
LAUNCH_BUDGET_SECONDS = 200


def runner_scope(config: RunnerConfig, repository: Scope) -> Scope:
    return Scope(repository.owner) if config.organization_runners else repository


class Launcher:
    def __init__(self, settings: Settings, github: GitHub, compute: Compute) -> None:
        self._settings = settings
        self._github = github
        self._compute = compute

    def launch(self, config: RunnerConfig, scopes: list[Scope]) -> list[bool]:
        """Launch one runner per scope, in parallel. Reports success for each."""
        if not scopes:
            return []
        deadline = time.monotonic() + LAUNCH_BUDGET_SECONDS
        with ThreadPoolExecutor(max_workers=10) as pool:
            return list(pool.map(lambda scope: self._launch_one(config, scope, deadline), scopes))

    def _launch_one(self, config: RunnerConfig, scope: Scope, deadline: float) -> bool:
        name = f"{self._settings.prefix}-{config.name}-{secrets.token_hex(4)}"
        runner_id: int | None = None
        try:
            download = self._github.runner_download(scope, config.architecture)
            if config.ephemeral:
                runner_id, registration = self._github.create_jit_config(
                    scope, name, config.labels, config.runner_group
                )
            else:
                registration = self._github.create_registration_token(scope)
            script = render(config, scope, name, registration, download, self._settings.github_url)
            placement = self._compute.launch(config, name, str(scope), script, deadline)
        except Exception:
            log.exception("Could not launch %s for %s", name, scope)
            if runner_id is not None:
                self._unregister(scope, runner_id)
            return False
        log.info("Launched %s for %s on %s", name, scope, placement)
        return True

    def _unregister(self, scope: Scope, runner_id: int) -> None:
        try:
            self._github.delete_runner(scope, runner_id)
        except Exception:
            log.exception("Could not remove the unused registration %s", runner_id)
