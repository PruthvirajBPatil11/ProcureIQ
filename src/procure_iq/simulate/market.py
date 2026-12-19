"""Load verified synthetic snapshots and build cutoff-safe candidates/outcomes.

The loader deliberately does not open oracle_outcomes.csv.gz, although dataset verification
checks its integrity as part of the manifest. Realized addressable demand is a declared proxy
from observed final confirmations, not latent rejected requests or actual TBO transactions.
"""

from collections.abc import Iterator
from collections import defaultdict
import csv
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_FLOOR
import gzip
import itertools
import json
from pathlib import Path

from procure_iq.core.config import AppConfig
from procure_iq.data.contracts import MarketObservation
from procure_iq.data.simulator.storage import verify_world
from procure_iq.simulate.contracts import (
    DecisionCandidate, OpportunityKey, SettlementOutcome, cents, decimal,
)
from procure_iq.simulate.settings import BacktestSettings


@dataclass(frozen=True, slots=True)
class HistorySummary:
    decision: MarketObservation
    final: MarketObservation
    future_units: int
    future_quote_sum: Decimal

    @property
    def net_increment(self) -> int:
        return max(0, self.final.confirmed - self.decision.confirmed)


@dataclass(frozen=True, slots=True)
class MarketDataset:
    dataset_id: str
    currency: str
    service_start: date
    service_end: date  # inclusive
    candidates_by_day: dict[date, tuple[DecisionCandidate, ...]]
    outcomes: dict[OpportunityKey, SettlementOutcome]
    settlement_by_day: dict[date, tuple[SettlementOutcome, ...]]


