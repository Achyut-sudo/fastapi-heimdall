import json

import pytest

from fastapi_heimdall.enums import CountMode, OnCacheFailure
from fastapi_heimdall.actions import (
    EscalatingLockout,
    ExponentialLockoutMode,
    LinearLockoutMode,
    Lockout,
    LockoutAction,
    RandomLockout,
    Reject,
)


def escalating(**overrides):
    config = dict(base=60, mode=ExponentialLockoutMode(2), max=480, reset_after=3600)
    return EscalatingLockout(**(config | overrides))


def test_enums():
    assert {m.name for m in OnCacheFailure} == {"FAIL_OPEN", "FAIL_CLOSED"}
    assert {m.name for m in CountMode} == {"ALL", "FAILURES"}


def test_reject_takes_no_arguments_and_never_reports():
    assert Reject() == Reject()
    assert not hasattr(Reject(), "report_retry_after")
    assert Reject().script_args() == {"lockout_name": "reject"}
    with pytest.raises(TypeError):
        Reject(report_retry_after=True)


def test_lockout_script_args():
    assert Lockout(900).script_args() == {"lockout_name": "lockout", "report_retry": True, "durations": [900]}
    assert Lockout(900, report_retry_after=False).script_args()["report_retry"] is False


@pytest.mark.parametrize("seconds", [0, -5, 1.5, "900", True, None])
def test_lockout_rejects_bad_seconds(seconds):
    with pytest.raises(ValueError):
        Lockout(seconds)


def test_report_retry_after_must_be_bool():
    with pytest.raises(TypeError):
        Lockout(900, report_retry_after=1)
    with pytest.raises(TypeError):
        RandomLockout(1, 2, report_retry_after="yes")


def test_random_lockout_uses_lockout_branch_with_one_duration_in_range():
    lock = RandomLockout(60, 120)
    args = lock.script_args()
    assert args["lockout_name"] == "lockout"
    assert len(args["durations"]) == 1
    assert all(60 <= lock.durations()[0] <= 120 for _ in range(200))
    assert RandomLockout(30, 30).durations() == [30]


@pytest.mark.parametrize("bounds", [(0, 10), (10, 0), (20, 10), (1.5, 10), (10, True)])
def test_random_lockout_rejects_bad_bounds(bounds):
    with pytest.raises(ValueError):
        RandomLockout(*bounds)


def test_lockouts_share_base_class():
    assert isinstance(Lockout(9), LockoutAction)
    assert isinstance(RandomLockout(1, 2), LockoutAction)
    assert isinstance(escalating(), LockoutAction)
    assert not isinstance(Reject(), LockoutAction)


@pytest.mark.parametrize(
    ("mode", "base", "max_", "expected"),
    [
        (ExponentialLockoutMode(2), 60, 480, (60, 120, 240, 480)),
        (ExponentialLockoutMode(3), 60, 500, (60, 180, 500)),
        (ExponentialLockoutMode(1.5), 10, 100, (10, 15, 22, 34, 51, 76, 100)),
        (LinearLockoutMode(30), 60, 150, (60, 90, 120, 150)),
        (LinearLockoutMode(25), 60, 150, (60, 85, 110, 135, 150)),
        (LinearLockoutMode(1), 60, 60, (60,)),
    ],
)
def test_escalating_steps(mode, base, max_, expected):
    assert escalating(mode=mode, base=base, max=max_)._base_steps_list == expected


def test_escalating_step_limit():
    escalating(base=1, mode=LinearLockoutMode(1), max=20)
    with pytest.raises(ValueError):
        escalating(base=1, mode=LinearLockoutMode(1), max=21)


def test_escalating_durations_without_jitter_are_the_steps():
    assert escalating().durations() == [60, 120, 240, 480]


def test_escalating_durations_with_jitter_stay_within_bounds():
    lock = escalating(max_jitter=0.5)
    for _ in range(500):
        durations = lock.durations()
        assert len(durations) == 4
        assert all(type(d) is int and 1 <= d <= 480 for d in durations)
        assert 30 <= durations[0] <= 90


def test_escalating_durations_never_zero():
    lock = escalating(base=1, mode=LinearLockoutMode(1), max=3, max_jitter=0.5)
    assert all(min(lock.durations()) >= 1 for _ in range(500))


def test_escalating_script_json():
    args = json.loads(escalating(reset_after=600).script_json())
    assert args["lockout_name"] == "escalate"
    assert args["report_retry"] is True
    assert args["reset_after"] == 600
    assert args["durations"] == [60, 120, 240, 480]


@pytest.mark.parametrize(
    "overrides",
    [
        dict(base=0),
        dict(max=30),
        dict(reset_after=0),
        dict(max_jitter=0.6),
        dict(max_jitter=-0.1),
    ],
)
def test_escalating_rejects_bad_values(overrides):
    with pytest.raises(ValueError):
        escalating(**overrides)


@pytest.mark.parametrize("jitter", [0.6, -0.1])
def test_escalating_jitter_message(jitter):
    with pytest.raises(ValueError, match=rf"^max_jitter must be between 0\.0 and 0\.5, got {jitter}$"):
        escalating(max_jitter=jitter)


@pytest.mark.parametrize("overrides", [dict(max_jitter=0), dict(mode="linear"), dict(report_retry_after=1)])
def test_escalating_rejects_bad_types(overrides):
    with pytest.raises(TypeError):
        escalating(**overrides)


@pytest.mark.parametrize(
    ("factory", "value", "error"),
    [
        (LinearLockoutMode, 0, ValueError),
        (LinearLockoutMode, -1, ValueError),
        (LinearLockoutMode, True, TypeError),
        (LinearLockoutMode, "30", TypeError),
        (LinearLockoutMode, 1.5, TypeError),
        (LinearLockoutMode, 30.0, TypeError),
        (ExponentialLockoutMode, 1, ValueError),
        (ExponentialLockoutMode, 0.5, ValueError),
    ],
)
def test_modes_reject_bad_values(factory, value, error):
    with pytest.raises(error):
        factory(value)


def test_escalating_is_hashable_and_compares_by_config():
    mode = ExponentialLockoutMode(2)
    a = escalating(mode=mode)
    b = escalating(mode=mode)
    assert a == b
    assert hash(a) == hash(b)


def test_actions_are_immutable():
    with pytest.raises(AttributeError):
        Lockout(900).seconds = 1
    with pytest.raises(AttributeError):
        RandomLockout(1, 2).min = 0
    with pytest.raises(AttributeError):
        escalating().base = 1


def test_exponential_factor_may_be_a_float():
    assert ExponentialLockoutMode(1.5).factor == 1.5


def test_one_jitter_per_call_scales_every_step_alike(monkeypatch):
    lock = escalating(max_jitter=0.5)
    draws = iter([1.25, 0.5, 0.5, 0.5])
    monkeypatch.setattr(EscalatingLockout, "get_new_jitter", lambda self: next(draws))
    assert lock.durations() == [75, 150, 300, 480]
