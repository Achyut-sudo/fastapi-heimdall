import hashlib 
import re
from urllib.parse import urlparse
from fastapi_heimdall.errors import HeimdallTypeError
from fastapi_heimdall.errors import HeimdallValueError
from fastapi_heimdall.constants import NameConstants


def is_number(val: object) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def check_name(name: str, label: str = "name") -> None:
    if type(name) is not str or not NameConstants.REGEX.fullmatch(name):
        raise HeimdallValueError(f"{label} must match {NameConstants.REGEX.pattern}, got {name!r}")
    if len(name) > NameConstants.MAX_LENGTH:
        raise HeimdallValueError(
            f"{label} must be at most {NameConstants.MAX_LENGTH} characters, got {len(name)}: {name[:20]!r}..."
        )


def is_failure_status(status: object) -> bool:
    return type(status) is int and 400 <= status <= 499

def cover_strings(val : str, start: str ="{", end :str= "}") :
    return f"{start}{val}{end}"


def hash_sha256(text : str, length : int) -> str :

    if not isinstance(text,str) :
        raise HeimdallTypeError(f"text must be a str, got {type(text).__name__}")

    if type(length) is not int :
        raise HeimdallTypeError(f"length must be an int, got {length!r}")

    if length<= 0 :
        raise HeimdallValueError(f"length must be positive, got {length}")

    if length > 64 :
        raise HeimdallValueError(f"length must be at most 64 (the size of a SHA-256 hex digest), got {length}")


    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:length]





_HTTP_METHOD_REGEX = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+")


def validate_http_method(method : str) -> str :
    if not isinstance(method, str) :
        raise HeimdallTypeError(f"http method must be a str, got {method!r}")
    if not _HTTP_METHOD_REGEX.fullmatch(method) :
        raise HeimdallValueError(f"invalid http method {method!r}: must be an HTTP token (letters, digits or !#$%&'*+-.^_`|~)")
    return str.upper(method)



_PATH_REGEX = re.compile(r"^\/(?:[a-zA-Z0-9\-._~%!$&'()*+,;=:@{}]+\/?)*$")

def validate_endpoint_url(v: str) -> str:
    parsed = urlparse(v)

    # 1. Reject full URLs, fragments, or malformed paths
    if parsed.scheme or parsed.netloc or parsed.fragment or not _PATH_REGEX.match(parsed.path):
        raise HeimdallValueError(f"Invalid endpoint url: {v}")

    # 2. Prevent path traversal segments like /api/../admin
    if ".." in parsed.path.split("/"):
        raise HeimdallValueError(f"Path traversal not allowed in endpoint url: {v}")

    # # 3. Optional: Normalize query params so ?b=2&a=1 and ?a=1&b=2 produce the same key
    # if parsed.query:
    #     sorted_query = urlencode(sorted(parse_qsl(parsed.query)))
    #     return f"{parsed.path}?{sorted_query}"

    return parsed.path


def check_exempt_value(exempt : object, owner : str) -> None :
    if exempt is None or exempt is False or callable(exempt) :
        return
    if exempt is True :
        raise HeimdallValueError(
            f"{owner}: exempt=True would exempt every request and switch the limit off; "
            f"to remove a limit, remove its decorator"
        )
    raise HeimdallTypeError(f"{owner}: exempt must be None or a callable, got {exempt!r}")