def read_rows(path: Path) -> Iterator[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        yield from csv.DictReader(handle)


def _summaries(path: Path, settings: BacktestSettings) -> Iterator[tuple[OpportunityKey, HistorySummary]]:
    """Bound raw-row storage to one product/service-date group."""
    seen = set()
    def key(row: dict) -> OpportunityKey:
        return OpportunityKey(row["product_id"], date.fromisoformat(row["stay_date"]))
    for product_key, rows in itertools.groupby(read_rows(path), key=key):
        if product_key in seen:
            raise ValueError("market observation groups must be contiguous and unique")
        seen.add(product_key)
        selected = []
        for row in rows:
            lead = int(row["lead_days"])
            if lead <= settings.decision_lead_days:
                selected.append(MarketObservation.model_validate(row))
        leads = [row.lead_days for row in selected]
        if not leads or leads[0] != settings.decision_lead_days or leads[-1] != 0:
            raise ValueError(f"missing decision/final checkpoint for {product_key}")
        if any(a <= b for a, b in zip(leads, leads[1:])):
            raise ValueError(f"invalid checkpoint sequence: {product_key}")
        if any(a.confirmed != b.starting_confirmed for a, b in zip(selected, selected[1:])):
            raise ValueError(f"checkpoint roll-forward mismatch: {product_key}")
        decision, final = selected[0], selected[-1]
        future = selected[1:]
        yield product_key, HistorySummary(
            decision=decision, final=final,
            future_units=sum(r.bookings for r in future),
            future_quote_sum=sum((r.market_price * r.bookings for r in future), Decimal(0)),
        )


def _prebuy_terms(path: Path) -> dict[str, tuple[int, Decimal]]:
    result = {}
    for row in read_rows(path):
        if row["mode"] != "pre_buy":
            continue
        key = row["product_id"]
        if key in result:
            raise ValueError(f"duplicate pre-buy contract: {key}")
        if Decimal(row["advance_payment_share"]) != 1:
            raise ValueError("Phase 2 requires fully prepaid inventory")
        min_lot, salvage_share = int(row["min_lot"]), Decimal(row["salvage_share"])
        if min_lot < 1 or not 0 <= salvage_share <= 1:
            raise ValueError("invalid pre-buy terms")
        result[key] = (min_lot, salvage_share)
    return result


def prepare_market(dataset: Path, config: AppConfig, settings: BacktestSettings) -> MarketDataset:
    verify_world(dataset)
    manifest = json.loads((dataset / "manifest.json").read_text(encoding="utf-8"))
    if manifest["provenance"] != "synthetic_not_tbo":
        raise ValueError("Phase 2 supports only the synthetic dataset contract")
    if manifest["currency"] != config.budget.currency:
        raise ValueError("dataset currency does not match budget")
    if settings.decision_lead_days not in manifest["settings"]["lead_days"]:
        raise ValueError("decision lead checkpoint absent in dataset")
    source_start = date.fromisoformat(manifest["service_start"])
    service_end = date.fromisoformat(manifest["service_end_exclusive"]) - timedelta(days=1)
    service_start = service_end - timedelta(days=settings.evaluation_days - 1)
    if service_start - timedelta(days=settings.comparison_lag_days) < source_start:
        raise ValueError("insufficient historical period; generate full world or reduce evaluation_days")
    history = dict(_summaries(dataset / "market_observations.csv.gz", settings))
    contracts = _prebuy_terms(dataset / "supplier_terms.csv.gz")
    catalog_ids = {row["product_id"] for row in read_rows(dataset / "catalog.csv.gz")}
    expected = manifest["catalog_products"] * manifest["service_days"]
    if len(history) != expected or len(catalog_ids) != manifest["catalog_products"]:
        raise ValueError("market history or catalog count mismatch")
    candidates = defaultdict(list)
    settlement_days = defaultdict(list)
    outcomes = {}
    for key, summary in history.items():
        if not service_start <= key.service_date <= service_end:
            continue
        if key.product_id not in catalog_ids or key.product_id not in contracts:
            raise ValueError(f"unknown product or missing pre-buy terms for {key}")
        previous_date = key.service_date - timedelta(days=settings.comparison_lag_days)
        prior = history.get(OpportunityKey(key.product_id, previous_date))
        if prior is None:
            raise ValueError(f"missing comparison history for {key}")
        obs = summary.decision
        available_at = prior.final.observed_at
        if available_at >= obs.observed_at:
            raise ValueError("historical outcome unavailable at decision time")
        terms_min, salvage = contracts[key.product_id]
        policy_min = config.risk.min_lot_hotel if obs.product_type.value == "hotel" else (
            config.risk.min_lot_flight
        )
        unit_cost = cents(obs.supplier_price * (1 - decimal(settings.prebuy_discount)))
        if unit_cost <= 0:
            raise ValueError("rounded acquisition cost is zero")
        finance = cents(unit_cost * decimal(config.optimize.annual_cost_of_capital) *
                        Decimal(settings.decision_lead_days) / Decimal(365))
        candidate = DecisionCandidate(
            key=key, decision_at=obs.observed_at, product_type=obs.product_type.value,
            city=obs.city, currency=obs.currency, capacity=obs.capacity, confirmed=obs.confirmed,
            current_bookings=obs.bookings, current_searches=obs.searches,
            event_ids=obs.known_event_ids, market_quote=obs.market_price,
            supplier_quote=obs.supplier_price, unit_cost=unit_cost,
            financed_unit_cost=unit_cost + finance, salvage_share=salvage,
            min_lot=max(terms_min, policy_min), max_units=obs.capacity - obs.confirmed,
            history_service_date=previous_date, history_available_at=available_at,
            history_net_increment=prior.net_increment,
        )
        sale_quote = (summary.future_quote_sum / summary.future_units
                      if summary.future_units else obs.market_price)
        addressable_units = int((Decimal(summary.net_increment) *
                                 decimal(settings.addressable_share)).to_integral_value(
                                     rounding=ROUND_FLOOR))
        outcome = SettlementOutcome(
            key=key, final_confirmed=summary.final.confirmed,
            net_increment=summary.net_increment, addressable_units=addressable_units,
            sale_price=cents(sale_quote * decimal(settings.sale_quote_multiplier)),
        )
        candidates[obs.observed_at.date()].append(candidate)
        outcomes[key] = outcome
        settlement_days[key.service_date].append(outcome)
    if len(outcomes) != settings.evaluation_days * len(catalog_ids):
        raise ValueError("incomplete evaluation window")
    return MarketDataset(
        dataset_id=manifest["dataset_id"], currency=manifest["currency"],
        service_start=service_start, service_end=service_end,
        candidates_by_day={day: tuple(rows) for day, rows in candidates.items()},
        outcomes=outcomes,
        settlement_by_day={day: tuple(rows) for day, rows in settlement_days.items()},
    )
