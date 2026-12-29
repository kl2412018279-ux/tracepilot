"""Shipment booking."""

import uuid
from dataclasses import dataclass

from freightflow.payments import PaymentClient


@dataclass
class Shipment:
    id: str
    destination: str
    amount_cents: int
    status: str
    authorization_id: str


class ShipmentService:
    def __init__(self, payments: PaymentClient) -> None:
        self._payments = payments
        self._shipments: dict[str, Shipment] = {}

    async def book(self, destination: str, amount_cents: int) -> Shipment:
        shipment_id = f"shp_{uuid.uuid4().hex[:8]}"
        authorization_id = await self._payments.authorize(shipment_id, amount_cents)
        shipment = Shipment(shipment_id, destination, amount_cents, "booked", authorization_id)
        self._shipments[shipment_id] = shipment
        return shipment

    def get(self, shipment_id: str) -> Shipment | None:
        return self._shipments.get(shipment_id)
