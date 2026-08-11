from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from vmax.config import StrategyConfig, load_config
from vmax.strategy import ConstellationEngine, ConstellationTrade, SpreadSide


ET = ZoneInfo("America/New_York")


def config(interval: int = 5) -> StrategyConfig:
    return StrategyConfig(
        model_id="test",
        symbol="SPY",
        entry_start_et="10:00",
        entry_end_et="15:00",
        force_close_et="15:45",
        entry_interval_minutes=interval,
        short_abs_delta=0.18,
        wing_width=4.0,
        threatened_consumption=0.45,
        quantity=1,
        option_multiplier=100,
    )


def moment(hour: int, minute: int) -> datetime:
    return datetime(2026, 8, 10, hour, minute, 2, tzinfo=ET)


def trade(dt: datetime) -> ConstellationTrade:
    return ConstellationTrade(
        trade_id="t1",
        entry_dt=dt,
        entry_spot=100.0,
        put=SpreadSide("P", 96.0, 92.0, 0.20),
        call=SpreadSide("C", 104.0, 108.0, 0.20),
        quantity=1,
        option_multiplier=100,
        max_capital_dollars=360.0,
    )


def quote(strike: float, right: str, ts_ms: int, exact: bool) -> float:
    if strike in {96.0, 104.0}:
        return 0.30
    return 0.05


class Market:
    def quote(self, strike: float, right: str, ts_ms: int, exact: bool) -> float:
        return quote(strike, right, ts_ms, exact)

    def listed_at(self, right: str, ts_ms: int) -> list[tuple[float, dict]]:
        return []


@pytest.mark.parametrize(("interval", "expected"), [(5, 61), (10, 31)])
def test_entry_cadence_is_inclusive(interval: int, expected: int) -> None:
    engine = ConstellationEngine(config(interval))
    slots = 0
    for minute in range(9 * 60 + 30, 15 * 60 + 46):
        dt = moment(minute // 60, minute % 60)
        if engine._is_entry_slot(dt):
            slots += 1
    assert slots == expected


def test_exact_02_tick_keeps_final_entry_and_force_close_minutes() -> None:
    engine = ConstellationEngine(config(10))
    assert engine._is_entry_slot(moment(15, 0))

    opened = trade(moment(10, 0))
    engine.trades.append(opened)
    engine.on_minute(moment(15, 45), 100.0, Market())

    assert not opened.is_open
    assert opened.put.exit_reason == "force_close"
    assert opened.call.exit_reason == "force_close"


def test_threatened_side_closes_independently() -> None:
    engine = ConstellationEngine(config())
    opened = trade(moment(10, 0))
    engine.trades.append(opened)
    engine.on_minute(moment(10, 1), 98.2, Market())
    assert not opened.put.open
    assert opened.put.exit_reason == "threatened_side_cut"
    assert opened.call.open


def test_force_close_flattens_both_remaining_sides() -> None:
    engine = ConstellationEngine(config())
    opened = trade(moment(10, 0))
    engine.trades.append(opened)
    engine.on_minute(moment(15, 45), 100.0, Market())
    assert not opened.is_open
    assert opened.put.exit_reason == "force_close"
    assert opened.call.exit_reason == "force_close"
    assert engine.result().trades == [opened]


def test_failed_construction_sits_out() -> None:
    engine = ConstellationEngine(config())
    engine.on_minute(moment(10, 0), 100.0, Market())
    assert engine.trades == []
    assert engine.skipped_entries[0]["reason"] == "invalid_four_leg_market"


def test_duplicate_entry_tick_is_idempotent() -> None:
    class ConstructibleMarket(Market):
        def listed_at(self, right: str, ts_ms: int) -> list[tuple[float, dict]]:
            strike = 96.0 if right == "P" else 104.0
            return [(strike, {"close": 0.30})]

    engine = ConstellationEngine(config())
    tick = moment(10, 0)
    engine.on_minute(tick, 100.0, ConstructibleMarket())
    engine.on_minute(tick, 100.0, ConstructibleMarket())
    assert len(engine.trades) == 1


def test_shared_core_normalizes_et_and_rejects_non_02_ticks() -> None:
    engine = ConstellationEngine(config())
    utc_tick = moment(10, 0).astimezone(ZoneInfo("UTC"))
    engine.on_minute(utc_tick, 100.0, Market())
    assert engine.skipped_entries[0]["time"].startswith("2026-08-10T10:00:02")

    with pytest.raises(ValueError, match=":02.000"):
        engine.on_minute(moment(10, 2).replace(second=3), 100.0, Market())


def test_baseline_config_has_no_hidden_strategy_controls() -> None:
    fields = set(StrategyConfig.__dataclass_fields__)
    assert fields == {
        "model_id",
        "symbol",
        "entry_start_et",
        "entry_end_et",
        "force_close_et",
        "entry_interval_minutes",
        "short_abs_delta",
        "wing_width",
        "threatened_consumption",
        "quantity",
        "option_multiplier",
    }


def test_frozen_default_is_ten_minute_research_arm() -> None:
    frozen = load_config("config.json")
    assert frozen.model_id == "vmax-spy-v0.1-constellation"
    assert frozen.entry_interval_minutes == 10
    assert frozen.threatened_consumption == pytest.approx(0.45)


def test_threatened_cut_latches_until_an_exact_mark_exists() -> None:
    engine = ConstellationEngine(config())
    opened = trade(moment(10, 0))
    engine.trades.append(opened)

    class MissingMarket(Market):
        def quote(self, *_args) -> None:
            return None

    engine.on_minute(moment(10, 1), 98.2, MissingMarket())
    assert opened.put.open
    assert opened.put.pending_exit_reason == "threatened_side_cut"

    # Spot recovers, but the cut remains mandatory and executes on the next
    # complete same-minute spread market.
    engine.on_minute(moment(10, 2), 100.0, Market())
    assert not opened.put.open
    assert opened.put.exit_reason == "threatened_side_cut"
    assert opened.put.exit_dt == moment(10, 2)


def test_remaining_side_risk_includes_closed_side_debit() -> None:
    opened = trade(moment(10, 0))
    opened.call.open = False
    opened.call.exit_debit = 0.30
    assert opened.current_max_loss_dollars() == pytest.approx(390.0)


def test_initial_risk_counts_both_independently_losable_sides() -> None:
    opened = trade(moment(10, 0))
    assert opened.current_max_loss_dollars() == pytest.approx(760.0)
