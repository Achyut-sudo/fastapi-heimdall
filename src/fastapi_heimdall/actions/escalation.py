from abc import ABC, abstractmethod
from dataclasses import dataclass ,field
from typing import ClassVar

from fastapi_heimdall.actions.actions import LockoutAction, _check_report, _check_seconds, _system_random
from fastapi_heimdall.constants import EscalatingLockoutActionConstants
from fastapi_heimdall.utils import is_number
from fastapi_heimdall.errors import HeimdallTypeError
from fastapi_heimdall.errors import HeimdallValueError

class EscalatingLockoutMode(ABC) :


    def __init__(self,value,attr_name,min_value) :
        self.__validate_init_value(value,attr_name, min_value)
        setattr(self,attr_name,value)
        self.attr_name = attr_name
        

    @staticmethod
    def __validate_init_value(value,attr_name, limit ) :

        if not is_number(value) : 
            raise HeimdallTypeError(f"{attr_name} must be an int or float")
        if value <= limit:
            raise HeimdallValueError(f"{attr_name} must be > {limit}") 

    @property
    def value(self) :
        return getattr(self,self.attr_name)

    @abstractmethod
    def next_value(self,prev_value, crnt_strike) -> int|float :
        ... 
    
class LinearLockoutMode(EscalatingLockoutMode) :

    def __init__(self,step) :
        if type(step) is not int :
            raise HeimdallTypeError(f"step must be an int, got {type(step).__name__}")
        super().__init__(step,"step", 0)

    def next_value(self, prev_value, crnt_strike):
        return prev_value +  self.step


class ExponentialLockoutMode(EscalatingLockoutMode) :

    def __init__(self,factor) :
        super().__init__(factor,"factor", 1)

    def next_value(self, prev_value, crnt_strike):

        return prev_value*self.factor
            
@dataclass(frozen=True, slots=True)
class EscalatingLockout(LockoutAction):

    base : int 
    mode : EscalatingLockoutMode
    max : int 
    reset_after : int 
    max_jitter : float  = 0.0
    report_retry_after: bool = True

    _base_steps_list : tuple[int, ...] = field(init=False, default=(), compare=False, repr=False)

    __action_name__ : ClassVar[str] = EscalatingLockoutActionConstants.ACTION_NAME


    def __post_init__(self) -> None: 
        _check_seconds("base",self.base)
        _check_seconds("max",self.max)
        _check_seconds("reset_after", self.reset_after)
        if self.max < self.base :
            raise HeimdallValueError("max must be  >= base")
        _check_report(self.report_retry_after)
        if not isinstance(self.mode,EscalatingLockoutMode) :
            raise HeimdallTypeError(f"mode must be of type {EscalatingLockoutMode}")

        if not isinstance(self.max_jitter,float) :
            raise HeimdallTypeError("max_jitter must be a float")

        if not (0 <= self.max_jitter <= EscalatingLockoutActionConstants.MAX_JITTER_VALUE) :
            raise HeimdallValueError(
                f"max_jitter must be between 0.0 and {EscalatingLockoutActionConstants.MAX_JITTER_VALUE}, "
                f"got {self.max_jitter!r}"
            )

        crnt = self.base
        steps = [self.base]
        step_count = 1

        while crnt < self.max :

            crnt = min(
                self.mode.next_value(
                    crnt,
                    step_count + 1
                ),
                self.max
            )
            step_count += 1

            if step_count > EscalatingLockoutActionConstants.STEPS_LIMIT :
                raise HeimdallValueError(f"provided config produces lock steps more the allowed {EscalatingLockoutActionConstants.STEPS_LIMIT}")
            steps.append(min(round(crnt), self.max))

        object.__setattr__(self, "_base_steps_list", tuple(steps))


    def get_new_jitter(self) :
        jitter_range = (
            1 - self.max_jitter, 
            1 + self.max_jitter
        )
        return _system_random.uniform(*jitter_range)

    def durations(self) -> list[int] :
        jitter = self.get_new_jitter()
        return [
            max(1, min(round(base_value * jitter), self.max))
            for base_value in self._base_steps_list
        ]

    def script_args(self) -> dict :
        return super().script_args() | {
            EscalatingLockoutActionConstants.RESET_AFTER_SCRIPT_ARG_NAME : self.reset_after
        }

type LockoutMode =  LinearLockoutMode | ExponentialLockoutMode
