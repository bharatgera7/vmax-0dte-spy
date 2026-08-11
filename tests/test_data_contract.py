from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from vmax.data import thetadata_loader as theta


ET = ZoneInfo("America/New_York")


def _write_spot(root: Path, day: str) -> None:
    path = root / "stock_quote_1s" / "SPY" / day[:4] / f"{day}.parquet"
    path.parent.mkdir(parents=True)
    pl.DataFrame(
        {
            "timestamp": [
                datetime(2026, 8, 10, 10, 0, 1, tzinfo=ET),
                datetime(2026, 8, 10, 10, 0, 2, tzinfo=ET),
                datetime(2026, 8, 10, 10, 0, 2, 700000, tzinfo=ET),
                datetime(2026, 8, 10, 10, 0, 3, tzinfo=ET),
            ],
            "bid": [99.0, 100.0, 999.0, 101.0],
            "ask": [99.2, 100.2, 999.2, 101.2],
        }
    ).write_parquet(path)


def _write_options(root: Path, day: str) -> None:
    expiration = day.replace("-", "")
    path = (
        root
        / "option_quote_1m"
        / "SPY"
        / day[:4]
        / f"{day}_exp{expiration}.parquet"
    )
    path.parent.mkdir(parents=True)
    pl.DataFrame(
        {
            "strike": [95.0, 105.0],
            "right": ["PUT", "CALL"],
            "timestamp": [
                datetime(2026, 8, 10, 10, 0, tzinfo=ET),
                datetime(2026, 8, 10, 10, 0, tzinfo=ET),
            ],
            "bid": [0.10, 0.20],
            "ask": [0.14, 0.26],
        }
    ).write_parquet(path)


def test_spot_loader_accepts_exact_02_only(tmp_path: Path) -> None:
    _write_spot(tmp_path, "2026-08-10")
    original = theta.data_root()
    try:
        theta.set_data_root(tmp_path)
        rows = theta.load_underlying_02_overrides("SPY", "2026-08-10")
    finally:
        theta.set_data_root(original)
    assert len(rows) == 1
    row = next(iter(rows.values()))
    assert row["spot"] == pytest.approx(100.1)
    assert row["spot_sample_ts"].endswith("10:00:02-04:00")
    assert row["spot_age_ms"] == 0


def test_option_loader_keeps_same_minute_and_no_pit(tmp_path: Path) -> None:
    day = "2026-08-10"
    _write_spot(tmp_path, day)
    _write_options(tmp_path, day)
    original = theta.data_root()
    try:
        theta.set_data_root(tmp_path)
        decision = theta.replay_source_decision("SPY", day)
        chain = theta.load_chain_bars("SPY", day)
    finally:
        theta.set_data_root(original)
    assert decision["uses_vix"] is False
    assert decision["uses_option_pit"] is False
    expected_ms = int(datetime(2026, 8, 10, 10, 0, tzinfo=ET).timestamp() * 1000)
    assert chain[(95.0, "P")][expected_ms]["close"] == pytest.approx(0.12)
    assert chain[(105.0, "C")][expected_ms]["close"] == pytest.approx(0.23)


def test_other_replay_clocks_are_rejected() -> None:
    with pytest.raises(ValueError, match="supports only"):
        theta.set_replay_clock_mode("causal_minute")


def test_available_day_census_uses_union_to_expose_missing_sources(
    tmp_path: Path,
) -> None:
    _write_spot(tmp_path, "2026-08-10")
    original = theta.data_root()
    try:
        theta.set_data_root(tmp_path)
        assert theta.list_available_days("SPY") == ["2026-08-10"]
    finally:
        theta.set_data_root(original)


@pytest.mark.parametrize(
    ("bid", "ask"),
    [(None, 0.2), (0.1, None), (-0.1, 0.2), (0.3, 0.2), (0.0, 0.0)],
)
def test_incomplete_or_crossed_nbbo_is_rejected(bid, ask) -> None:
    mid, clean_bid, clean_ask = theta._mid(bid, ask)
    assert (mid, clean_bid, clean_ask) == (None, None, None)


def test_zero_bid_with_positive_ask_is_a_valid_nbbo() -> None:
    assert theta._mid(0.0, 0.1) == (0.05, 0.0, 0.1)
