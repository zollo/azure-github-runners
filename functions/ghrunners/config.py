"""Settings, read from the Function App's environment variables.

Terraform writes one ``RUNNER_CONFIG_<n>`` setting per runner configuration
(gzipped, base64-encoded JSON), so a single setting never grows large.
"""

from __future__ import annotations

import base64
import gzip
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from functools import cache
from typing import Any


@dataclass(frozen=True)
class PoolSchedule:
    cron: str
    size: int
    timezone: str = "UTC"


@dataclass(frozen=True)
class Pool:
    owner: str
    schedules: tuple[PoolSchedule, ...]


@dataclass(frozen=True)
class RunnerConfig:
    name: str
    labels: tuple[str, ...]
    exact_label_match: bool = False
    organization_runners: bool = False
    ephemeral: bool = True
    runner_group: str = "Default"
    maximum_count: int = 3
    delay_seconds: int = 0
    job_retry_max_attempts: int = 2
    job_retry_delay_seconds: int = 300

    # Lifecycle
    boot_time_minutes: int = 10
    minimum_running_time_minutes: int = 5
    maximum_lifetime_minutes: int = 7200
    pool: Pool | None = None

    # Virtual machine
    location: str = ""
    architecture: str = "x64"
    vm_sizes: tuple[str, ...] = ()
    zones: tuple[str, ...] = ()
    spot: bool = True
    spot_max_price: float = -1
    on_demand_failover: bool = True
    image: Mapping[str, str] = field(default_factory=dict)
    os_disk: Mapping[str, Any] = field(default_factory=dict)
    subnet_id: str = ""
    network_security_group_id: str | None = None
    public_ip: bool = False
    identity_ids: tuple[str, ...] = ()
    security_type: str | None = None
    admin_ssh_public_key: str | None = None
    tags: Mapping[str, str] = field(default_factory=dict)

    # Bootstrap
    install_docker: bool = True
    run_as: str = "runner"
    pre_install: str = ""
    post_install: str = ""
    hook_job_started: str = ""
    hook_job_completed: str = ""

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RunnerConfig:
        known = {f.name for f in fields(cls)}
        values = {k: v for k, v in data.items() if k in known}
        for key in ("labels", "vm_sizes", "zones", "identity_ids"):
            if key in values:
                values[key] = tuple(values[key] or ())
        if pool := values.get("pool"):
            values["pool"] = Pool(
                owner=pool["owner"],
                schedules=tuple(PoolSchedule(**s) for s in pool["schedules"]),
            )
        return cls(**values)


@dataclass(frozen=True)
class Settings:
    prefix: str
    runner_configs: Mapping[str, RunnerConfig]
    repository_allow_list: frozenset[str] = frozenset()
    github_url: str = "https://github.com"
    github_api_url: str = "https://api.github.com"
    github_app_id: str = ""
    github_app_key_uri: str = ""
    webhook_secret_uri: str = ""
    servicebus_namespace: str = ""
    scale_up_queue: str = "scale-up"
    terminate_queue: str = "terminate"
    subscription_id: str = ""
    resource_group: str = ""
    job_retention_seconds: int = 86400
    idle_confirmation_seconds: int = 240

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Settings:
        configs = [
            RunnerConfig.from_dict(decode(value))
            for key, value in sorted(env.items())
            if key.startswith("RUNNER_CONFIG_")
        ]
        return cls(
            prefix=env["PREFIX"],
            runner_configs={c.name: c for c in configs},
            repository_allow_list=frozenset(
                r.lower() for r in json.loads(env.get("REPOSITORY_ALLOW_LIST", "[]"))
            ),
            github_url=env.get("GITHUB_URL", cls.github_url).rstrip("/"),
            github_api_url=env.get("GITHUB_API_URL", cls.github_api_url).rstrip("/"),
            github_app_id=env.get("GITHUB_APP_ID", ""),
            github_app_key_uri=env.get("GITHUB_APP_KEY_URI", ""),
            webhook_secret_uri=env.get("WEBHOOK_SECRET_URI", ""),
            servicebus_namespace=env.get("ServiceBus__fullyQualifiedNamespace", ""),
            scale_up_queue=env.get("SCALE_UP_QUEUE", cls.scale_up_queue),
            terminate_queue=env.get("TERMINATE_QUEUE", cls.terminate_queue),
            subscription_id=env.get("RUNNER_SUBSCRIPTION_ID", ""),
            resource_group=env.get("RUNNER_RESOURCE_GROUP", ""),
            job_retention_seconds=int(env.get("JOB_RETENTION_SECONDS", "86400")),
            idle_confirmation_seconds=int(env.get("IDLE_CONFIRMATION_SECONDS", "240")),
        )


def decode(value: str) -> dict[str, Any]:
    return json.loads(gzip.decompress(base64.b64decode(value)))


@cache
def load_settings() -> Settings:
    return Settings.from_env(os.environ)
