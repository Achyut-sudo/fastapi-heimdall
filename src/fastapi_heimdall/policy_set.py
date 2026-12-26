import inspect
from typing import Self

from fastapi_heimdall.constants import PolicyConstants
from fastapi_heimdall.enums import OnCacheFailure
from fastapi_heimdall.errors import DuplicateIdentityError
from fastapi_heimdall.errors import DuplicatePolicyNameError
from fastapi_heimdall.errors import EmptyPolicySetError
from fastapi_heimdall.errors import IdentityKeyClashError
from fastapi_heimdall.errors import PolicyCountError
from fastapi_heimdall.identity import Identity
from fastapi_heimdall.policy import Policy
from fastapi_heimdall.errors import HeimdallTypeError


class PolicySet(tuple) :

    __slots__ = ()

    def __new__(cls, *policies : Policy) -> Self :

        if not policies :
            raise EmptyPolicySetError()

        if len(policies) > PolicyConstants.MAX_POLICIES :
            raise PolicyCountError(len(policies))

        for policy in policies :
            if not isinstance( policy , Policy) :
                raise HeimdallTypeError(f"every item of a policy set must be a Policy, got {type(policy).__name__}")
        
        for i in range(len(policies)) :

            policy_a = policies[i]

            for j in range(i+1,len(policies)) :

                policy_b = policies[j]

                if policy_a.name == policy_b.name :
                    raise DuplicatePolicyNameError(policy_a, policy_b)

                if policy_a.key_by == policy_b.key_by :
                    raise DuplicateIdentityError(policy_a, policy_b)

                if policy_a.key_signature == policy_b.key_signature :
                    raise IdentityKeyClashError(policy_a, policy_b)
                
        return super().__new__(
            cls, 
            sorted(
                policies, 
                key = lambda policy : policy.key_orders
            )
        )

    @property
    def identities(self) -> tuple[Identity, ...] :
        return tuple(policy.key_by for policy in self)

    @property
    def on_cache_failure(self) -> OnCacheFailure :
        if any(policy.on_cache_failure is OnCacheFailure.FAIL_CLOSED for policy in self) :
            return OnCacheFailure.FAIL_CLOSED
        return OnCacheFailure.FAIL_OPEN

    def check_signature(self, signature : inspect.Signature, endpoint_name : str) -> None :
        for policy in self :
            policy.key_by.check_signature(signature, endpoint_name)

    def __repr__(self) -> str :
        return f"PolicySet({', '.join(policy.name for policy in self)})"
    