"""Offline market-file adapter implementing the data source port."""

from collections.abc import Iterator
import csv
import gzip
from pathlib import Path

from procure_iq.core.config import AppConfig
from procure_iq.core.interfaces import Record
from procure_iq.core.registry import Registry
from procure_iq.data.contracts import MarketObservation
from procure_iq.data.simulator.storage import verify_world


class MarketFileSource:
    def __init__(self, dataset: Path):
        self.dataset = dataset

    def records(self, config: AppConfig) -> Iterator[Record]:
        verify_world(self.dataset)
        with gzip.open(
            self.dataset / "market_observations.csv.gz", "rt", encoding="utf-8", newline=""
        ) as stream:
            for row in csv.DictReader(stream):
                observation = MarketObservation.model_validate(row)
                if observation.currency != config.budget.currency:
                    raise ValueError("dataset and budget currencies differ")
                yield observation.model_dump(mode="json")


def market_sources(dataset: Path) -> Registry[MarketFileSource]:
    registry: Registry[MarketFileSource] = Registry()
    registry.register("synthetic_v1", lambda: MarketFileSource(dataset))
    return registry
