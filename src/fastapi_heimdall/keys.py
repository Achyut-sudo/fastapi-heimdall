import hashlib
from dataclasses import dataclass
from dataclasses import field
from types import MappingProxyType

from fastapi_heimdall.actions import EscalatingLockout
from fastapi_heimdall.actions import Reject
from fastapi_heimdall.budget import Budget
from fastapi_heimdall.contants import KeyConstants
from fastapi_heimdall.enums import KeyScopes
from fastapi_heimdall.enums import _PoliyKeyOrders
from fastapi_heimdall.errors import HeimdallTypeError
from fastapi_heimdall.errors import HeimdallValueError
from fastapi_heimdall.identity.context import IdentityContext
from fastapi_heimdall.limits import _Limit
from fastapi_heimdall.limits import _Route
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.settings import KeySettings
from fastapi_heimdall.utils import cover_strings
from fastapi_heimdall.utils import validate_endpoint_url
from fastapi_heimdall.windows import Window



def _sha256_hex(text : str, length : int) -> str :
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:length]


def endpoint_route_hash(route_template : str) -> str :
    if type(route_template) is not str or not route_template.startswith("/") :
        raise HeimdallValueError(f"route template must be a str starting with '/', got {route_template!r}")
    validate_endpoint_url(route_template)
    return _sha256_hex(route_template, KeyConstants.ENDPOINT_CODE_LENGTH)

def identity_hash(resolved : str) -> str :
    return _sha256_hex(resolved, KeyConstants.IDENTITY_HASH_LENGTH)

@dataclass(frozen=True, slots=True)
class PolicyKeys :

    keys : MappingProxyType[_PoliyKeyOrders,str]

    __key_builder_method_prefix = "build_key_for_"

    __BUILDERS = None 


    @classmethod
    def __get_method_key_enum(cls,method) :

        if not method.__name__.startswith(cls.__key_builder_method_prefix) :
            raise HeimdallValueError(f"method name must start with {cls.__key_builder_method_prefix}")

        enum_value = method.__name__[len(cls.__key_builder_method_prefix):]

        enum = None 
        try :
            enum = _PoliyKeyOrders(enum_value)
        except ValueError :
            raise HeimdallValueError(f"no _PoliyKeyOrders  enum found for {enum_value}")

        return enum

    @classmethod
    def __get_method_name(cls,enum) :

        method_name = f"{cls.__key_builder_method_prefix}{enum.value}"
        
        method = getattr(cls,method_name,None) 
        if method is None :
            raise HeimdallValueError(f"No method found for enum : {enum}")

        return method



    @classmethod
    def get_key_builders_method(cls) :

        if cls.__BUILDERS is None :

            cls.__BUILDERS = MappingProxyType(
                {
                    enum : cls.__get_method_name(enum)
                    for enum in _PoliyKeyOrders
                }
            )

        return cls.__BUILDERS



    @classmethod
    def build_key_for_minute_rule(cls, key_base : str, policy : Policy) :
        if policy.minute_rule is None :
            return None 
        return KeyConstants.JOINER.join((key_base,str(Window.MINUTE.key_name)))

    @classmethod
    def build_key_for_hour_rule(cls, key_base : str, policy : Policy) :
        if policy.hour_rule is None :
            return None
        return KeyConstants.JOINER.join((key_base,str(Window.HOUR.key_name)))

    @classmethod
    def build_key_for_day_rule(cls, key_base : str, policy : Policy) :
        if policy.day_rule is None :
            return None
        return KeyConstants.JOINER.join((key_base,str(Window.DAY.key_name)))

    @classmethod
    def build_key_for_lockout(cls, key_base : str, policy : Policy) :
        if isinstance(policy.on_limit_exceeded, Reject) :
            return None
        return KeyConstants.JOINER.join((key_base,KeyConstants.LOCKOUT_SUFFIX))

    @classmethod
    def build_key_for_strike(cls, key_base : str, policy : Policy) :
        if not isinstance(policy.on_limit_exceeded, EscalatingLockout) :
            return None
        return KeyConstants.JOINER.join((key_base,KeyConstants.STRIKES_SUFFIX))


    @classmethod
    def new(cls,route : _Route,  key_settings : KeySettings , policy : Policy, limit : _Limit, ctx :IdentityContext) :

        if not isinstance(key_settings, KeySettings) :
            raise HeimdallTypeError(f"key_settings must be a KeySettings, got {type(key_settings).__name__}")
        if not isinstance(policy, Policy) :
            raise HeimdallTypeError(f"policy must be a Policy, got {type(policy).__name__}")
        if not isinstance(route, _Route) :
            raise HeimdallTypeError(f"route must be a _Route, got {type(route).__name__}")
        if not isinstance(limit, _Limit) :
            raise HeimdallTypeError(f"limit must be a _Limit, got {type(limit).__name__}")
        if not isinstance(ctx, IdentityContext) :
            raise HeimdallTypeError(f"ctx must be an IdentityContext, got {type(ctx).__name__}")

        identity_name = policy.key_by.key_name(use_code= False if key_settings.long_keys else True)
        value = policy.resolve(ctx)

        if not key_settings.hash_value :
            raise HeimdallValueError(
                "hash_value=False (raw identity values in keys) is not supported yet: raw values can "
                "contain the key's structure characters, and their encoding is not decided"
            )
        value = identity_hash(value)
        scope = limit.scope_value(route)
    
        if limit.scope is KeyScopes.ENDPOINT : 
            scope = endpoint_route_hash(scope)

        anchor = cover_strings(
            KeyConstants.JOINER.join(
                (
                    identity_name,
                    value
                )
            )
        )
        
        key_base = KeyConstants.JOINER.join(
            (
                key_settings.prefix,
                scope,anchor
            )
        )

        keys = MappingProxyType(
            {
                enum : key
                for enum, builder in cls.get_key_builders_method().items()
                if (key := builder(key_base, policy)) is not None
            }
        )

        return cls(keys)

    def script_keys(self) :
        return self.keys 

    @property
    def minute_rule_key(self) -> str | None  :
        return self.keys.get(_PoliyKeyOrders.MINUTE_RULE,None)

    @property
    def hour_rule_key(self) -> str | None  :
        return self.keys.get(_PoliyKeyOrders.HOUR_RULE,None)

    @property
    def day_rule_key(self) -> str | None :
        return self.keys.get(_PoliyKeyOrders.DAY_RULE,None)

    @property
    def rules(self) -> tuple[str, ...] :
        return tuple(

            rule_key 
            for rule_key in (
                self.minute_rule_key, 
                self.hour_rule_key, 
                self.day_rule_key
            ) if rule_key is not None 
        )

    @property
    def lockout(self) -> str | None :
        return self.keys.get(_PoliyKeyOrders.LOCKOUT)

    @property
    def strikes(self) -> str | None :
        return self.keys.get(_PoliyKeyOrders.STRIKE)


PolicyKeys.get_key_builders_method() # do not remove its valid of validation on import , fail fast 


