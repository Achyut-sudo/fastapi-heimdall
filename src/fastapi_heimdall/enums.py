from enum import auto, StrEnum

class OnCacheFailure(StrEnum):
    FAIL_OPEN = auto()
    FAIL_CLOSED = auto()

class CountMode(StrEnum):
    ALL = auto()
    FAILURES = auto()

class IdentityComponentKind(StrEnum) :

    REQUEST_BASED = auto()
    ARGUMENT_BASED = auto()
    MODEL_BASED = auto()
    CUSTOM = auto()

    @property
    def order(self) :
        return list(IdentityComponentKind).index(self)
