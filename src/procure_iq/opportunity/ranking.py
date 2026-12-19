"""Deterministic ranking inside independent decision-time snapshots."""
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Iterable

from procure_iq.opportunity.contracts import ForecastPoint, ObservedOpportunity
from procure_iq.opportunity.scoring import Score


@dataclass(frozen=True, slots=True)
class RankedOpportunity:
    observation: ObservedOpportunity
    forecast: ForecastPoint
    score: Score
    rank: int | None

    def record(self) -> dict:
        result = self.observation.model_dump(mode="json")
        result.update({k:v for k,v in self.forecast.model_dump(mode="json").items()
                       if k not in result})
        result.update(asdict(self.score))
        result.update({"mode":"pre_buy","rank":self.rank,
                       "qualified":self.rank is not None,
                       "reasons":";".join(self.score.reasons),
                       "decision":"review" if self.rank is not None else "screened_out",
                       "provenance":"synthetic_not_tbo"})
        return result


def rank_snapshot(rows: Iterable[tuple[ObservedOpportunity, ForecastPoint, Score]]
                  ) -> list[RankedOpportunity]:
    rows = list(rows)
    if not rows:
        return []
    cutoff: datetime = rows[0][0].observed_at
    if any(obs.observed_at != cutoff for obs,_,_ in rows):
        raise ValueError("cannot rank across different decision timestamps")
    if len({obs.row_id for obs,_,_ in rows}) != len(rows):
        raise ValueError("duplicate opportunity in snapshot")
    qualified = [r for r in rows if not r[2].reasons]
    rejected = [r for r in rows if r[2].reasons]
    qualified.sort(key=lambda r:(-r[2].risk_adjusted_roi,-r[2].expected_incremental_profit,
                                 r[0].row_id))
    rejected.sort(key=lambda r:r[0].row_id)
    return ([RankedOpportunity(*row,rank=i) for i,row in enumerate(qualified,start=1)] +
            [RankedOpportunity(*row,rank=None) for row in rejected])
