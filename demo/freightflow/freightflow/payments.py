"""Client for the external payment gateway."""

import httpx

from freightflow.config import Settings
from freightflow.telemetry import Telemetry


class PaymentError(Exception):
    """The gateway declined the payment or could not be reached."""


class PaymentClient:
    def __init__(self, settings: Settings, telemetry: Telemetry) -> None:
        self._settings = settings
        self._telemetry = telemetry

    async def authorize(self, shipment_id: str, amount_cents: int) -> str:
        """Authorize a payment and return the gateway's authorization id."""
        with self._telemetry.span("POST /authorizations", "client", peer="payment-gateway"):
            async with httpx.AsyncClient(
                base_url=self._settings.gateway_url,
                timeout=None,
            ) as client:
                try:
                    response = await client.post(
                        "/authorizations",
                        json={"reference": shipment_id, "amount_cents": amount_cents},
                    )
                    response.raise_for_status()
                except httpx.HTTPError as exc:
                    raise PaymentError(f"payment gateway call failed: {type(exc).__name__}") from exc
                return str(response.json()["authorization_id"])
