"""Carrier settlement: consumes delivery events and credits the carrier balance."""

from collections import defaultdict

from freightflow.telemetry import Telemetry


class SettlementHandler:
    def __init__(self, telemetry: Telemetry) -> None:
        self._telemetry = telemetry
        self.balances: dict[str, int] = defaultdict(int)

    def handle_delivery(self, event_id: str, carrier: str, amount_cents: int) -> int:
        """Credit the carrier for a completed delivery and return the new balance."""
        self.balances[carrier] += amount_cents
        self._telemetry.log(
            "INFO",
            "carrier credited",
            event_id=event_id,
            carrier=carrier,
            amount_cents=amount_cents,
            balance_cents=self.balances[carrier],
        )
        return self.balances[carrier]
