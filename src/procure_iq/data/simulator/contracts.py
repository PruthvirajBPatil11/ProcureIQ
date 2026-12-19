"""Hypothetical supplier terms, clearly separate from actual contracts."""

from decimal import Decimal
from collections.abc import Iterator

from procure_iq.core.config import AppConfig
from procure_iq.core.domain import ProductType
from procure_iq.data.contracts import ContractTerms, InventoryItem
from procure_iq.data.simulator.settings import SimulatorSettings


def supplier_terms(
    items: tuple[InventoryItem, ...], config: AppConfig, settings: SimulatorSettings,
) -> Iterator[ContractTerms]:
    for item in items:
        lot = config.risk.min_lot_hotel if (
            item.product_type == ProductType.HOTEL
        ) else config.risk.min_lot_flight
        if lot > item.capacity:
            raise ValueError(f'minimum lot exceeds capacity: {item.product_id}')
        for mode in ("pre_buy", "allotment", "top_up"):
            yield ContractTerms(
                product_id=item.product_id, mode=mode, min_lot=lot,
                advance_payment_share=Decimal(1 if mode == "pre_buy" else 0),
                salvage_share=Decimal(str(settings.prebuy_salvage_share)) if (
                    mode == "pre_buy"
                ) else Decimal(0),
                release_days=settings.allotment_release_days if mode == "allotment" else 0,
            )
