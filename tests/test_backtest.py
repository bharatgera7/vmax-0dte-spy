from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from vmax.backtest import (
    DayMarket,
    _missing_required_spot_minutes,
    _simulate_loaded_day,
    _spot_decision_datetime,
)
from vmax.config import StrategyConfig
from vmax.strategy import build_trade, select_short
from vmax.trading_calendar import expected_sessions


ET = ZoneInfo("America/New_York")


def cfg() -> StrategyConfig:
    return StrategyConfig(
        model_id="test",
        symbol="SPY",
        entry_start_et="10:00",
        entry_end_et="15:00",
        force_close_et="15:45",
        entry_interval_minutes=5,
        short_abs_delta=0.18,
        wing_width=4.0,
        threatened_consumption=0.45,
        quantity=1,
        option_multiplier=100,
    )


def test_exit_quote_requires_the_decision_minute() -> None:
    now = datetime(2026, 8, 10, 10, 0, tzinfo=ET)
    ts = int(now.timestamp() * 1000)
    market = DayMarket({(100.0, "C"): {ts: {"close": 1.0}}})
    assert market.quote(100.0, "C", ts + 2_000, True) == 1.0
    assert market.quote(100.0, "C", ts + 60_000, False) is None


def test_strike_scan_uses_same_minute_at_exact_02_decision() -> None:
    minute = datetime(2026, 8, 10, 10, 0, tzinfo=ET)
    minute_ms = int(minute.timestamp() * 1000)
    market = DayMarket(
        {(101.0, "C"): {minute_ms: {"close": 1.25}}}
    )

    assert market.listed_at("C", minute_ms + 2_000) == [
        (101.0, {"close": 1.25})
    ]


def test_strategy_timestamp_preserves_exact_decision_second() -> None:
    minute = datetime(2026, 8, 10, 10, 0, tzinfo=ET)
    ts = int(minute.timestamp() * 1000)
    row = {"spot_sample_ts": minute.replace(second=2).isoformat()}
    assert _spot_decision_datetime(ts, row) == minute.replace(second=2)


def test_non_exact_decision_timestamp_fails_closed() -> None:
    minute = datetime(2026, 8, 10, 10, 0, tzinfo=ET)
    ts = int(minute.timestamp() * 1000)
    row = {
        "spot_sample_ts": minute.replace(second=2, microsecond=700000).isoformat()
    }
    try:
        _spot_decision_datetime(ts, row)
    except ValueError as exc:
        assert ":02.000" in str(exc)
    else:
        raise AssertionError("post-decision sample was accepted")


def test_missing_long_wing_skips_instead_of_substituting() -> None:
    now = datetime(2026, 8, 10, 10, 0, tzinfo=ET)
    ts = int(now.timestamp() * 1000)
    chain = {
        (99.0, "P"): {ts: {"close": 0.20}},
        (101.0, "C"): {ts: {"close": 0.20}},
    }
    assert build_trade(cfg(), DayMarket(chain), now, 100.0) is None


def test_short_selection_searches_beyond_twenty_five_points() -> None:
    now = datetime(2026, 8, 10, 10, 0, tzinfo=ET)
    ts = int(now.timestamp() * 1000)
    market = DayMarket({(130.0, "C"): {ts: {"close": 0.10}}})
    assert select_short(market, "C", ts, now, 100.0, 0.18) == 130.0


def test_missing_exact_spot_decision_fails_the_day_contract() -> None:
    start = datetime(2026, 8, 10, 10, 0, tzinfo=ET)
    count = (15 * 60 + 45) - (10 * 60) + 1
    spots = {
        int((start + timedelta(minutes=offset)).timestamp() * 1000): {"spot": 100.0}
        for offset in range(count)
    }
    assert not _missing_required_spot_minutes("2026-08-10", cfg(), spots)
    spots.pop(int((start + timedelta(minutes=17)).timestamp() * 1000))
    assert len(_missing_required_spot_minutes("2026-08-10", cfg(), spots)) == 1


def test_scheduled_half_day_is_excluded() -> None:
    result = _simulate_loaded_day(
        "2025-11-28",
        cfg(),
        {},
        {},
        {},
    )
    assert result["status"] == "skip"
    assert "early-close" in result["reason"]


def test_expected_session_census_does_not_depend_on_cache_files() -> None:
    assert expected_sessions("2026-08-07", "2026-08-11") == [
        "2026-08-07",
        "2026-08-10",
        "2026-08-11",
    ]
    assert expected_sessions("2025-08-29", "2025-09-02") == [
        "2025-08-29",
        "2025-09-02",
    ]
    assert expected_sessions("2025-01-08", "2025-01-10") == [
        "2025-01-08",
        "2025-01-10",
    ]


def test_uncertified_calendar_year_fails_closed() -> None:
    try:
        expected_sessions("2024-12-31", "2025-01-02")
    except ValueError as exc:
        assert "not certified" in str(exc)
    else:
        raise AssertionError("uncertified exchange calendar was accepted")
