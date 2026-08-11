from __future__ import annotations

import json
from dataclasses import asdict, dataclass, replace
from datetime import time
from pathlib import Path
from typing import Any


def _parse_time(value: str) -> time:
    hour, minute = (int(part) for part in value.split(":"))
    return time(hour, minute)


@dataclass(frozen=True)
class StrategyConfig:
    model_id: str
    symbol: str
    entry_start_et: str
    entry_end_et: str
    force_close_et: str
    entry_interval_minutes: int
    short_abs_delta: float
    wing_width: float
    threatened_consumption: float
    quantity: int
    option_multiplier: int

    @property
    def entry_start(self) -> time:
        return _parse_time(self.entry_start_et)

    @property
    def entry_end(self) -> time:
        return _parse_time(self.entry_end_et)

    @property
    def force_close(self) -> time:
        return _parse_time(self.force_close_et)

    def with_interval(self, minutes: int) -> "StrategyConfig":
        return replace(self, entry_interval_minutes=int(minutes))

    def validate(self) -> None:
        if self.symbol != "SPY":
            raise ValueError("VMAX v0.1 is SPY-only")
        if self.entry_start >= self.entry_end:
            raise ValueError("entry_start_et must precede entry_end_et")
        if self.entry_end >= self.force_close:
            raise ValueError("entry_end_et must precede force_close_et")
        if self.entry_interval_minutes not in {5, 10}:
            raise ValueError("baseline cadence must be 5 or 10 minutes")
        if not 0.01 <= self.short_abs_delta <= 0.49:
            raise ValueError("short_abs_delta must be in [0.01, 0.49]")
        if self.wing_width <= 0:
            raise ValueError("wing_width must be positive")
        if not 0 < self.threatened_consumption < 1:
            raise ValueError("threatened_consumption must be between zero and one")
        if self.quantity <= 0 or self.option_multiplier <= 0:
            raise ValueError("quantity and option_multiplier must be positive")
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_config(path: str | Path) -> StrategyConfig:
    raw = json.loads(Path(path).read_text())
    cfg = StrategyConfig(**raw)
    cfg.validate()
    return cfg
