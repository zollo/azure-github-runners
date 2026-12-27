"""Webhook: verify the signature, match the labels, put the job on the queue."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from .config import RunnerConfig, Settings
from .messages import Queue, ScaleUpMessage, TerminateMessage

log = logging.getLogger(__name__)

# Lets the runner finish its own clean-up before the VM is deleted.
TERMINATE_DELAY_SECONDS = 15


@dataclass(frozen=True)
class Response:
    status: int
    body: str


def verify_signature(secret: str, body: bytes, signature: str | None) -> bool:
    if not secret or not signature:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), signature.encode())


def match_config(
    configs: Iterable[RunnerConfig], job_labels: Iterable[str], owner_type: str
) -> RunnerConfig | None:
    """Pick the runner configuration for a job.

    GitHub gives a job only to a runner that has all of the job's labels, so
    that is the minimum. Exact configurations win, then the closest fit.
    """
    wanted = {label.lower() for label in job_labels}
    if not wanted:
        return None
    candidates = []
    for config in configs:
        offered = {label.lower() for label in config.labels}
        if config.organization_runners and owner_type != "Organization":
            continue
        if offered == wanted or (wanted < offered and not config.exact_label_match):
            candidates.append((not config.exact_label_match, len(offered), config.name, config))
    return min(candidates, key=lambda c: c[:3])[3] if candidates else None


def handle(
    settings: Settings, secret: str, queue: Queue, headers: Mapping[str, str], body: bytes
) -> Response:
    headers = {key.lower(): value for key, value in headers.items()}
    if not verify_signature(secret, body, headers.get("x-hub-signature-256")):
        log.warning("Rejected a webhook with a missing or wrong signature")
        return Response(401, "Invalid signature")

    event = headers.get("x-github-event")
    if event == "ping":
        return Response(200, "pong")
    if event != "workflow_job":
        return Response(202, f"Ignored event {event}")

    try:
        payload = json.loads(body)
        repository = payload["repository"]["full_name"]
        action = payload["action"]
    except (ValueError, KeyError, TypeError):
        return Response(400, "Malformed payload; set the webhook content type to application/json")

    if settings.repository_allow_list and repository.lower() not in settings.repository_allow_list:
        log.warning("Repository %s is not on the allow list", repository)
        return Response(403, "Repository is not allowed")

    if action == "queued":
        return _queued(settings, queue, payload)
    if action == "completed":
        return _completed(settings, queue, payload)
    return Response(202, f"Ignored action {action}")


def _queued(settings: Settings, queue: Queue, payload: Mapping[str, Any]) -> Response:
    job, repository = payload["workflow_job"], payload["repository"]
    owner = repository["owner"]
    config = match_config(settings.runner_configs.values(), job["labels"], owner["type"])
    if config is None:
        log.info("No runner configuration matches job %s, labels %s", job["id"], job["labels"])
        return Response(202, "No runner configuration matches the job's labels")

    message = ScaleUpMessage(
        runner_config=config.name,
        job_id=job["id"],
        owner=owner["login"],
        repo=repository["name"],
        queued_at=time.time(),
    )
    queue.scale_up(message, config.delay_seconds)
    log.info("Queued job %s of %s for %s", job["id"], repository["full_name"], config.name)
    return Response(201, f"Queued for {config.name}")


def _completed(settings: Settings, queue: Queue, payload: Mapping[str, Any]) -> Response:
    name = payload["workflow_job"].get("runner_name") or ""
    if not name.startswith(f"{settings.prefix}-"):
        return Response(202, "Not one of this deployment's runners")
    repository = payload["repository"]
    message = TerminateMessage(name, repository["owner"]["login"], repository["name"])
    queue.terminate(message, TERMINATE_DELAY_SECONDS)
    return Response(201, f"Queued {name} for removal")
