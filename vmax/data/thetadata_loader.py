"""Minimal ThetaData adapter for the VMAX modern-clock experiment.

The baseline deliberately consumes only two sources:

* exact SPY NBBO at ``:02.000`` from ``stock_quote_1s``;
* same-minute 0DTE option NBBO from ``option_quote_1m``.

It never reads option PIT overlays, VIX, VWAP, Greeks, or live audit logs.
Greeks used for strike selection are computed in-house by :mod:`vmax.greeks`.
"""
from __future__ import annotations

import math
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator
from zoneinfo import ZoneInfo


ET = ZoneInfo("America/New_York")
MODERN_CLOCK_FAST_UNDERLYING_02_MODE = "modern_clock_fast_underlying_02"
DEFAULT_RAW_ROOT = (
    Path.home() / "LocalBacktests" / "thetadata-spy-8y" / "data" / "python_raw"
)
_RAW_ROOT = Path(os.environ.get("THETADATA_RAW_ROOT", DEFAULT_RAW_ROOT)).expanduser()
_REPLAY_CLOCK_MODE = MODERN_CLOCK_FAST_UNDERLYING_02_MODE


def _load_polars():
    try:
        import polars as pl  # type: ignore

        return pl
    except ModuleNotFoundError:
        candidates = [
            os.environ.get("THETADATA_POLARS_SITE"),
            str(
                Path.home()
                / "LocalBacktests"
                / "thetadata-spy-8y"
                / ".venv"
                / "lib"
                / f"python{sys.version_info.major}.{sys.version_info.minor}"
                / "site-packages"
            ),
        ]
        for raw in candidates:
            if not raw:
                continue
            path = Path(raw).expanduser()
            if path.is_dir() and str(path) not in sys.path:
                sys.path.insert(0, str(path))
                try:
                    import polars as pl  # type: ignore

                    return pl
                except ModuleNotFoundError:
                    pass
        raise RuntimeError(
            "VMAX replay needs polars. Install it or set THETADATA_POLARS_SITE."
        )


pl = _load_polars()


def set_data_root(path: str | Path) -> None:
    global _RAW_ROOT
    _RAW_ROOT = Path(path).expanduser()


def data_root() -> Path:
    return _RAW_ROOT


def set_replay_clock_mode(mode: str) -> None:
    normalized = str(mode or "").replace("-", "_")
    if normalized != MODERN_CLOCK_FAST_UNDERLYING_02_MODE:
        raise ValueError(
            "VMAX v0.1 supports only modern_clock_fast_underlying_02; "
            f"received {mode!r}"
        )
    global _REPLAY_CLOCK_MODE
    _REPLAY_CLOCK_MODE = normalized


def _exp_tag(day_iso: str) -> str:
    return day_iso.replace("-", "")


def _option_path(ticker: str, day_iso: str) -> Path:
    return (
        _RAW_ROOT
        / "option_quote_1m"
        / ticker.upper()
        / day_iso[:4]
        / f"{day_iso}_exp{_exp_tag(day_iso)}.parquet"
    )


def _spot_path(ticker: str, day_iso: str) -> Path:
    return (
        _RAW_ROOT
        / "stock_quote_1s"
        / ticker.upper()
        / day_iso[:4]
        / f"{day_iso}.parquet"
    )


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _datetime(value: Any) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=ET)
    return value.astimezone(ET)


def _right(value: Any) -> str | None:
    normalized = str(value or "").upper()
    if normalized in {"C", "CALL"}:
        return "C"
    if normalized in {"P", "PUT"}:
        return "P"
    return None


def _market_hours(dt: datetime) -> bool:
    minute = dt.hour * 60 + dt.minute
    return 9 * 60 + 30 <= minute < 16 * 60


def _mid(
    bid_value: Any, ask_value: Any
) -> tuple[float | None, float | None, float | None]:
    bid = _number(bid_value)
    ask = _number(ask_value)
    # ThetaData uses 0/0 for an absent option market. A zero bid with a
    # positive ask is a valid two-sided quote; a zero ask is not executable.
    if bid is None or ask is None or bid < 0 or ask <= 0 or ask < bid:
        return None, None, None
    return (bid + ask) / 2.0, bid, ask


