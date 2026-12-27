"""Builds the real clients. Tests use fakes instead."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from functools import cache
from typing import TYPE_CHECKING

from .config import load_settings
from .messages import ServiceBusQueue

# The webhook app never needs these, and importing them slows its cold start.
if TYPE_CHECKING:
    from .compute import Compute
    from .github import GitHub
    from .launcher import Launcher


@cache
def credential():
    from azure.identity import DefaultAzureCredential

    return DefaultAzureCredential(managed_identity_client_id=os.environ.get("AZURE_CLIENT_ID"))


class Secret:
    """A Key Vault secret, read again every ten minutes so that rotation works."""

    def __init__(self, uri: str, fetch: Callable[[str], str], ttl: float = 600) -> None:
        self._uri = uri
        self._fetch = fetch
        self._ttl = ttl
        self._value = ""
        self._expires = 0.0

    def __call__(self) -> str:
        if time.monotonic() >= self._expires:
            self._value = self._fetch(self._uri)
            self._expires = time.monotonic() + self._ttl
        return self._value


def _fetch_secret(uri: str) -> str:
    from azure.keyvault.secrets import KeyVaultSecretIdentifier, SecretClient

    identifier = KeyVaultSecretIdentifier(uri)
    with SecretClient(identifier.vault_url, credential()) as client:
        return client.get_secret(identifier.name, identifier.version).value or ""


@cache
def webhook_secret() -> Secret:
    return Secret(load_settings().webhook_secret_uri, _fetch_secret)


@cache
def queue() -> ServiceBusQueue:
    from azure.servicebus import ServiceBusClient

    settings = load_settings()
    return ServiceBusQueue(
        lambda: ServiceBusClient(settings.servicebus_namespace, credential()),
        settings.scale_up_queue,
        settings.terminate_queue,
    )


@cache
def github() -> GitHub:
    from .github import GitHub

    settings = load_settings()
    key = Secret(settings.github_app_key_uri, _fetch_secret)
    return GitHub(settings.github_app_id, key, settings.github_api_url)


@cache
def compute() -> Compute:
    from azure.mgmt.compute import ComputeManagementClient

    from .compute import Compute

    settings = load_settings()
    client = ComputeManagementClient(credential(), settings.subscription_id)
    return Compute(client, settings.resource_group, settings.prefix)


@cache
def launcher() -> Launcher:
    from .launcher import Launcher

    return Launcher(load_settings(), github(), compute())
