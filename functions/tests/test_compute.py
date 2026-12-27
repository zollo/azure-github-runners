"""Runs the real Azure SDK against a fake Resource Manager endpoint."""

import base64
import json
import time
from dataclasses import replace
from unittest.mock import Mock

import pytest
from azure.core.credentials import AccessToken
from azure.core.pipeline.transport import HttpTransport
from azure.core.rest._http_response_impl import HttpResponseImpl
from azure.mgmt.compute import ComputeManagementClient

from ghrunners.compute import Compute, LaunchError, Placement, placements, vm_body


class Credential:
    def get_token(self, *scopes, **kwargs):
        return AccessToken("token", int(time.time()) + 3600)


class Arm(HttpTransport):
    def __init__(self):
        self.vms = {}
        self.calls = []
        self.create_errors = []
        self.async_failure = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def open(self):
        pass

    def close(self):
        pass

    def sleep(self, seconds):
        pass

    def send(self, request, **kwargs):
        path = request.url.split("?")[0]
        name = path.rsplit("/", 1)[1]
        body = json.loads(request.content) if getattr(request, "content", None) else None
        self.calls.append((request.method, name, body))
        status, data = self.respond(request.method, name, path, body)
        return self.response(request, status, data)

    def respond(self, method, name, path, body):
        if name == "virtualMachines":
            return 200, {"value": list(self.vms.values())}
        if name == "instanceView":
            return 200, {"statuses": [{"code": "PowerState/stopped"}]}
        if method == "PUT":
            if self.create_errors:
                return 409, {"error": {"code": self.create_errors.pop(0), "message": "no"}}
            state = "Failed" if self.async_failure else "Succeeded"
            vm = {
                "name": name,
                "tags": body["tags"],
                "properties": {"provisioningState": state, "timeCreated": "2026-12-28T11:00:00Z"},
            }
            self.async_failure = None
            self.vms[name] = vm
            return 201, vm
        if method == "PATCH":
            self.vms[name]["tags"] = body["tags"]
            return 200, self.vms[name]
        if name not in self.vms:
            return 404, {"error": {"code": "ResourceNotFound", "message": "gone"}}
        if method == "DELETE":
            del self.vms[name]
            return 200, None
        return 200, self.vms[name]

    def response(self, request, status, data):
        content = b"" if data is None else json.dumps(data).encode()
        return HttpResponseImpl(
            request=request,
            internal_response=Mock(),
            status_code=status,
            reason="",
            headers={"content-type": "application/json"},
            content_type="application/json",
            stream_download_generator=lambda *args, **kwargs: iter([content]),
        )


@pytest.fixture
def arm():
    return Arm()


@pytest.fixture
def azure(arm):
    client = ComputeManagementClient(
        Credential(), "sub", transport=arm, polling_interval=0, retry_total=0
    )
    return Compute(client, "runners", "ghr")


def launch(azure, config, name="ghr-linux-1"):
    return azure.launch(config, name, "zollo/app", "#!/bin/bash\n", time.monotonic() + 60)


def test_placement_order(config):
    config = replace(config, vm_sizes=("a", "b"), zones=("1", "2"))
    order = [(p.size, p.zone, p.spot) for p in placements(config)]
    assert order[:4] == [("a", "1", True), ("a", "2", True), ("b", "1", True), ("b", "2", True)]
    assert order[4] == ("a", "1", False)
    assert all(p.spot for p in placements(replace(config, on_demand_failover=False)))
    assert not any(p.spot for p in placements(replace(config, spot=False)))


def test_vm_life_cycle(azure, arm, config):
    placement = launch(azure, config)
    assert placement == Placement("Standard_D2s_v5", None, True)
    [vm] = azure.list_vms()
    assert (vm.config, vm.owner, vm.ephemeral, vm.created.year) == (
        "linux",
        "zollo/app",
        True,
        2026,
    )
    azure.set_tag(vm, "ghr:idle-since", "now")
    assert azure.get_vm(vm.name).tags == {**vm.tags, "ghr:idle-since": "now"}
    azure.set_tag(azure.get_vm(vm.name), "ghr:idle-since", None)
    assert azure.get_vm(vm.name).tags == vm.tags
    assert azure.is_powered_off(vm.name)
    azure.delete(vm.name)
    azure.delete(vm.name)
    assert azure.get_vm(vm.name) is None


def test_ignores_vms_of_other_deployments(azure, arm):
    arm.vms["other"] = {"name": "other", "tags": {"ghr:environment": "x"}, "properties": {}}
    arm.vms["untagged"] = {"name": "untagged", "properties": {}}
    assert azure.list_vms() == []
    assert azure.get_vm("other") is None


def test_tries_the_next_placement_without_capacity(azure, arm, config):
    arm.create_errors = ["SkuNotAvailable", "OperationNotAllowed"]
    assert launch(azure, config) == Placement("Standard_D2s_v5", None, False)


def test_stops_at_a_configuration_error(azure, arm, config):
    arm.create_errors = ["InvalidParameter"]
    with pytest.raises(LaunchError, match="InvalidParameter"):
        launch(azure, config)
    assert sum(call[0] == "PUT" for call in arm.calls) == 1


def test_cleans_up_a_vm_that_fails_after_it_was_accepted(azure, arm, config):
    arm.async_failure = True
    with pytest.raises(LaunchError):
        launch(azure, config)
    assert arm.vms == {}


def test_reports_no_capacity_anywhere(azure, arm, config):
    arm.create_errors = ["AllocationFailed"] * 4
    with pytest.raises(LaunchError, match="No capacity"):
        launch(azure, config)


def test_vm_body(config):
    config = replace(
        config,
        public_ip=True,
        network_security_group_id="/nsg",
        identity_ids=("/id",),
        os_disk={"ephemeral_placement": "NvmeDisk", "size_gb": 64},
    )
    body = vm_body(config, Placement("s", "2", True), "vm", "script", {"a": "b"}, "ssh-rsa x")
    properties = body["properties"]
    assert body["zones"] == ["2"]
    assert body["identity"]["userAssignedIdentities"] == {"/id": {}}
    assert properties["priority"] == "Spot"
    assert base64.b64decode(properties["osProfile"]["customData"]) == b"script"
    nic = properties["networkProfile"]["networkInterfaceConfigurations"][0]["properties"]
    assert nic["deleteOption"] == "Delete"
    assert nic["networkSecurityGroup"] == {"id": "/nsg"}
    public = nic["ipConfigurations"][0]["properties"]["publicIPAddressConfiguration"]
    assert public["properties"]["deleteOption"] == "Delete"
    disk = properties["storageProfile"]["osDisk"]
    assert disk["diffDiskSettings"]["placement"] == "NvmeDisk"
    assert disk["deleteOption"] == "Delete"
    regular = vm_body(config, Placement("s", None, False), "vm", "x", {}, "k")
    assert "zones" not in regular
    assert "priority" not in regular["properties"]
