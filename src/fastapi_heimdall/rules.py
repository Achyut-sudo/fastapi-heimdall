from dataclasses import dataclass, field
from typing import Literal

from fastapi_heimdall.windows import Window
from fastapi_heimdall.errors import HeimdallTypeError
from fastapi_heimdall.errors import HeimdallValueError

__all__ = [
    "DayRule",
    "HourRule",
    "MinuteRule",
    "Rule",
    "Window",
]


@dataclass(frozen=True, slots=True)
class Rule:
    limit: int
    window: Window

    def __post_init__(self) -> None:
        if type(self.limit) is not int or self.limit < 1:
            raise HeimdallValueError(f"Rule limit must be a positive int, got {self.limit!r}")
        if not isinstance(self.window, Window):
            raise HeimdallTypeError(f"Rule window must be a Window, got {self.window!r}")

@dataclass(frozen=True,slots=True)
class HourRule(Rule) :

    limit : int 
    window : Literal[Window.HOUR] = field(init=False,default=Window.HOUR)

@dataclass(frozen=True,slots=True)
class MinuteRule(Rule) :

    limit : int 
    window : Literal[Window.MINUTE] = field(init=False,default=Window.MINUTE)

@dataclass(frozen=True,slots=True)
class DayRule(Rule) :

    limit : int 
    window : Literal[Window.DAY] = field(init=False,default=Window.DAY)

