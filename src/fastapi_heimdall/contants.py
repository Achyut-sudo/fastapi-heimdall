from enum import IntEnum, StrEnum
import re
import uuid


class LibraryConstants :

    LIBRARY_NAME = "heimdall"


class NameConstants :

    REGEX = re.compile(r"[A-Za-z0-9_.\-]+")
    MAX_LENGTH = 64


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

    COMPONENT_NAME_PATTERN = "{kind}[{name}]"
    COMPONENT_VALUE_PATTERN = "{length}[{value}]"
    COMPONENT_JOINER = "|"


    MAX_COMPONENTS = 5
    
class PolicyConstants :

    MAX_POLICIES = 5

class KeyConstants :

    DEFAULT_PREFIX = "rl"
    JOINER = ":"
    ENDPOINT_CODE_LENGTH = 12
    IDENTITY_HASH_LENGTH = 16
    BUDGET_SCOPE = "budget"
    BUDGET_SCOPE_PATTERN = "{scope}[{name}]"
    LOCKOUT_SUFFIX = "lockout"
    STRIKES_SUFFIX = "strikes"


class IdentityComponentKindConstants :
    pass 

class LogConstants :

    DEFAULT_LOGGER_NAME = "fastapi_heimdall"


class LimitContants :

    ENDPOITNT_METHOD_TAG_NAME = F"__{LibraryConstants.LIBRARY_NAME}_limit__"