def _rows(path: Path, columns: list[str]) -> Iterator[dict[str, Any]]:
    if not path.is_file():
        return iter(())
    try:
        frame = pl.read_parquet(path, columns=columns)
    except Exception:
        return iter(())
    return frame.iter_rows(named=True)


def replay_source_decision(ticker: str, day_iso: str) -> dict[str, Any]:
    spot_path = _spot_path(ticker, day_iso)
    option_path = _option_path(ticker, day_iso)
    return {
        "mode": MODERN_CLOCK_FAST_UNDERLYING_02_MODE,
        "decision_second": 2,
        "spot_source": "stock_quote_1s_exact_02",
        "option_source": "option_quote_1m_same_minute_nbbo_mid",
        "uses_vix": False,
        "uses_option_pit": False,
        "spot_path": str(spot_path),
        "option_path": str(option_path),
        "eligible": spot_path.is_file() and option_path.is_file(),
    }


def load_underlying_02_overrides(
    ticker: str, day_iso: str
) -> dict[int, dict[str, Any]]:
    """Load exact, not prior, SPY NBBO observations stamped at ``:02.000``."""
    out: dict[int, dict[str, Any]] = {}
    for row in _rows(_spot_path(ticker, day_iso), ["timestamp", "bid", "ask"]):
        dt = _datetime(row.get("timestamp"))
        if (
            dt is None
            or not _market_hours(dt)
            or dt.second != 2
            or dt.microsecond != 0
        ):
            continue
        mid, bid, ask = _mid(row.get("bid"), row.get("ask"))
        if mid is None or mid <= 0:
            continue
        minute = dt.replace(second=0, microsecond=0)
        minute_ms = int(minute.timestamp() * 1000)
        out[minute_ms] = {
            "spot": mid,
            "bid": bid,
            "ask": ask,
            "spot_sample_ts": dt.isoformat(),
            "spot_age_ms": 0,
            "source": "thetadata_stock_nbbo_exact_02",
        }
    return out


def load_chain_bars(
    ticker: str, day_iso: str
) -> dict[tuple[float, str], dict[int, dict[str, Any]]]:
    """Load same-minute 0DTE option NBBO mids; no PIT or t-1 shifting."""
    out: dict[tuple[float, str], dict[int, dict[str, Any]]] = {}
    columns = ["strike", "right", "timestamp", "bid", "ask"]
    for row in _rows(_option_path(ticker, day_iso), columns):
        dt = _datetime(row.get("timestamp"))
        strike = _number(row.get("strike"))
        right = _right(row.get("right"))
        if dt is None or strike is None or right is None or not _market_hours(dt):
            continue
        mid, bid, ask = _mid(row.get("bid"), row.get("ask"))
        if mid is None or mid < 0:
            continue
        minute = dt.replace(second=0, microsecond=0)
        ts_ms = int(minute.timestamp() * 1000)
        out.setdefault((strike, right), {})[ts_ms] = {
            "ts": minute.isoformat(),
            "ts_dt": minute,
            "ts_ms": ts_ms,
            "close": mid,
            "bid": bid,
            "ask": ask,
            "source": "thetadata_option_quote_1m_nbbo_mid",
        }
    return out


def _day_from_path(path: Path) -> str | None:
    day = path.name[:10]
    if len(day) == 10 and day[4] == "-" and day[7] == "-":
        return day
    return None


def list_available_days(
    ticker: str = "SPY", min_chain_strikes: int = 4
) -> list[str]:
    ticker = ticker.upper()
    option_root = _RAW_ROOT / "option_quote_1m" / ticker
    spot_root = _RAW_ROOT / "stock_quote_1s" / ticker
    if not option_root.is_dir() and not spot_root.is_dir():
        return []
    option_days = {
        day
        for path in (option_root.glob("*/*.parquet") if option_root.is_dir() else ())
        if (day := _day_from_path(path)) is not None
    }
    spot_days = {
        day
        for path in (spot_root.glob("*/*.parquet") if spot_root.is_dir() else ())
        if (day := _day_from_path(path)) is not None
    }
    days = sorted(option_days | spot_days)
    # Individual days still fail closed after loading if their actual chain
    # has fewer than ``min_chain_strikes`` contracts. Avoid scanning every
    # parquet merely to assemble the calendar.
    return days
