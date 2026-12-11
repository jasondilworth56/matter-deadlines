import os
from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderConfig:
    """The fake provider's knobs. Compose sets them through environment variables."""

    failure_rate: float
    timeout_rate: float
    webhook_delay_seconds: float
    key_retention_seconds: float
    webhook_url: str
    webhook_secret: str
    # Longer than the app's 5 s read timeout, so a hung send is a timeout to the app.
    hang_seconds: float = 10.0

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "ProviderConfig":
        """Read the knobs from the environment. A missing variable raises KeyError."""
        return cls(
            failure_rate=float(env["PROVIDER_FAILURE_RATE"]),
            timeout_rate=float(env["PROVIDER_TIMEOUT_RATE"]),
            webhook_delay_seconds=float(env["PROVIDER_WEBHOOK_DELAY_SECONDS"]),
            key_retention_seconds=float(env["PROVIDER_KEY_RETENTION_SECONDS"]),
            webhook_url=env["PROVIDER_WEBHOOK_URL"],
            webhook_secret=env["WEBHOOK_SECRET"],
        )
