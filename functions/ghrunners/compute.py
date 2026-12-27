"""Azure VM operations for runners.

Every runner is one stand-alone VM. Its network interface, OS disk and public
IP are created with it and carry ``deleteOption: Delete``, so deleting the VM
removes everything.
"""

from __future__ import annotations

import base64
import contextlib
import itertools
import logging
import time
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from azure.core.exceptions import AzureError, HttpResponseError, ResourceNotFoundError
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from .config import RunnerConfig

log = logging.getLogger(__name__)

TAG_ENVIRONMENT = "ghr:environment"
TAG_CONFIG = "ghr:runner-config"
TAG_OWNER = "ghr:owner"
TAG_EPHEMERAL = "ghr:ephemeral"
TAG_BYPASS_REMOVAL = "ghr:bypass-removal"
TAG_IDLE_SINCE = "ghr:idle-since"
TAG_ORPHAN_SINCE = "ghr:orphan-since"

# The newest version that the Compute API accepts here.
NETWORK_API_VERSION = "2022-11-01"

# Failures that another size, zone or priority may avoid.
CAPACITY_ERRORS = {
    "AllocationFailed",
    "NotAvailableForSubscription",
    "OperationNotAllowed",  # Azure reports exceeded core quotas with this code.
    "OverconstrainedAllocationRequest",
    "OverconstrainedZonalAllocationRequest",
    "QuotaExceeded",
    "SkuNotAvailable",
    "ZonalAllocationFailed",
}


class LaunchError(Exception):
    pass


@dataclass(frozen=True)
class Vm:
    name: str
    created: datetime
    provisioning_state: str
    tags: Mapping[str, str] = field(default_factory=dict)

    @property
    def config(self) -> str:
        return self.tags.get(TAG_CONFIG, "")

    @property
    def owner(self) -> str:
        return self.tags.get(TAG_OWNER, "")

    @property
    def ephemeral(self) -> bool:
        return self.tags.get(TAG_EPHEMERAL) == "true"

    @property
    def bypass_removal(self) -> bool:
        return self.tags.get(TAG_BYPASS_REMOVAL, "").lower() == "true"

    @property
    def deleting(self) -> bool:
        return self.provisioning_state == "Deleting"

    def age_minutes(self, now: datetime) -> float:
        return (now - self.created).total_seconds() / 60


@dataclass(frozen=True)
class Placement:
    size: str
    zone: str | None
    spot: bool


def placements(config: RunnerConfig) -> Iterator[Placement]:
    """Placements in order of preference: priority, then size, then zone."""
    priorities = [True, False] if config.spot and config.on_demand_failover else [config.spot]
    zones: tuple[str | None, ...] = config.zones or (None,)
    for spot, size, zone in itertools.product(priorities, config.vm_sizes, zones):
        yield Placement(size, zone, spot)


