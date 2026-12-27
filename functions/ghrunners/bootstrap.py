"""Builds the first-boot script that turns a plain VM into a runner."""

from __future__ import annotations

import shlex
from importlib.resources import files

from .config import RunnerConfig
from .github import RunnerDownload
from .scope import Scope


def render(
    config: RunnerConfig,
    scope: Scope,
    name: str,
    registration: str,
    download: RunnerDownload,
    github_url: str,
) -> str:
    variables = {
        "GHR_NAME": name,
        "GHR_URL": f"{github_url}/{scope}",
        "GHR_LABELS": ",".join(config.labels),
        "GHR_RUNNER_GROUP": (
            "" if scope.repo or config.runner_group.lower() == "default" else config.runner_group
        ),
        "GHR_EPHEMERAL": str(config.ephemeral).lower(),
        "GHR_REGISTRATION": registration,
        "GHR_DOWNLOAD_URL": download.url,
        "GHR_DOWNLOAD_SHA256": download.sha256,
        "GHR_DOWNLOAD_TOKEN": download.token,
        "GHR_RUN_AS": config.run_as,
        "GHR_INSTALL_DOCKER": str(config.install_docker).lower(),
        "GHR_PRE_INSTALL": config.pre_install,
        "GHR_POST_INSTALL": config.post_install,
        "GHR_HOOK_JOB_STARTED": config.hook_job_started,
        "GHR_HOOK_JOB_COMPLETED": config.hook_job_completed,
    }
    lines = [f"{key}={shlex.quote(value)}" for key, value in variables.items()]
    body = files(__package__).joinpath("bootstrap.sh").read_text()
    return "#!/bin/bash\n" + "\n".join(lines) + "\n" + body
