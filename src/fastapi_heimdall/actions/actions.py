from abc import ABC, abstractmethod
from dataclasses import dataclass
import json 
import random
from typing import ClassVar

from fastapi_heimdall.constants import ActionConstants
from fastapi_heimdall.constants import LockoutActionConstants
from fastapi_heimdall.constants import RandomLockoutActionConstants
from fastapi_heimdall.constants import RejectActionConstants
from fastapi_heimdall.errors import HeimdallTypeError
from fastapi_heimdall.errors import HeimdallValueError

_system_random = random.SystemRandom()

def _check_seconds(name: str, value: object) -> None:
    if type(value) is not int or value < 1:
        raise HeimdallValueError(f"{name} must be a positive int, got {value!r}")


def _check_report(value: object) -> None:

    if type(value) is not bool:
        raise HeimdallTypeError(f"report_retry_after must be a bool, got {value!r}")

class Action(ABC) :

    __slots__ = ()


    __action_name__ : ClassVar[str | None] = None

    def script_json(self) -> str :
        return json.dumps(self.script_args())

    def script_args(self) -> dict  :
        return {
            ActionConstants.LOCKOUT_NAME_SCRIPT_ARG_NAME :  self.action_name()
        }


    @classmethod
    def action_name(cls) -> str :

        if not getattr(cls, "__action_name__", None )  :
            raise NotImplementedError("method not Implemented")

        return cls.__action_name__
    


@dataclass(frozen=True, slots=True)
class Reject(Action):

    __action_name__ : ClassVar[str] = RejectActionConstants.ACTION_NAME



class LockoutAction(Action, ABC):

    report_retry_after : bool

    @abstractmethod
    def durations(self) -> list :
        ...

    def script_args(self) -> dict  :
        return super().script_args() | {
            ActionConstants.REPORT_RETRY_SCRIPT_ARG_NAME : self.report_retry_after,
            ActionConstants.DURATIONS_SCRIPT_ARG_NAME : self.durations()
        } 

        
@dataclass(frozen=True, slots=True)
class Lockout(LockoutAction):
    seconds: int
    report_retry_after: bool = True

    __action_name__ : ClassVar[str] =  LockoutActionConstants.ACTION_NAME

    def __post_init__(self) -> None:
        _check_seconds("Lockout seconds", self.seconds)
        _check_report(self.report_retry_after)

    def durations(self) -> list[int]:
        return [self.seconds]
    

@dataclass(frozen=True, slots=True)
class RandomLockout(LockoutAction):
    min: int
    max: int
    report_retry_after: bool = True

    __action_name__ : ClassVar[str] = RandomLockoutActionConstants.ACTION_NAME

    def __post_init__(self) -> None:
        _check_seconds("RandomLockout min", self.min)
        _check_seconds("RandomLockout max", self.max)
        if self.min > self.max:
            raise HeimdallValueError(f"RandomLockout min ({self.min}) must be <= max ({self.max})")
        _check_report(self.report_retry_after)

    def durations(self) -> list[int]:
        return [_system_random.randint(self.min, self.max)]
