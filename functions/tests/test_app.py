import base64
import dataclasses
import gzip
import importlib
import json
import re
import subprocess
from pathlib import Path

import pytest

from ghrunners.bootstrap import render
from ghrunners.config import RunnerConfig, Settings
from ghrunners.github import RunnerDownload
from ghrunners.scope import Scope


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        ("webhook", {"webhook"}),
        ("control-plane", {"scale_up", "terminate", "scale_down", "pool"}),
    ],
)
def test_each_role_has_its_own_functions(monkeypatch, role, expected):
    monkeypatch.setenv("APP_ROLE", role)
    module = importlib.reload(importlib.import_module("function_app"))
    functions = {f.get_function_name(): f for f in module.app.get_functions()}
    assert set(functions) == expected
    if role == "control-plane":
        trigger = json.loads(functions["scale_up"].get_function_json())["bindings"][0]
        assert trigger["isSessionsEnabled"] is True
        assert trigger["cardinality"] == "MANY"


def test_settings_from_env():
    config = {
        "name": "linux",
        "labels": ["self-hosted"],
        "vm_sizes": ["a"],
        "zones": None,
        "pool": {
            "owner": "zollo/app",
            "schedules": [{"cron": "0 8 * * *", "size": 2, "timezone": "UTC"}],
        },
        "a_future_setting": 1,
    }
    encoded = base64.b64encode(gzip.compress(json.dumps(config).encode())).decode()
    settings = Settings.from_env(
        {"PREFIX": "ghr", "RUNNER_CONFIG_0": encoded, "REPOSITORY_ALLOW_LIST": '["Zollo/App"]'}
    )
    linux = settings.runner_configs["linux"]
    assert linux.zones == ()
    assert linux.pool.schedules[0].size == 2
    assert settings.repository_allow_list == {"zollo/app"}


def test_bootstrap_quotes_everything(config):
    from dataclasses import replace

    nasty = "echo '$(id)' \"`id`\"\nEOF"
    config = replace(config, pre_install=nasty)
    script = render(
        config, Scope("zollo", "app"), "vm", "jit'; id", RunnerDownload("u", "s"), "https://g"
    )
    variables = script.split("# Runs as root")[0]
    check = variables + 'printf "%s|%s|%s" "$GHR_PRE_INSTALL" "$GHR_REGISTRATION" "$GHR_URL"'
    output = subprocess.run(["bash", "-c", check], capture_output=True, text=True, check=True)
    assert output.stdout == f"{nasty}|jit'; id|https://g/zollo/app"
    subprocess.run(["bash", "-n"], input=script, text=True, check=True)


def test_terraform_and_python_agree_on_the_configuration():
    terraform = (Path(__file__).parents[2] / "main.tf").read_text()
    block = terraform.split("  runner_configs = {")[1].split("  webhook_configs = {")[0]
    written = set(re.findall(r"^      (\w+) +=", block, re.MULTILINE))
    assert written == {field.name for field in dataclasses.fields(RunnerConfig)}
