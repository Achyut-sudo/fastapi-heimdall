from enum import IntEnum, StrEnum
import uuid





class ActionConstants :

    LOCKOUT_NAME_SCRIPT_ARG_NAME = "lockout_name" 
    DURATIONS_SCRIPT_ARG_NAME = "durations"
    REPORT_RETRY_SCRIPT_ARG_NAME = "report_retry"

    # RETRY_AFTER_SCRIPT_RESULT_NAME = "retry_after"

class RejectActionConstants :


    ACTION_NAME = "reject"


class LockoutActionContants :

    ACTION_NAME = "lockout"

class RandomLockoutActionConstants :
    
    ACTION_NAME = "lockout"

class EscalatingLockoutActionConstants :


    ACTION_NAME = "escalate"

    MAX_JITTER_VALUE = 0.5 

    assert MAX_JITTER_VALUE < 1 

    RESET_AFTER_SCRIPT_ARG_NAME ="reset_after"

    STEPS_LIMIT = 20  






class IdentityConstants :

    IP_NAME = "ip"

    RESERVED_NAMES = frozenset({IP_NAME})

    VALUE_CONVERTERS = {
        StrEnum: lambda v: v.value,
        IntEnum: lambda v: str(v.value),
        str: lambda v: str.__str__(v),
        int: lambda v: int.__repr__(v),
        uuid.UUID: str,
    }
    SUPPORTED_VALUE_TYPES = tuple(VALUE_CONVERTERS)
    UNSUPPORTED_VALUE_TYPES = (bool,)

    COMPONENT_RESOLVED_VALUE_PATTERN = "{kind}[{name}]{value}"
    COMPONENT_JOINER = ":"

    MAX_COMPONENTS = 5
    
class PolicyConstants :

    MAX_POLICIES = 5