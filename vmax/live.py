from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from .strategy import ConstellationEngine


@dataclass(frozen=True)
class LiveSnapshot:
    timestamp: datetime
    spot: float


class LiveMarket(Protocol):
    def snapshot(self) -> LiveSnapshot: ...

    def quote(self, strike: float, right: str, ts_ms: int, exact: bool) -> float | None: ...

    def listed_at(self, right: str, ts_ms: int) -> list[tuple[float, dict]]: ...


class SignalSink(Protocol):
    def reconcile(self, engine: ConstellationEngine) -> None: ...


def process_live_snapshot(
    engine: ConstellationEngine,
    market: LiveMarket,
    sink: SignalSink,
) -> None:
    """Run one live decision tick through the same state machine as replay.

    The production ThetaData and broker-signal adapters are intentionally not
    enabled in v0.1. This boundary exists now so they cannot fork strategy
    behavior when paper-trading support is added later.
    """

    snapshot = market.snapshot()
    engine.on_minute(snapshot.timestamp, snapshot.spot, market)
    sink.reconcile(engine)