def throwaway_public_key() -> str:
    """Azure insists on a login method; nobody keeps the private half of this one."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    return (
        key.public_key()
        .public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH)
        .decode()
    )


def vm_body(
    config: RunnerConfig,
    placement: Placement,
    name: str,
    script: str,
    tags: Mapping[str, str],
    public_key: str,
) -> dict[str, Any]:
    ip_properties: dict[str, Any] = {"subnet": {"id": config.subnet_id}, "primary": True}
    if config.public_ip:
        ip_properties["publicIPAddressConfiguration"] = {
            "name": "public",
            "sku": {"name": "Standard", "tier": "Regional"},
            "properties": {"deleteOption": "Delete", "publicIPAllocationMethod": "Static"},
        }
    nic_properties: dict[str, Any] = {
        "primary": True,
        "deleteOption": "Delete",
        "ipConfigurations": [{"name": "internal", "properties": ip_properties}],
    }
    if config.network_security_group_id:
        nic_properties["networkSecurityGroup"] = {"id": config.network_security_group_id}

    ephemeral_disk = config.os_disk.get("ephemeral_placement")
    os_disk: dict[str, Any] = {
        "createOption": "FromImage",
        "deleteOption": "Delete",
        "caching": "ReadOnly" if ephemeral_disk else "ReadWrite",
        "managedDisk": {
            "storageAccountType": config.os_disk.get("storage_type", "StandardSSD_LRS")
        },
    }
    if ephemeral_disk:
        os_disk["diffDiskSettings"] = {"option": "Local", "placement": ephemeral_disk}
        # Ephemeral OS disks only accept this type.
        os_disk["managedDisk"] = {"storageAccountType": "Standard_LRS"}
    if size := config.os_disk.get("size_gb"):
        os_disk["diskSizeGB"] = size

    admin = "ghradmin"
    properties: dict[str, Any] = {
        "hardwareProfile": {"vmSize": placement.size},
        "storageProfile": {"imageReference": dict(config.image), "osDisk": os_disk},
        "osProfile": {
            "computerName": name,
            "adminUsername": admin,
            "customData": base64.b64encode(script.encode()).decode(),
            "linuxConfiguration": {
                "disablePasswordAuthentication": True,
                "ssh": {
                    "publicKeys": [
                        {"path": f"/home/{admin}/.ssh/authorized_keys", "keyData": public_key}
                    ]
                },
            },
        },
        "networkProfile": {
            "networkApiVersion": NETWORK_API_VERSION,
            "networkInterfaceConfigurations": [
                {"name": f"{name}-nic", "properties": nic_properties}
            ],
        },
        "diagnosticsProfile": {"bootDiagnostics": {"enabled": True}},
    }
    if placement.spot:
        properties["priority"] = "Spot"
        properties["evictionPolicy"] = "Delete"
        properties["billingProfile"] = {"maxPrice": config.spot_max_price}
    if config.security_type:
        properties["securityProfile"] = {
            "securityType": config.security_type,
            "uefiSettings": {"secureBootEnabled": True, "vTpmEnabled": True},
        }

    body: dict[str, Any] = {
        "location": config.location,
        "tags": dict(tags),
        "properties": properties,
    }
    if placement.zone:
        body["zones"] = [placement.zone]
    if config.identity_ids:
        body["identity"] = {
            "type": "UserAssigned",
            "userAssignedIdentities": {identity: {} for identity in config.identity_ids},
        }
    return body


class Compute:
    def __init__(self, client: Any, resource_group: str, environment: str) -> None:
        self._vms = client.virtual_machines
        self._resource_group = resource_group
        self._environment = environment

    def list_vms(self) -> list[Vm]:
        """Every runner VM of this deployment, including those being deleted."""
        found = []
        for item in self._vms.list(self._resource_group):
            vm = _vm(item)
            if vm.tags.get(TAG_ENVIRONMENT) == self._environment:
                found.append(vm)
        return found

    def get_vm(self, name: str) -> Vm | None:
        try:
            vm = _vm(self._vms.get(self._resource_group, name))
        except ResourceNotFoundError:
            return None
        return vm if vm.tags.get(TAG_ENVIRONMENT) == self._environment else None

    def is_powered_off(self, name: str) -> bool:
        view = self._vms.instance_view(self._resource_group, name)
        codes = {status.code for status in view.statuses or []}
        return bool(codes & {"PowerState/stopped", "PowerState/deallocated"})

    def launch(
        self, config: RunnerConfig, name: str, owner: str, script: str, deadline: float
    ) -> Placement:
        """Create a VM, trying each placement until Azure accepts one.

        Allocation failures often surface only after Azure accepted the
        request, so wait a moment for the outcome. A VM that is still being
        created after that is left to finish by itself.
        """
        tags = {
            **config.tags,
            TAG_ENVIRONMENT: self._environment,
            TAG_CONFIG: config.name,
            TAG_OWNER: owner,
            TAG_EPHEMERAL: str(config.ephemeral).lower(),
        }
        public_key = config.admin_ssh_public_key or throwaway_public_key()
        reason = "no VM sizes are configured"
        for placement in placements(config):
            remaining = deadline - time.monotonic()
            if remaining < 5:
                raise LaunchError(f"Ran out of time; last failure: {reason}")
            body = vm_body(config, placement, name, script, tags, public_key)
            try:
                poller = self._vms.begin_create_or_update(self._resource_group, name, body)
                poller.wait(timeout=min(60.0, remaining))
                if poller.done() and _vm(poller.result()).provisioning_state == "Failed":
                    raise HttpResponseError("The VM ended up in the Failed state")
                return placement
            except HttpResponseError as error:
                code = _error_code(error)
                reason = f"{placement}: {code}"
                log.warning("Could not create %s on %s: %s", name, placement, error.message)
                self._remove_failed(name, deadline)
                if code not in CAPACITY_ERRORS:
                    raise LaunchError(reason) from error
            except AzureError as error:
                # Network trouble. The VM may exist, so clean up before giving up.
                self._remove_failed(name, deadline)
                raise LaunchError(str(error)) from error
        raise LaunchError(f"No capacity for {config.name}; last failure: {reason}")

    def delete(self, name: str) -> None:
        with contextlib.suppress(ResourceNotFoundError):
            self._vms.begin_delete(self._resource_group, name, force_deletion=True, polling=False)

    def set_tag(self, vm: Vm, key: str, value: str | None) -> None:
        """Set a tag, or remove it when the value is None. An update replaces all tags."""
        tags = {k: v for k, v in vm.tags.items() if k != key}
        if value is not None:
            tags[key] = value
        self._vms.begin_update(self._resource_group, vm.name, {"tags": tags}, polling=False)

    def _remove_failed(self, name: str, deadline: float) -> None:
        try:
            poller = self._vms.begin_delete(self._resource_group, name, force_deletion=True)
            poller.wait(timeout=max(1.0, min(60.0, deadline - time.monotonic())))
        except ResourceNotFoundError:
            pass
        except AzureError as error:
            log.warning("Could not remove the failed VM %s: %s", name, error)


def _error_code(error: HttpResponseError) -> str:
    return getattr(error.error, "code", None) or "Unknown"


def _vm(item: Any) -> Vm:
    properties = item.properties if getattr(item, "properties", None) is not None else item
    return Vm(
        name=item.name,
        created=properties.time_created or datetime.now(UTC),
        provisioning_state=properties.provisioning_state or "",
        tags=dict(item.tags or {}),
    )
