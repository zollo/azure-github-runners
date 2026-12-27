import time
from dataclasses import replace

import pytest

from ghrunners.launcher import Launcher
from ghrunners.messages import ScaleUpMessage
from ghrunners.scale_up import scale_up


def message(job_id=1, **overrides):
    values = {
        "runner_config": "linux",
        "job_id": job_id,
        "owner": "zollo",
        "repo": "app",
        "queued_at": time.time(),
    }
    return ScaleUpMessage(**{**values, **overrides})


@pytest.fixture
def run(github, compute, queue):
    def run(settings, *messages):
        launcher = Launcher(settings, github, compute)
        scale_up(settings, github, compute, launcher, queue, list(messages))

    return run


def test_launches_a_registered_runner_and_checks_later(run, make_settings, github, compute, queue):
    run(make_settings(), message())
    [(name, owner, script)] = compute.launched
    assert name.startswith("ghr-linux-")
    assert owner == "zollo/app"
    assert "GHR_REGISTRATION=jit-config" in script
    assert github.registered == [("zollo/app", name)]
    [(retry, delay)] = queue.scale_ups
    assert (retry.launches, delay) == (1, 300)


def test_stops_retrying_after_the_limit(run, make_settings, compute, queue):
    run(make_settings(), message(launches=2))
    assert len(compute.launched) == 1
    assert not queue.scale_ups


def test_skips_jobs_that_are_no_longer_queued(run, make_settings, github, compute, queue):
    github.queued = {1: False}
    run(make_settings(), message())
    assert not compute.launched
    assert not queue.scale_ups


def test_launches_when_the_first_check_fails_but_not_on_retries(
    run, make_settings, github, compute
):
    github.queued = {1: OSError(), 2: OSError()}
    run(make_settings(), message(1), message(2, launches=1))
    assert len(compute.launched) == 1


def test_respects_the_maximum_and_defers_the_rest(run, make_settings, config, compute, queue):
    compute.add("ghr-linux-a")
    compute.add("ghr-linux-gone", state="Deleting")
    compute.add("ghr-other-b", config="other")
    settings = make_settings(replace(config, maximum_count=2, job_retry_max_attempts=0))
    run(settings, message(1), message(2), message(3))
    assert len(compute.launched) == 1
    assert [(m.job_id, m.deferrals, d) for m, d in queue.scale_ups] == [(2, 1, 30), (3, 1, 30)]


def test_defers_and_unregisters_when_there_is_no_capacity(
    run, make_settings, github, compute, queue
):
    compute.fail_launch = True
    run(make_settings(), message(deferrals=2))
    assert github.deleted == [101]
    [(deferred, delay)] = queue.scale_ups
    assert (deferred.deferrals, deferred.launches, delay) == (3, 0, 120)


def test_gives_up_when_the_job_is_too_old(run, make_settings, compute, queue):
    compute.fail_launch = True
    run(make_settings(), message(queued_at=time.time() - 86400))
    assert not queue.scale_ups


def test_defers_when_azure_cannot_be_reached(run, make_settings, compute, queue):
    compute.list_vms = lambda: 1 / 0
    run(make_settings(), message())
    assert not compute.launched
    assert queue.scale_ups[0][0].deferrals == 1


def test_organization_runners_register_with_the_organization(run, make_settings, config, github):
    run(make_settings(replace(config, organization_runners=True)), message())
    assert github.registered[0][0] == "zollo"


def test_message_round_trip():
    original = message(launches=1)
    assert ScaleUpMessage.from_json(original.to_json()) == original
    ids = {m.message_id for m in (original, original.launched(), original.deferred())}
    assert len(ids) == 3
