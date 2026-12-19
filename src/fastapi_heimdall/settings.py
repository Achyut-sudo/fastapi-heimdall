import logging
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from fastapi_heimdall.contants import KeyConstants
from fastapi_heimdall.contants import LogConstants
from fastapi_heimdall.utils import check_name
from fastapi_heimdall.errors import HeimdallTypeError
from fastapi_heimdall.errors import HeimdallValueError

__all__ = [
    "KeySettings",
    "LogSettings",
    "LoggerLike",
]

# logging.getLogger(LogConstants.DEFAULT_LOGGER_NAME).addHandler(logging.NullHandler())


@dataclass(frozen=True, slots=True)
class KeySettings :

    prefix : str = KeyConstants.DEFAULT_PREFIX
    long_keys : bool = False
    hash_value : bool= True  

    def __post_init__(self) :
        check_name(self.prefix, "key prefix")
        if type(self.long_keys) is not bool :
            raise HeimdallTypeError(f"long_keys must be a bool, got {self.long_keys!r}")

        if type(self.hash_value) is not bool :
            raise HeimdallTypeError(f"hash_value must be a bool, got {self.hash_value!r}")


    @property
    def use_code(self) -> bool :
        return not self.long_keys

@runtime_checkable
class LoggerLike(Protocol) :

    def debug(self, msg : str) -> None : ...

    def info(self, msg : str) -> None : ...

    def warning(self, msg : str) -> None : ...

    def error(self, msg : str) -> None : ...

    def getChild(self,  suffix : str) -> None : ...


class _NoOpLogger :

    __slots__ = ()

    def debug(self, msg : str) -> None :
        pass

    def info(self, msg : str) -> None :
        pass

    def warning(self, msg : str) -> None :
        pass

    def error(self, msg : str) -> None :
        pass

    def getChild(self, suffix : str) -> _NoOpLogger :
        return self 

    def __repr__(self) -> str :
        return "_NoOpLogger()"


@dataclass(frozen=True, slots=True)
class LogSettings :

    logger_name : str | None | bool = None
    log_values : bool = False
    log_hash_values : bool | None = None
    logger : LoggerLike = field(init=False, repr=False, compare=False)

    def __post_init__(self) :

        name = self.logger_name

        if name is False :
            logger = _NoOpLogger()
        elif name is None :
            logger = logging.getLogger(LogConstants.DEFAULT_LOGGER_NAME)
        elif type(name) is not str :
            raise HeimdallTypeError(f"logger_name must be None, False or a logger name, got {name!r}")
        elif name == "" :
            raise HeimdallValueError(
                "logger_name must not be empty: logging.getLogger('') is the root logger; pass 'root' to use it"
            )
        else :
            logger = logging.getLogger(name)

        if not isinstance(logger,LoggerLike) :
            raise HeimdallTypeError(
                f"logger must provide debug, info, warning and error methods, got {type(logger).__name__}"
            )

        if type(self.log_values) is not bool :
            raise HeimdallTypeError(f"log_values must be a bool, got {self.log_values!r}")

        if self.log_hash_values is not None and type(self.log_hash_values) is not bool :
            raise HeimdallTypeError(f"log_hash_values must be a bool or None, got {self.log_hash_values!r}")


        match(
            self.log_values , 
            self.log_hash_values is None
        ) :
            case(
                False,
                False
            ) :
                raise HeimdallValueError(
                    f"log_hash_values={self.log_hash_values} has no effect unless log_values=True"
                )

            case(
                True, 
                True
            ) :
                raise HeimdallValueError(
                    "log_hash_values must be a bool value, when log_values=True"
                ) 
            
            
        object.__setattr__(self, "logger", logger)

    @property
    def enabled(self) -> bool :
        return self.logger_name is not False

    @property
    def use_hash_values(self) -> bool :
        return self.log_values and self.log_hash_values 

    @property
    def use_raw_values(self) -> bool :
        return self.log_values and not self.log_hash_values 

    def get_logger(self, module_name : str) :

        check_name(module_name)

        return self.logger.getChild(module_name)

