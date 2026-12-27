import base64
import json

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from ghrunners.github import GitHub, RunnerBusyError
from ghrunners.scope import Scope

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PEM = KEY.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.TraditionalOpenSSL,
    serialization.NoEncryption(),
).decode()
REPO = Scope("zollo", "app")


class Api:
    def __init__(self):
        self.requests = []
        self.routes = {
            ("GET", "/repos/zollo/app/installation"): [(200, {"id": 9})],
            ("POST", "/app/installations/9/access_tokens"): [(201, {"token": "inst"})],
        }

    def on(self, method, path, *responses):
        self.routes[(method, path)] = list(responses)

    def __call__(self, request):
        self.requests.append(request)
        responses = self.routes[(request.method, request.url.path)]
        response = responses.pop(0) if len(responses) > 1 else responses[0]
        if isinstance(response, Exception):
            raise response
        status, body, *headers = response
        return httpx.Response(status, json=body, headers=headers[0] if headers else None)


@pytest.fixture
def api():
    return Api()


@pytest.fixture
def client(api):
    key = base64.b64encode(PEM.encode()).decode()
    return GitHub("123", lambda: key, transport=httpx.MockTransport(api), sleep=lambda _: None)


def test_authenticates_as_the_installation_and_caches(api, client):
    api.on("GET", "/repos/zollo/app/actions/jobs/1", (200, {"status": "queued"}))
    assert client.is_job_queued(REPO, 1)
    assert client.is_job_queued(REPO, 1)
    assert len(api.requests) == 4
    token = api.requests[0].headers["authorization"].removeprefix("Bearer ")
    assert jwt.decode(token, KEY.public_key(), ["RS256"])["iss"] == "123"
    assert api.requests[-1].headers["authorization"] == "Bearer inst"


def test_retries_when_throttled(api, client):
    path = "/repos/zollo/app/actions/jobs/1"
    api.on("GET", path, (502, {}), (429, {}, {"retry-after": "1"}), (200, {"status": "queued"}))
    assert client.is_job_queued(REPO, 1)


def test_does_not_repeat_a_post_that_may_have_arrived(api, client):
    path = "/repos/zollo/app/actions/runners/generate-jitconfig"
    api.on("POST", path, httpx.ReadTimeout("slow"))
    with pytest.raises(httpx.ReadTimeout):
        client.create_jit_config(REPO, "vm", ("a",), "Default")
    assert sum(r.url.path == path for r in api.requests) == 1


def test_lists_all_pages(api, client):
    def item(i):
        return {"id": i, "name": f"r{i}", "status": "online", "busy": i == 100}

    api.on(
        "GET",
        "/repos/zollo/app/actions/runners",
        (200, {"runners": [item(i) for i in range(100)]}),
        (200, {"runners": [item(100)]}),
    )
    runners = client.list_runners(REPO)
    assert len(runners) == 101
    assert runners["r100"].busy
    assert api.requests[-1].url.params["page"] == "2"


def test_jit_config_uses_the_runner_group(api, client):
    api.on("GET", "/orgs/acme/installation", (200, {"id": 9}))
    groups = {"runner_groups": [{"id": 5, "name": "Linux"}]}
    api.on("GET", "/orgs/acme/actions/runner-groups", (200, groups))
    path = "/orgs/acme/actions/runners/generate-jitconfig"
    api.on("POST", path, (201, {"runner": {"id": 77}, "encoded_jit_config": "abc"}))
    assert client.create_jit_config(Scope("acme"), "vm", ("a",), "linux") == (77, "abc")
    assert json.loads(api.requests[-1].content)["runner_group_id"] == 5


def test_delete_runner(api, client):
    path = "/repos/zollo/app/actions/runners/3"
    api.on("DELETE", path, (404, {}), (422, {}))
    client.delete_runner(REPO, 3)
    with pytest.raises(RunnerBusyError):
        client.delete_runner(REPO, 3)


def test_picks_the_download_for_the_architecture(api, client):
    downloads = [
        {"os": "linux", "architecture": a, "download_url": f"https://x/{a}", "sha256_checksum": a}
        for a in ("x64", "arm64")
    ]
    api.on("GET", "/repos/zollo/app/actions/runners/downloads", (200, downloads))
    assert client.runner_download(REPO, "arm64").url == "https://x/arm64"
