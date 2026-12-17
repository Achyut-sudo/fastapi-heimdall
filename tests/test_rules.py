import pytest

from fastapi_heimdall.rules import DayRule, HourRule, MinuteRule, Rule
from fastapi_heimdall.windows import Window


def test_window_seconds_and_key_name():
    assert Window.MINUTE.seconds == 60
    assert Window.HOUR.seconds == 3600
    assert Window.DAY.seconds == 86400
    assert [w.key_name for w in Window] == ["minute", "hour", "day"]


def test_rule_valid():
    rule = Rule(5, Window.MINUTE)
    assert rule.limit == 5
    assert rule.window is Window.MINUTE


def test_rule_is_immutable_and_hashable():
    rule = Rule(5, Window.MINUTE)
    with pytest.raises(AttributeError):
        rule.limit = 6
    assert rule == Rule(5, Window.MINUTE)
    assert len({rule, Rule(5, Window.MINUTE)}) == 1


@pytest.mark.parametrize("limit", [0, -1, 1.5, "5", True, None])
def test_rule_rejects_bad_limit(limit):
    with pytest.raises(ValueError):
        Rule(limit, Window.MINUTE)


@pytest.mark.parametrize("window", [60, "minute", None])
def test_rule_rejects_bad_window(window):
    with pytest.raises(TypeError):
        Rule(5, window)


@pytest.mark.parametrize(
    ("shortcut", "window"),
    [(MinuteRule, Window.MINUTE), (HourRule, Window.HOUR), (DayRule, Window.DAY)],
)
def test_shortcuts_fix_their_window(shortcut, window):
    rule = shortcut(5)
    assert (rule.limit, rule.window) == (5, window)
    assert isinstance(rule, Rule)


@pytest.mark.parametrize("shortcut", [MinuteRule, HourRule, DayRule])
def test_shortcut_window_cannot_be_passed(shortcut):
    with pytest.raises(TypeError):
        shortcut(5, Window.DAY)


@pytest.mark.parametrize("shortcut", [MinuteRule, HourRule, DayRule])
@pytest.mark.parametrize("limit", [0, -1, 1.5, True])
def test_shortcut_limit_is_validated(shortcut, limit):
    with pytest.raises(ValueError):
        shortcut(limit)


def test_shortcut_is_not_equal_to_the_plain_rule():
    assert HourRule(5) != Rule(5, Window.HOUR)
    assert HourRule(5) == HourRule(5)


def test_shortcuts_are_immutable():
    with pytest.raises(AttributeError):
        HourRule(5).limit = 6
