from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from ghrunners.compute import (
    TAG_CONFIG,
    TAG_ENVIRONMENT,
    TAG_EPHEMERAL,
    TAG_OWNER,
    LaunchError,
    Placement,
    Vm,
)
from ghrunners.config import RunnerConfig, Settings
from ghrunners.github import Runner, RunnerBusyError, RunnerDownload

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)


class FakeQueue:
    def __init__(self):
        self.scale_ups = []
        self.terminations = []

    def scale_up(self, message, delay_seconds=0):
        self.scale_ups.append((message, delay_seconds))

    def terminate(self, message, delay_seconds=0):
        self.terminations.append((message, delay_seconds))


class FakeGitHub:
    def __init__(self):
        self.queued = {}
        self.runners = {}
        self.deleted = []
        self.registered = []
        self.list_error = None

    def is_job_queued(self, repo, job_id):
        result = self.queued.get(job_id, True)
        if isinstance(result, Exception):
            raise result
        return result

    def list_runners(self, scope):
        if self.list_error:
            raise self.list_error
        return dict(self.runners)

    def get_runner(self, scope, runner_id):
        return next((r for r in self.runners.values() if r.id == runner_id), None)

    def delete_runner(self, scope, runner_id):
        runner = self.get_runner(scope, runner_id)
        if runner and runner.busy:
            raise RunnerBusyError(str(runner_id))
        self.deleted.append(runner_id)

    def runner_download(self, scope, architecture):
        return RunnerDownload("https://example.test/runner.tar.gz", "abc")

    def create_jit_config(self, scope, name, labels, group):
        self.registered.append((str(scope), name))
        return 100 + len(self.registered), "jit-config"

    def create_registration_token(self, scope):
        return "registration-token"

    def add(self, name, id=1, online=True, busy=False):
        self.runners[name] = Runner(id, name, online, busy)


class FakeCompute:
    def __init__(self):
        self.vms = {}
        self.powered_off = set()
        self.deleted = []
        self.launched = []
        self.fail_launch = False

    def add(self, name, age=30, config="linux", owner="zollo/app", state="Succeeded", **tags):
        extra = {f"ghr:{key.replace('_', '-')}": value for key, value in tags.items()}
        self.vms[name] = Vm(
            name,
            NOW - timedelta(minutes=age),
            state,
            {
                TAG_ENVIRONMENT: "ghr",
                TAG_CONFIG: config,
                TAG_OWNER: owner,
                TAG_EPHEMERAL: "true",
                **extra,
            },
        )

    def list_vms(self):
        return list(self.vms.values())

    def get_vm(self, name):
        return self.vms.get(name)

    def is_powered_off(self, name):
        return name in self.powered_off

    def launch(self, config, name, owner, script, deadline):
        if self.fail_launch:
            raise LaunchError("no capacity")
        self.launched.append((name, owner, script))
        return Placement("Standard_D2s_v5", None, True)

    def delete(self, name):
        self.deleted.append(name)

    def set_tag(self, vm, key, value):
        tags = {k: v for k, v in vm.tags.items() if k != key}
        if value is not None:
            tags[key] = value
        self.vms[vm.name] = replace(vm, tags=tags)


@pytest.fixture
def config():
    return RunnerConfig(
        name="linux",
        labels=("self-hosted", "linux", "x64"),
        location="eastus2",
        vm_sizes=("Standard_D2s_v5", "Standard_D2as_v5"),
        image={"id": "/image"},
        subnet_id="/subnet",
    )


@pytest.fixture
def make_settings(config):
    def make(*configs, **overrides):
        configs = configs or (config,)
        return Settings(prefix="ghr", runner_configs={c.name: c for c in configs}, **overrides)

    return make


@pytest.fixture
def github():
    return FakeGitHub()


@pytest.fixture
def compute():
    return FakeCompute()


@pytest.fixture
def queue():
    return FakeQueue()
