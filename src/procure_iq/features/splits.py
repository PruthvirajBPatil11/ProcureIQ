"""Chronological split with purge for label maturity across boundaries."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from procure_iq.features.contracts import Split


@dataclass(frozen=True, slots=True)
class SplitBoundaries:
    validation_start: datetime
    test_start: datetime
    end_exclusive: datetime

    @classmethod
    def from_end(cls, end: datetime, validation_days: int, test_days: int):
        test_start = end - timedelta(days=test_days)
        return cls(test_start - timedelta(days=validation_days), test_start, end)

    def assign(self, cutoff: datetime, target_available: datetime) -> Split:
        if target_available <= cutoff or target_available >= self.end_exclusive:
            raise ValueError("target must mature after input and before dataset end")
        if cutoff < self.validation_start:
            return "train" if target_available < self.validation_start else "purged"
        if cutoff < self.test_start:
            return "validation" if target_available < self.test_start else "purged"
        return "test"
