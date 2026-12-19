"""Streaming integrity checks and measured quality statistics."""

from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from procure_iq.data.contracts import InventoryItem
from procure_iq.data.simulator.world import Checkpoint


@dataclass
class QualityAccumulator:
    catalog: dict[str, InventoryItem]
    counts: Counter = field(default_factory=Counter)
    previous_key: tuple[str, date] | None = None
    previous_confirmed: int = 0
    previous_lead: int | None = None

    def observe(self, checkpoint: Checkpoint) -> None:
        market, records, oracle = checkpoint
        item = self.catalog[market.product_id]
        key = (market.product_id, market.stay_date)
        if market.capacity != item.capacity or market.currency != item.currency:
            raise ValueError("market row inconsistent with catalog")
        if oracle.product_id != market.product_id or oracle.stay_date != market.stay_date or (
            oracle.observed_at != market.observed_at
        ):
            raise ValueError("oracle join mismatch")
        if key == self.previous_key:
            if market.starting_confirmed != self.previous_confirmed or (
                self.previous_lead is not None and market.lead_days >= self.previous_lead
            ):
                raise ValueError("checkpoint sequence invalid")
        elif market.starting_confirmed:
            raise ValueError("new service-date inventory must start empty")
        else:
            self.counts["product_service_dates"] += 1
        if any(
            r.product_id != market.product_id or r.stay_date != market.stay_date
            or r.booking_ts != market.observed_at or r.currency != market.currency
            for r in records
        ):
            raise ValueError("booking event join mismatch")
        if len(set(r.record_id for r in records)) != len(records):
            raise ValueError("duplicate booking ids at checkpoint")
        if sum(r.units for r in records if r.cancelled) != market.cancellations:
            raise ValueError("cancellations do not reconcile")
        if sum(r.units for r in records if not r.cancelled) != market.bookings:
            raise ValueError("bookings do not reconcile")
        if oracle.accepted_units != market.bookings:
            raise ValueError("oracle accepted units mismatch")
        self.previous_key, self.previous_confirmed = key, market.confirmed
        self.previous_lead = market.lead_days
        self.counts["market_observations"] += 1
        self.counts["booking_records"] += len(records)
        self.counts["booked_units"] += market.bookings
        self.counts["cancelled_units"] += market.cancellations
        self.counts["sold_out_checkpoints"] += int(market.sold_out_flag)
        self.counts["event_affected_checkpoints"] += int(bool(market.known_event_ids))
        self.counts["oracle_rejected_units"] += oracle.rejected_units
        self.counts[f"{market.product_type.value}_observations"] += 1
        if market.lead_days == 0:
            self.counts["final_confirmed_units"] += market.confirmed

    def report(self) -> dict:
        return {"status": "passed", "counts": dict(sorted(self.counts.items()))}
