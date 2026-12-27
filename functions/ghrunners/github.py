"""Minimal GitHub App client: only the endpoints the control plane needs."""

from __future__ import annotations

import base64
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx
import jwt

from .scope import Scope

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Runner:
    id: int
    name: str
    online: bool
    busy: bool


@dataclass(frozen=True)
class RunnerDownload:
    url: str
    sha256: str
    token: str = ""


class RunnerBusyError(Exception):
    """GitHub refused to remove the runner because it is running a job."""


def load_private_key(value: str) -> str:
    """Accept the App key as PEM, or as base64-encoded PEM."""
    value = value.strip()
    if value.startswith("-----BEGIN"):
        return value
    return base64.b64decode(value).decode()


class GitHub:
    def __init__(
        self,
        app_id: str,
        private_key: Callable[[], str],
        api_url: str = "https://api.github.com",
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._app_id = app_id
        self._private_key = private_key
        self._sleep = sleep
        self._installations: dict[Scope, int] = {}
        self._tokens: dict[int, tuple[str, float]] = {}
        self._downloads: dict[tuple[str, str], tuple[RunnerDownload, float]] = {}
        self._http = httpx.Client(
            base_url=api_url,
            transport=transport,
            timeout=20,
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "azure-github-runners",
            },
        )

    # -- authentication ---------------------------------------------------

    def _app_jwt(self) -> str:
        now = int(time.time())
        claims = {"iat": now - 60, "exp": now + 540, "iss": self._app_id}
        return jwt.encode(claims, load_private_key(self._private_key()), algorithm="RS256")

    def _installation_id(self, scope: Scope) -> int:
        if scope not in self._installations:
            response = self._send("GET", f"{scope.api_path}/installation", self._app_jwt())
            self._installations[scope] = response.json()["id"]
        return self._installations[scope]

    def _token(self, scope: Scope) -> str:
        installation = self._installation_id(scope)
        token, expires = self._tokens.get(installation, ("", 0.0))
        if time.time() > expires:
            path = f"/app/installations/{installation}/access_tokens"
            token = self._send("POST", path, self._app_jwt()).json()["token"]
            # Tokens live for an hour; renew well before that.
            self._tokens[installation] = (token, time.time() + 3000)
        return token

    # -- transport --------------------------------------------------------

    def _send(self, method: str, path: str, token: str, **kwargs: Any) -> httpx.Response:
        for attempt in range(3):
            last = attempt == 2
            try:
                response = self._http.request(
                    method, path, headers={"Authorization": f"Bearer {token}"}, **kwargs
                )
            except httpx.TransportError:
                # A POST may have reached GitHub, so only repeat safe requests.
                if last or method == "POST":
                    raise
                self._sleep(2**attempt)
                continue
            throttled = response.status_code == 429 or (
                response.status_code == 403 and "retry-after" in response.headers
            )
            if last or not (throttled or response.status_code >= 500):
                break
            delay = float(response.headers.get("retry-after", 2**attempt))
            if delay > 15:
                break
            self._sleep(delay)
        response.raise_for_status()
        return response

    def _call(self, scope: Scope, method: str, path: str, **kwargs: Any) -> httpx.Response:
        return self._send(method, f"{scope.api_path}{path}", self._token(scope), **kwargs)

    # -- operations -------------------------------------------------------

    def is_job_queued(self, repo: Scope, job_id: int) -> bool:
        return self._call(repo, "GET", f"/actions/jobs/{job_id}").json()["status"] == "queued"

    def list_runners(self, scope: Scope) -> dict[str, Runner]:
        """Return every runner in the scope, by name."""
        runners: dict[str, Runner] = {}
        page = 1
        while True:
            params = {"per_page": 100, "page": page}
            batch = self._call(scope, "GET", "/actions/runners", params=params).json()["runners"]
            for item in batch:
                runners[item["name"]] = _runner(item)
            if len(batch) < 100:
                return runners
            page += 1

    def get_runner(self, scope: Scope, runner_id: int) -> Runner | None:
        try:
            return _runner(self._call(scope, "GET", f"/actions/runners/{runner_id}").json())
        except httpx.HTTPStatusError as error:
            if error.response.status_code == 404:
                return None
            raise

    def delete_runner(self, scope: Scope, runner_id: int) -> None:
        try:
            self._call(scope, "DELETE", f"/actions/runners/{runner_id}")
        except httpx.HTTPStatusError as error:
            if error.response.status_code == 422:
                raise RunnerBusyError(str(runner_id)) from error
            if error.response.status_code != 404:
                raise

    def create_jit_config(
        self, scope: Scope, name: str, labels: tuple[str, ...], group: str
    ) -> tuple[int, str]:
        """Register a single-use runner. Returns its id and encoded configuration."""
        body = {
            "name": name,
            "labels": list(labels),
            "runner_group_id": self._runner_group_id(scope, group),
            "work_folder": "_work",
        }
        data = self._call(scope, "POST", "/actions/runners/generate-jitconfig", json=body).json()
        return data["runner"]["id"], data["encoded_jit_config"]

    def create_registration_token(self, scope: Scope) -> str:
        return self._call(scope, "POST", "/actions/runners/registration-token").json()["token"]

    def runner_download(self, scope: Scope, architecture: str) -> RunnerDownload:
        key = (str(scope), architecture)
        cached, expires = self._downloads.get(key, (None, 0.0))
        if cached and time.time() < expires:
            return cached
        for item in self._call(scope, "GET", "/actions/runners/downloads").json():
            if item["os"] == "linux" and item["architecture"] == architecture:
                download = RunnerDownload(
                    url=item["download_url"],
                    sha256=item.get("sha256_checksum") or "",
                    token=item.get("temp_download_token") or "",
                )
                self._downloads[key] = (download, time.time() + 900)
                return download
        raise LookupError(f"GitHub offers no linux/{architecture} runner for {scope}")

    def _runner_group_id(self, scope: Scope, group: str) -> int:
        if scope.repo or group.lower() == "default":
            return 1
        page = 1
        while True:
            params = {"per_page": 100, "page": page}
            response = self._call(scope, "GET", "/actions/runner-groups", params=params)
            batch = response.json()["runner_groups"]
            for item in batch:
                if item["name"].lower() == group.lower():
                    return item["id"]
            if len(batch) < 100:
                raise LookupError(f"Runner group {group!r} does not exist in {scope}")
            page += 1


def _runner(item: dict[str, Any]) -> Runner:
    return Runner(item["id"], item["name"], item["status"] == "online", item["busy"])
