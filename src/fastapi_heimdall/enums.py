from enum import auto, StrEnum, unique
from fastapi_heimdall.errors import HeimdallTypeError
from fastapi_heimdall.errors import HeimdallValueError

class OnCacheFailure(StrEnum):
    FAIL_OPEN = auto()
    FAIL_CLOSED = auto()

class CountMode(StrEnum):
    ALL = auto()
    FAILURES = auto()

@unique
class IdentityComponentKind(StrEnum) :

    REQUEST_BASED = auto(), "r"
    ARGUMENT_BASED = auto(), "a"
    MODEL_BASED = auto(), "m"
    CUSTOM = auto(),  "c"


    def __new__(cls, value : str, code: str):

        if not isinstance(code,str) :
            raise HeimdallTypeError("code must be str")

        if not code.isalpha() or not code.islower():
            raise HeimdallValueError("code must be lowercase alphabetic string ")

        if any(member.code == code for member in cls.__members__.values()) :
            raise HeimdallValueError(f"Duplicate code {code} found!")

        
        obj = str.__new__(cls,value)
        obj._value_ = value          # Sets the canonical .value for lookups
        obj.__code = code
        obj.__order = len(cls.__members__) 

        return obj

    @property
    def order(self):
        return self.__order

    @property
    def code(self):
        return self.__code

class _PolicyKeyOrders(StrEnum) :

    MINUTE_RULE = auto()
    HOUR_RULE = auto()
    DAY_RULE = auto() 
    LOCKOUT = auto()
    STRIKE = auto() 


    def __new__(cls,value : str) :
        obj = str.__new__(cls,value)
        obj.__order = len(cls.__members__) 
        return obj 

    @property
    def order(self):
        return self.__order

class KeyScopes(StrEnum) :

    ENDPOINT = auto()
    BUDGET = auto()

class ActionKind(StrEnum) :

    REJECT = auto()
    LOCKOUT = auto()
    ESCALATE = auto()
