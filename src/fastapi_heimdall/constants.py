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


class LockoutActionConstants :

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

class LimiterConstants :

    ENDPOINT_HIDDEN_REQUEST_NAME = "heimdall_request"


class LimitConstants :

    ENDPOINT_METHOD_TAG_NAME = F"__{LibraryConstants.LIBRARY_NAME}_tag__"
    SCOPE_RECORD_KEY = "fastapi_heimdall"
    ENDPOINT_SCOPE_VALUE_PATTERN = "{method}[{endpoint}]"
    ENDPOINT_SCOPE_VALUE_REGEX = re.compile(
        r"^(?P<method>[!#$%&'*+\-.^_`|~0-9A-Z]+)"
        r"\[(?P<endpoint>/(?:[a-zA-Z0-9\-._~%!$&'()*+,;=:@{}]+/?)*)\]$"
    )


class RateLimitedErrorConstants :

    STATUS_CODE = 429
    RETRY_AFTER_HEADER = "Retry-After"

    ERROR_KEY = "error"
    ERROR_DESCRIPTION_KEY = "error_description"
    RETRY_AFTER_KEY = "retry_after"

    ERROR = "rate_limited"
    ERROR_DESCRIPTION = "Too many attempts. Please try again later."


class StorageUnavailableErrorConstants :

    STATUS_CODE = 503

    ERROR_KEY = "error"
    ERROR_DESCRIPTION_KEY = "error_description"

    ERROR = "service_unavailable"
    ERROR_DESCRIPTION = "The service is temporarily unavailable. Please try again later."
    MESSAGE = "the rate-limit storage is unavailable"


class MissingIdentityErrorConstants :

    STATUS_CODE = 401

    ERROR_KEY = "error"
    ERROR_DESCRIPTION_KEY = "error_description"

    ERROR = "identity_missing"
    ERROR_DESCRIPTION = "The request is missing information required to process it."
