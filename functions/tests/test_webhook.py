import hashlib
import hmac
import json
from dataclasses import replace

import pytest

from ghrunners.webhook import handle, match_config

SECRET = "s3cret"


def payload(action="queued", labels=("self-hosted", "linux"), owner_type="User", runner_name=None):
    return {
        "action": action,
        "workflow_job": {"id": 42, "labels": list(labels), "runner_name": runner_name},
        "repository": {
            "name": "app",
            "full_name": "zollo/app",
            "owner": {"login": "zollo", "type": owner_type},
        },
    }


def send(settings, queue, data, event="workflow_job", secret=SECRET):
    body = data if isinstance(data, bytes) else json.dumps(data).encode()
    signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    headers = {"X-GitHub-Event": event, "X-Hub-Signature-256": signature}
    return handle(settings, SECRET, queue, headers, body)


def test_queues_a_matching_job(make_settings, queue):
    assert send(make_settings(), queue, payload()).status == 201
    [(message, delay)] = queue.scale_ups
    assert (message.runner_config, message.job_id, str(message.repository)) == (
        "linux",
        42,
        "zollo/app",
    )
    assert delay == 0


def test_rejects_a_wrong_signature(make_settings, queue):
    assert send(make_settings(), queue, payload(), secret="other").status == 401
    assert not queue.scale_ups


@pytest.mark.parametrize("secret", ["", SECRET])
def test_rejects_a_missing_signature_or_secret(make_settings, queue, secret):
    signature = "sha256=" + hmac.new(b"", b"{}", hashlib.sha256).hexdigest()
    headers = {"x-github-event": "ping"}
    if not secret:
        headers["x-hub-signature-256"] = signature
    assert handle(make_settings(), secret, queue, headers, b"{}").status == 401


def test_answers_ping_and_ignores_other_events(make_settings, queue):
    assert send(make_settings(), queue, {}, event="ping").status == 200
    assert send(make_settings(), queue, {}, event="push").status == 202
    assert send(make_settings(), queue, payload(action="in_progress")).status == 202


def test_reports_a_malformed_payload(make_settings, queue):
    assert send(make_settings(), queue, b"payload=%7B%7D").status == 400


def test_allow_list_is_case_insensitive(make_settings, queue):
    allowed = make_settings(repository_allow_list=frozenset({"zollo/app"}))
    data = payload()
    data["repository"]["full_name"] = "Zollo/App"
    assert send(allowed, queue, data).status == 201
    denied = make_settings(repository_allow_list=frozenset({"zollo/other"}))
    assert send(denied, queue, payload()).status == 403


def test_completed_job_removes_only_our_runner(make_settings, queue):
    settings = make_settings()
    assert send(settings, queue, payload("completed", runner_name="GitHub Actions 3")).status == 202
    assert send(settings, queue, payload("completed")).status == 202
    assert send(settings, queue, payload("completed", runner_name="ghr-linux-1")).status == 201
    [(message, delay)] = queue.terminations
    assert message.vm_name == "ghr-linux-1"
    assert delay > 0


def test_matching(config):
    gpu = replace(config, name="gpu", labels=(*config.labels, "gpu"))
    exact = replace(config, name="exact", exact_label_match=True)
    org = replace(config, name="org", labels=("org",), organization_runners=True)

    def pick(labels, *configs, owner="User"):
        found = match_config(configs, labels, owner)
        return found and found.name

    assert pick(["Self-Hosted", "Linux"], gpu, config) == "linux"
    assert pick(["self-hosted", "gpu"], config, gpu) == "gpu"
    assert pick(["self-hosted", "linux", "x64"], config, exact) == "exact"
    assert pick(["self-hosted"], exact) is None
    assert pick(["self-hosted", "windows"], config, gpu) is None
    assert pick([], config) is None
    assert pick(["org"], org) is None
    assert pick(["org"], org, owner="Organization") == "org"
