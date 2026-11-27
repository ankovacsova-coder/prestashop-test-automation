"""Public, non-sensitive environment definitions (4.3, 5.2).

`TEST_ENV` accepts only `training`; arbitrary URLs are never accepted.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True, slots=True)
class Environment:
    name: str
    base_url: str
    api_url: str


TRAINING = Environment(
    name="training",
    base_url="https://prestashop.tesena.com/",
    api_url="https://prestashop.tesena.com/api/",
)

ENVIRONMENTS: Mapping[str, Environment] = MappingProxyType({TRAINING.name: TRAINING})


class UnknownEnvironmentError(ValueError):
    pass


def get_environment(name: str) -> Environment:
    try:
        return ENVIRONMENTS[name]
    except KeyError:
        allowed = ", ".join(sorted(ENVIRONMENTS))
        raise UnknownEnvironmentError(
            f"Unknown environment {name!r}; allowed values: {allowed}"
        ) from None
