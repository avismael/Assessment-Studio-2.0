"""Per-tenant AI settings resolved against the deployment defaults.

The tenant stores only a provider name and a daily job quota; either may be
``None`` to inherit. Nothing here holds credentials: an adapter is built by
name from :mod:`app.ai.providers`, where unknown names fail closed as
``disabled``.
"""

from dataclasses import dataclass
from typing import Any

from app.ai import providers

INHERIT = "inherit"
PROVIDERS = ("disabled", "synthetic")
CHOICES = (INHERIT, *PROVIDERS)
MIN_DAILY_JOB_QUOTA = 0
MAX_DAILY_JOB_QUOTA = 10000
DEFAULT_PROVIDER = "disabled"
DEFAULT_DAILY_JOB_QUOTA = 50


class InvalidSettings(ValueError):
    """Raised when a tenant setting is outside the administration contract."""


@dataclass(frozen=True)
class Choice:
    """The tenant's stored preference; ``None`` means inherit."""

    provider: str | None
    daily_job_quota: int | None


def normalize_provider(value: Any) -> str | None:
    """Map ``inherit`` to ``None`` and validate the allowed provider names."""
    if not isinstance(value, str):
        raise InvalidSettings("invalid provider")
    name = value.strip()
    if name not in CHOICES:
        raise InvalidSettings("invalid provider")
    return None if name == INHERIT else name


def normalize_quota(value: Any) -> int | None:
    """Accept ``None`` or an integer inside the bounded daily quota."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidSettings("invalid daily_job_quota")
    if not MIN_DAILY_JOB_QUOTA <= value <= MAX_DAILY_JOB_QUOTA:
        raise InvalidSettings("invalid daily_job_quota")
    return value


def deployment_provider_name(state: Any) -> str:
    """Name of the adapter chosen at startup, failing closed as disabled."""
    name = providers.adapter_name(getattr(state, "ai_provider", None))
    return DEFAULT_PROVIDER if name is None else name


def deployment_quota(state: Any) -> int:
    """Daily job quota configured for the whole deployment."""
    return int(getattr(state, "ai_daily_job_quota", DEFAULT_DAILY_JOB_QUOTA))


def effective_provider(choice: Choice, state: Any) -> str:
    """The institution's provider when set, otherwise the deployment default."""
    return choice.provider or deployment_provider_name(state)


def effective_quota(choice: Choice, state: Any) -> int:
    """The institution's quota when set, otherwise the deployment default."""
    quota = choice.daily_job_quota
    return deployment_quota(state) if quota is None else quota


def resolve_provider(state: Any, choice: Choice) -> Any:
    """Return the adapter for one job, caching named adapters on app state."""
    if choice.provider is None:
        return state.ai_provider
    adapter = state.ai_providers.get(choice.provider)
    if adapter is None:
        adapter = providers.build(choice.provider)
        state.ai_providers[choice.provider] = adapter
    return adapter
