from dataclasses import replace
from datetime import timedelta

import pytest
from conftest import NOW

from ghrunners.config import Pool, PoolSchedule
from ghrunners.messages import TerminateMessage
from ghrunners.scale_down import scale_down, terminate

VM = "ghr-linux-1"


@pytest.fixture
def run(github, compute, make_settings):
    def run(settings=None, minutes=0):
        scale_down(settings or make_settings(), github, compute, NOW + timedelta(minutes=minutes))

    return run


def test_keeps_a_busy_runner_and_resets_its_markers(run, github, compute):
    compute.add(VM, idle_since=(NOW - timedelta(hours=1)).isoformat())
    github.add(VM, busy=True)
    run()
    assert not compute.deleted
    assert "ghr:idle-since" not in compute.vms[VM].tags


def test_removes_an_idle_runner_only_after_confirmation(run, github, compute):
    compute.add(VM)
    github.add(VM, id=7)
    run()
    assert not compute.deleted
    run(minutes=5)
    assert compute.deleted == [VM]
    assert github.deleted == [7]


def test_keeps_an_idle_runner_that_just_took_a_job(run, github, compute):
    compute.add(VM)
    github.add(VM)
    run()
    listed = dict(github.runners)
    github.list_runners = lambda scope: listed
    github.add(VM, busy=True)
    run(minutes=5)
    assert not compute.deleted
    assert "ghr:idle-since" not in compute.vms[VM].tags


def test_keeps_a_young_idle_runner(run, github, compute):
    compute.add(VM, age=2)
    github.add(VM)
    run()
    assert "ghr:idle-since" not in compute.vms[VM].tags


def test_gives_a_booting_runner_time(run, github, compute):
    compute.add(VM, age=3)
    github.add(VM, online=False)
    run()
    assert not compute.deleted
    assert "ghr:orphan-since" not in compute.vms[VM].tags


@pytest.mark.parametrize("registered", [True, False])
def test_removes_a_runner_that_never_came_up(run, github, compute, registered):
    compute.add(VM)
    if registered:
        github.add(VM, id=7, online=False)
    run()
    assert not compute.deleted
    run(minutes=5)
    assert compute.deleted == [VM]
    assert github.deleted == ([7] if registered else [])


def test_removes_a_finished_vm_at_once(run, compute):
    compute.add(VM, age=4)
    compute.powered_off.add(VM)
    run()
    assert compute.deleted == [VM]


def test_removes_a_failed_vm_at_once(run, compute):
    compute.add(VM, age=1, state="Failed")
    run()
    assert compute.deleted == [VM]


def test_never_deletes_blindly_when_github_is_down(run, github, compute):
    github.list_error = OSError()
    compute.add(VM, idle_since=(NOW - timedelta(hours=1)).isoformat())
    compute.powered_off.add(VM)
    compute.add("ghr-linux-old", age=7201)
    run()
    assert compute.deleted == ["ghr-linux-old"]


def test_respects_the_bypass_tag(run, compute):
    compute.add(VM, age=9999, bypass_removal="true")
    run()
    assert not compute.deleted


def test_keeps_the_newest_idle_runners_of_the_pool(run, make_settings, config, github, compute):
    pool = Pool("zollo/app", (PoolSchedule("0 8 * * *", 1),))
    settings = make_settings(replace(config, pool=pool))
    for name, age, id in (("ghr-linux-old", 60, 1), ("ghr-linux-new", 20, 2)):
        compute.add(name, age=age)
        github.add(name, id=id)
    run(settings)
    run(settings, minutes=5)
    assert compute.deleted == ["ghr-linux-old"]


def test_handles_vms_of_a_removed_configuration(run, github, compute):
    compute.add(VM, config="removed")
    github.add(VM)
    run()
    run(minutes=5)
    assert compute.deleted == [VM]


def test_terminate_checks_owner_and_mode(compute):
    message = TerminateMessage(VM, "Zollo", "App")
    terminate(compute, message)
    compute.add(VM, ephemeral="false")
    terminate(compute, message)
    compute.add(VM, owner="someone/else")
    terminate(compute, message)
    assert not compute.deleted
    compute.add(VM)
    terminate(compute, message)
    assert compute.deleted == [VM]
