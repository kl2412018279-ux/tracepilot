"""Runtime configuration, read from the environment."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    gateway_url: str = "http://127.0.0.1:8200"
    # Upper bound on how long a caller of this API waits for a response.
    request_deadline_seconds: float = 1.0
    # Budget for one payment gateway call; must stay below the request deadline.
    gateway_timeout_seconds: float = 0.5

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            gateway_url=os.getenv("FREIGHTFLOW_GATEWAY_URL", cls.gateway_url),
            request_deadline_seconds=float(
                os.getenv("FREIGHTFLOW_REQUEST_DEADLINE_SECONDS", cls.request_deadline_seconds)
            ),
            gateway_timeout_seconds=float(
                os.getenv("FREIGHTFLOW_GATEWAY_TIMEOUT_SECONDS", cls.gateway_timeout_seconds)
            ),
        )
