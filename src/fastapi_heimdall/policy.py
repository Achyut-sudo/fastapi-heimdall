


from fastapi_heimdall.actions import Action
from fastapi_heimdall.actions import  Reject
from fastapi_heimdall.actions import LockoutAction
from fastapi_heimdall.enums import IdentityComponentKind
from fastapi_heimdall.enums import OnCacheFailure
from fastapi_heimdall.errors import ClaimedIdentityLockoutError
from fastapi_heimdall.errors import DuplicateWindowError
from fastapi_heimdall.errors import RuleCountError
from fastapi_heimdall.errors import SharedIdentityResetError
from fastapi_heimdall.identity import Identity
from fastapi_heimdall.identity import IdentityContext
from fastapi_heimdall.rules import Rule
from fastapi_heimdall.utils import check_name
from fastapi_heimdall.windows import Window
from fastapi_heimdall.errors import HeimdallTypeError

__all__ = [
    "OnCacheFailure",
    "Policy",
]





class Policy :

    def __init__(
        self,
        key_by : Identity, 
        *rules : Rule , 
        on_limit_exceeded : Action = Reject(), 
        on_cache_failure :OnCacheFailure = OnCacheFailure.FAIL_CLOSED, 
        reset_on_success : bool = False ,
        name : str | None = None 
    ) :
        if not isinstance(key_by, Identity) :
            raise HeimdallTypeError(f"policy key_by must be an Identity, got {type(key_by).__name__}")

        self.__key_by = key_by

        if name is not  None :
            check_name(name, "policy name")
        else :
            name = key_by.name

        self.__name = name 
        self.__rules = self._validate_rules(rules)
        self.__on_limit_exceeded = on_limit_exceeded
        self.__on_cache_failure = on_cache_failure
        self.__reset_on_success = reset_on_success

        self.__post_init__()

    def _validate_rules(self, rules) :

        validated_rules = {}

        if not 1 <= len(rules) <= 3 :
            raise RuleCountError(
                self.__name, 
                len(rules)
            )

        for rule in rules :

            if not isinstance(rule,Rule) :
                raise HeimdallTypeError(f"policy {self.__name!r}: every rule must be a Rule, got {type(rule).__name__}")
                

            existing = validated_rules.get(rule.window,None) 

            if existing is not None :
                raise DuplicateWindowError(
                    self.__name,
                    existing, 
                    rule 
                )
            
            validated_rules[rule.window] = rule 

        return validated_rules


    def __post_init__(self) :

        if not isinstance(self.__on_limit_exceeded,Action) :
            raise HeimdallTypeError(
                f"policy {self.__name!r}: on_limit_exceeded must be Reject, Lockout, RandomLockout "
                f"or EscalatingLockout, got {type(self.__on_limit_exceeded).__name__}"
            )

        if not isinstance(self.__on_cache_failure,OnCacheFailure) :
            raise HeimdallTypeError(
                f"policy {self.__name!r}: on_cache_failure must be an OnCacheFailure, "
                f"got {self.__on_cache_failure!r}"
            )

        if not isinstance(self.__reset_on_success, bool ) :
            raise HeimdallTypeError(f"policy {self.__name!r}: reset_on_success must be a bool, got {self.__reset_on_success!r}")


        if self.__key_by.shared :
            if self.__reset_on_success :
                raise SharedIdentityResetError(self.__name, self.__key_by.name)

        if self.__key_by.claimed :
            if isinstance(self.__on_limit_exceeded,LockoutAction ) :
                raise ClaimedIdentityLockoutError(self.__name, self.__key_by.name, self.__on_limit_exceeded)

    def __eq__(self,other) :

        if not isinstance(other,Policy) :
            return NotImplemented

        return (
            self.key_by == other.key_by
            and self.__rules == other.__rules 
            and self.__on_limit_exceeded == other.__on_limit_exceeded
            and self.__on_cache_failure == other.__on_cache_failure
            and self.__reset_on_success == other.__reset_on_success
        )
    
    @property
    def name(self) -> str :
        return self.__name

    @property
    def key_by(self) -> Identity :
        return self.__key_by

    @property
    def rules(self) -> tuple[Rule, ...] :
        return tuple(self.__rules[window] for window in Window if window in self.__rules)

    @property
    def on_limit_exceeded(self) -> Action :
        return self.__on_limit_exceeded

    @property
    def on_cache_failure(self) -> OnCacheFailure :
        return self.__on_cache_failure

    @property
    def reset_on_success(self) -> bool :
        return self.__reset_on_success

    @property
    def key_signature(self) -> tuple[tuple[IdentityComponentKind,str], ...] :
        return self.__key_by.kind_name_pairs(False)

    @property
    def key_orders(self) -> tuple[tuple[int,str], ...] :
        return self.__key_by.kind_name_pairs(True)

    def identity_key_name(self,use_code : bool) :
        return self.__key_by.key_name(use_code)

    @property
    def minute_rule(self) :
        return self.get_rule(Window.MINUTE)

    @property
    def hour_rule(self) :
        return self.get_rule(Window.HOUR)

    @property
    def day_rule(self) :
        return self.get_rule(Window.DAY)

    def resolve(self, ctx: IdentityContext) :

        if not isinstance(ctx,IdentityContext) :
            raise HeimdallTypeError(f"policy {self.__name!r}: resolve needs an IdentityContext, got {type(ctx).__name__}")
        return self.__key_by.resolve(ctx)

    
    def get_rule(self, window : Window) :

        if not isinstance(window,Window) :
            raise HeimdallTypeError(
                f"policy {self.__name!r}: get_rule needs a Window (Window.MINUTE, Window.HOUR or Window.DAY), "
                f"got {window!r}"
            )

        return self.__rules.get(window,None)


