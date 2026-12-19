from typing import Any
from typing import TYPE_CHECKING

from fastapi_heimdall.contants import PolicyConstants

__all__ = [
    "ClaimedIdentityLockoutError",
    "DuplicateComponentError",
    "DuplicateComponentNameError",
    "DuplicateIdentityError",
    "DuplicatePolicyNameError",
    "DuplicateWindowError",
    "EmptyPolicySetError",
    "HeimdallError",
    "HeimdallRuntimeError",
    "HeimdallTypeError",
    "HeimdallValueError",
    "IdentityComponentCountError",
    "IdentityKeyClashError",
    "IdentityResolverError",
    "InvalidFailureStatusError",
    "InvalidIdentityResolverError",
    "MissingIdentity",
    "PolicyCountError",
    "RuleCountError",
    "SharedIdentityResetError",
    "UnboundEndpointError",
]

if TYPE_CHECKING:
    from fastapi_heimdall.identity.components import _IdentityComponent
    from fastapi_heimdall.policy import Policy
    from fastapi_heimdall.rules import Rule


class HeimdallError(Exception):
    pass


class HeimdallTypeError(HeimdallError, TypeError):
    pass


class HeimdallValueError(HeimdallError, ValueError):
    pass


class HeimdallRuntimeError(HeimdallError, RuntimeError):
    pass


class MissingIdentity(HeimdallError):
    def __init__(self, identity_name: str) -> None:
        super().__init__(f"identity value missing: {identity_name}")
        self.identity_name = identity_name


class IdentityResolverError(HeimdallError):
    def __init__(self, identity_name: str, detail: str) -> None:
        super().__init__(f"identity resolver {identity_name!r} failed: {detail}")
        self.identity_name = identity_name


class InvalidIdentityResolverError(HeimdallError):

    def __init__(self,passed : Any) :
        super().__init__(f"identity resolver must be callable(ctx: IdentityContext), got {passed}")
        self.passed_resolver = passed

class DuplicateWindowError(HeimdallValueError):
    def __init__(self, policy_name: str, existing: Rule, duplicate: Rule) -> None:
        super().__init__(
            f"policy {policy_name!r} has two rules for window {existing.window.key_name!r} "
            f"(limits {existing.limit} and {duplicate.limit}); "
            f"each window may appear in at most one rule"
        )
        self.policy_name = policy_name
        self.existing = existing
        self.duplicate= duplicate 


class RuleCountError(HeimdallValueError):

    def __init__(self, policy_name: str, count: int) -> None:
        super().__init__(
            f"policy {policy_name!r} has {count} rules; it must have between 1 and 3"
        )
        self.policy_name = policy_name
        self.count = count


class SharedIdentityResetError(HeimdallValueError):
    def __init__(self, policy_name: str, identity_name: str) -> None:
        super().__init__(
            f"policy {policy_name!r} cannot use reset_on_success: every part of its identity "
            f"{identity_name!r} is shared, so one caller could reset the counter for everyone "
            f"by succeeding with their own account"
        )
        self.policy_name = policy_name
        self.identity_name = identity_name


class ClaimedIdentityLockoutError(HeimdallValueError):
    def __init__(self, policy_name: str, identity_name: str, action: object) -> None:
        super().__init__(
            f"policy {policy_name!r} cannot use {type(action).__name__}: every part of its "
            f"identity {identity_name!r} is claimed, so anyone could lock out the owner of a "
            f"value; use Reject, or add a proven part to the identity"
        )
        self.policy_name = policy_name
        self.identity_name = identity_name
        self.action = action


class InvalidFailureStatusError(HeimdallValueError):
    def __init__(self, owner: str, statuses: object, detail: str) -> None:
        super().__init__(f"{owner}: invalid failure_statuses {statuses!r}: {detail}")
        self.owner = owner
        self.statuses = statuses


class EmptyPolicySetError(HeimdallValueError):
    def __init__(self) -> None:
        super().__init__("a policy set needs at least one policy")


class DuplicateIdentityError(HeimdallValueError):
    def __init__(self, first: Policy, second: Policy) -> None:
        super().__init__(
            f"policies {first.name!r} and {second.name!r} both use identity {first.key_by.name!r}; "
            f"every policy in a set needs a different identity, otherwise they would share counters"
        )
        self.first = first
        self.second = second


class DuplicatePolicyNameError(HeimdallValueError):
    def __init__(self, first: Policy, second: Policy) -> None:
        super().__init__(
            f"two policies in the set are named {first.name!r}; policy names in a set must be "
            f"different, so errors and logs can tell them apart"
        )
        self.name = first.name
        self.first = first
        self.second = second


class IdentityComponentCountError(HeimdallValueError):
    def __init__(self, component_names: tuple[str, ...], maximum: int) -> None:
        super().__init__(
            f"an identity may combine at most {maximum} components, got {len(component_names)}: "
            f"{' | '.join(component_names)}"
        )
        self.component_names = component_names
        self.maximum = maximum


class DuplicateComponentNameError(HeimdallValueError):
    def __init__(self, name: str) -> None:
        super().__init__(
            f"identity component {name!r} is used twice in one composite; each component name "
            f"may appear once, otherwise two parts would write the same key segment"
        )
        self.name = name


class DuplicateComponentError(HeimdallValueError):
    def __init__(self, first: _IdentityComponent, second: _IdentityComponent) -> None:
    
        super().__init__(
            f"similar identity component {first.name!r} appears on either side of |; "
            f"combine each component only once"
        )
        self.first = first
        self.second = second


class PolicyCountError(HeimdallValueError):

    

    def __init__(self, count: int) -> None:
        super().__init__(
            f"a policy set may hold at most {PolicyConstants.MAX_POLICIES} policies, got {count}; every policy adds "
            f"keys to the single atomic check each request runs"
        )
        self.count = count


class IdentityKeyClashError(HeimdallValueError):
    def __init__(self, first: Policy, second: Policy) -> None:
        signature = ", ".join(f"{kind}[{name}]" for kind, name in first.key_signature)
        super().__init__(
            f"policies {first.name!r} and {second.name!r} use identities with the same kinds and "
            f"names ({signature}); their Redis keys would collide whenever their values are equal, "
            f"so give one of the identities a different name"
        )
        self.first = first
        self.second = second


class UnboundEndpointError(HeimdallRuntimeError):
    def __init__(self, owner: str) -> None:
        super().__init__(f"{owner}: cannot freeze a limit with no routes; bind found no route for this endpoint")
        self.owner = owner
