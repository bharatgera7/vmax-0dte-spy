from __future__ import annotations

import argparse
import json
import math
import multiprocessing as mp
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .config import StrategyConfig, load_config
from .metrics import summarize_days
from .strategy import ConstellationEngine, ConstellationTrade, SpreadSide
from .trading_calendar import expected_sessions, is_early_close
from .data import thetadata_loader as theta


ET = ZoneInfo("America/New_York")
REPLAY_CLOCK = theta.MODERN_CLOCK_FAST_UNDERLYING_02_MODE


def _mid(bar: dict[str, Any] | None) -> float | None:
    if not bar:
        return None
    value = bar.get("close")
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) and value >= 0 else None


@dataclass
class DayMarket:
    chain: dict[tuple[float, str], dict[int, dict[str, Any]]]

    @staticmethod
    def _option_minute(ts_ms: int) -> int:
        return (int(ts_ms) // 60_000) * 60_000

    def bar(
        self, strike: float, right: str, ts_ms: int, exact: bool
    ) -> dict[str, Any] | None:
        # Replay never carries option marks forward. The ``exact`` argument is
        # retained for parity with the future live quote interface. ThetaData
        # option_quote_1m is labeled at :00, while the strategy decision uses
        # the exact :02.000 SPY timestamp from the same minute.
        minute_ms = self._option_minute(ts_ms)
        return (self.chain.get((float(strike), right)) or {}).get(minute_ms)

    def quote(self, strike: float, right: str, ts_ms: int, exact: bool) -> float | None:
        return _mid(self.bar(strike, right, ts_ms, exact))

    def listed_at(self, right: str, ts_ms: int) -> list[tuple[float, dict[str, Any]]]:
        minute_ms = self._option_minute(ts_ms)
        rows = []
        for (strike, row_right), bars in self.chain.items():
            if row_right != right:
                continue
            bar = bars.get(minute_ms)
            if _mid(bar) is not None:
                rows.append((float(strike), bar))
        return rows


def _natural_side_pnl(
    trade: ConstellationTrade, side: SpreadSide, market: DayMarket
) -> float | None:
    if side.exit_dt is None:
        return None
    entry_ms = int(trade.entry_dt.timestamp() * 1000)
    exit_ms = int(side.exit_dt.timestamp() * 1000)
    short_entry = market.bar(side.short_strike, side.right, entry_ms, True)
    long_entry = market.bar(side.long_strike, side.right, entry_ms, True)
    short_exit = market.bar(side.short_strike, side.right, exit_ms, True)
    long_exit = market.bar(side.long_strike, side.right, exit_ms, True)
    if not all((short_entry, long_entry, short_exit, long_exit)):
        return None
    values = (
        short_entry.get("bid"),
        long_entry.get("ask"),
        short_exit.get("ask"),
        long_exit.get("bid"),
    )
    try:
        short_entry_bid, long_entry_ask, short_exit_ask, long_exit_bid = (
            float(value) for value in values
        )
    except (TypeError, ValueError):
        return None
    if not all(
        math.isfinite(value)
        for value in (
            short_entry_bid,
            long_entry_ask,
            short_exit_ask,
            long_exit_bid,
        )
    ):
        return None
    entry_credit = short_entry_bid - long_entry_ask
    exit_debit = max(0.0, short_exit_ask - long_exit_bid)
    return (
        (entry_credit - exit_debit)
        * trade.option_multiplier
        * trade.quantity
    )


def _trade_record(trade: ConstellationTrade, market: DayMarket) -> dict[str, Any]:
    put_natural = _natural_side_pnl(trade, trade.put, market)
    call_natural = _natural_side_pnl(trade, trade.call, market)
    natural_pnl = (
        put_natural + call_natural
        if put_natural is not None and call_natural is not None
        else None
    )
    return {
        "trade_id": trade.trade_id,
        "entry_time": trade.entry_dt.isoformat(),
        "entry_spot": trade.entry_spot,
        "put_short": trade.put.short_strike,
        "put_long": trade.put.long_strike,
        "call_short": trade.call.short_strike,
        "call_long": trade.call.long_strike,
        "put_credit": round(trade.put.entry_credit, 4),
        "call_credit": round(trade.call.entry_credit, 4),
        "put_exit_time": trade.put.exit_dt.isoformat() if trade.put.exit_dt else None,
        "call_exit_time": trade.call.exit_dt.isoformat() if trade.call.exit_dt else None,
        "put_exit_reason": trade.put.exit_reason,
        "call_exit_reason": trade.call.exit_reason,
        "put_pnl": round(trade.put.pnl_dollars(trade.option_multiplier, trade.quantity), 2),
        "call_pnl": round(trade.call.pnl_dollars(trade.option_multiplier, trade.quantity), 2),
        "pnl": round(trade.pnl_dollars(), 2),
        "natural_fill_pnl": round(natural_pnl, 2) if natural_pnl is not None else None,
        "max_capital_dollars": round(trade.max_capital_dollars, 2),
        "skipped_exit_marks": trade.skipped_exit_marks,
    }


def _missing_required_spot_minutes(
    day_iso: str, cfg: StrategyConfig, spots: dict[int, dict[str, Any]]
) -> set[int]:
    day = datetime.fromisoformat(day_iso).date()
    required = {
        int(datetime.combine(day, time(minute // 60, minute % 60), tzinfo=ET).timestamp() * 1000)
        for minute in range(
            cfg.entry_start.hour * 60 + cfg.entry_start.minute,
            cfg.force_close.hour * 60 + cfg.force_close.minute + 1,
        )
    }
    return required.difference(spots)


def _spot_decision_datetime(
    minute_ts_ms: int, row: dict[str, Any]
) -> datetime:
    raw = row.get("spot_sample_ts")
    try:
        decision = datetime.fromisoformat(str(raw))
    except (TypeError, ValueError) as exc:
        raise ValueError("missing exact :02.000 SPY sample timestamp") from exc
    if decision.tzinfo is None:
        decision = decision.replace(tzinfo=ET)
    else:
        decision = decision.astimezone(ET)
    decision_minute_ms = int(
        decision.replace(second=0, microsecond=0).timestamp() * 1000
    )
    if (
        decision.second != 2
        or decision.microsecond != 0
        or decision_minute_ms != int(minute_ts_ms)
    ):
        raise ValueError("invalid exact :02.000 SPY sample timestamp")
    return decision


def _simulate_loaded_day(
    day_iso: str,
    cfg: StrategyConfig,
    source: dict[str, Any],
    spots: dict[int, dict[str, Any]],
    chain: dict[tuple[float, str], dict[int, dict[str, Any]]],
    market: DayMarket | None = None,
) -> dict[str, Any]:
    if is_early_close(day_iso):
        return {
            "status": "skip",
            "day": day_iso,
            "reason": "scheduled early-close session excluded from fixed-hours baseline",
        }
    if len(spots) < 200 or len(chain) < 4:
        return {
            "status": "skip",
            "day": day_iso,
            "reason": f"insufficient data spot={len(spots)} chain={len(chain)}",
        }

    missing_spot_minutes = _missing_required_spot_minutes(day_iso, cfg, spots)
    if missing_spot_minutes:
        return {
            "status": "skip",
            "day": day_iso,
            "reason": f"missing exact :02.000 SPY decisions={len(missing_spot_minutes)}",
        }

    market = market or DayMarket(chain)
    engine = ConstellationEngine(cfg)
    for ts_ms in sorted(spots):
        row = spots[ts_ms]
        try:
            dt = _spot_decision_datetime(ts_ms, row)
        except ValueError as exc:
            return {"status": "skip", "day": day_iso, "reason": str(exc)}
        schedule_minute = dt.timetz().replace(
            second=0, microsecond=0, tzinfo=None
        )
        if schedule_minute < cfg.entry_start or schedule_minute > cfg.force_close:
            continue
        spot = float(row["spot"])
        engine.on_minute(dt, spot, market)

    try:
        result = engine.result()
    except RuntimeError as exc:
        return {"status": "skip", "day": day_iso, "reason": str(exc)}
    records = [_trade_record(trade, market) for trade in result.trades]
    pnl = round(sum(row["pnl"] for row in records), 2)
    natural_values = [
        float(row["natural_fill_pnl"])
        for row in records
        if row["natural_fill_pnl"] is not None
    ]
    return {
        "status": "ok",
        "day": day_iso,
        "pnl": pnl,
        "trades": len(records),
        "trade_pnl": [row["pnl"] for row in records],
        "natural_fill_pnl": round(sum(natural_values), 2),
        "natural_fill_trades": len(natural_values),
        "threatened_side_cuts": sum(
            side["reason"] == "threatened_side_cut"
            for row in records
            for side in (
                {"reason": row["put_exit_reason"]},
                {"reason": row["call_exit_reason"]},
            )
        ),
        "max_open_trades": result.max_open_trades,
        "max_capital_dollars": round(result.max_capital_dollars, 2),
        "skipped_entries": len(result.skipped_entries),
        "market_data_source": source,
        "trade_records": records,
    }


def run_day(day_iso: str, config_dict: dict[str, Any], theta_root: str | None) -> dict[str, Any]:
    cfg = StrategyConfig(**config_dict)
    cfg.validate()
    if theta_root:
        theta.set_data_root(theta_root)
    theta.set_replay_clock_mode(REPLAY_CLOCK)
    source = theta.replay_source_decision(cfg.symbol, day_iso)
    spots = theta.load_underlying_02_overrides(cfg.symbol, day_iso)
    chain = theta.load_chain_bars(cfg.symbol, day_iso)
    return _simulate_loaded_day(day_iso, cfg, source, spots, chain)


def _run_worker(payload: tuple[str, dict[str, Any], str | None]) -> dict[str, Any]:
    return run_day(*payload)


def _run_comparison_worker(
    payload: tuple[str, list[dict[str, Any]], str | None]
) -> dict[int, dict[str, Any]]:
    day_iso, config_dicts, theta_root = payload
    configs = [StrategyConfig(**raw) for raw in config_dicts]
    for cfg in configs:
        cfg.validate()
    if theta_root:
        theta.set_data_root(theta_root)
    theta.set_replay_clock_mode(REPLAY_CLOCK)
    symbol = configs[0].symbol
    source = theta.replay_source_decision(symbol, day_iso)
    spots = theta.load_underlying_02_overrides(symbol, day_iso)
    chain = theta.load_chain_bars(symbol, day_iso)
    market = DayMarket(chain)
    return {
        cfg.entry_interval_minutes: _simulate_loaded_day(
            day_iso, cfg, source, spots, chain, market
        )
        for cfg in configs
    }


def run_backtest(
    cfg: StrategyConfig,
    start: str,
    end: str,
    jobs: int,
    theta_root: str | None = None,
) -> dict[str, Any]:
    if theta_root:
        theta.set_data_root(theta_root)
    theta.set_replay_clock_mode(REPLAY_CLOCK)
    days = expected_sessions(start, end)
    payloads = [(day, cfg.to_dict(), theta_root) for day in days]
    rows: list[dict[str, Any]] = []
    if jobs <= 1:
        rows = [_run_worker(payload) for payload in payloads]
    else:
        context = mp.get_context("spawn")
        with ProcessPoolExecutor(max_workers=jobs, mp_context=context) as pool:
            futures = {pool.submit(_run_worker, payload): payload[0] for payload in payloads}
            for future in as_completed(futures):
                rows.append(future.result())
    rows.sort(key=lambda row: row["day"])
    completed = [row for row in rows if row["status"] == "ok"]
    return {
        "model": cfg.to_dict(),
        "clock": REPLAY_CLOCK,
        "start": start,
        "end": end,
        "metrics": summarize_days(completed),
        "per_day": completed,
        "skipped_days": [row for row in rows if row["status"] != "ok"],
    }


def run_comparison(
    cfg: StrategyConfig,
    intervals: list[int],
    start: str,
    end: str,
    jobs: int,
    theta_root: str | None = None,
) -> dict[str, Any]:
    configs = [cfg.with_interval(interval) for interval in intervals]
    for candidate in configs:
        candidate.validate()
    if theta_root:
        theta.set_data_root(theta_root)
    theta.set_replay_clock_mode(REPLAY_CLOCK)
    days = expected_sessions(start, end)
    payloads = [(day, [candidate.to_dict() for candidate in configs], theta_root) for day in days]
    day_results: list[dict[int, dict[str, Any]]] = []
    if jobs <= 1:
        day_results = [_run_comparison_worker(payload) for payload in payloads]
    else:
        context = mp.get_context("spawn")
        with ProcessPoolExecutor(max_workers=jobs, mp_context=context) as pool:
            futures = [pool.submit(_run_comparison_worker, payload) for payload in payloads]
            day_results = [future.result() for future in as_completed(futures)]

    variants: dict[str, Any] = {}
    for candidate in configs:
        interval = candidate.entry_interval_minutes
        rows = sorted(
            (result[interval] for result in day_results),
            key=lambda row: row["day"],
        )
        completed = [row for row in rows if row["status"] == "ok"]
        variants[f"{interval}m"] = {
            "model": candidate.to_dict(),
            "metrics": summarize_days(completed),
            "per_day": completed,
            "skipped_days": [row for row in rows if row["status"] != "ok"],
        }
    return {
        "clock": REPLAY_CLOCK,
        "start": start,
        "end": end,
        "variants": variants,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="VMAX SPY 0DTE constellation replay")
    parser.add_argument("--config", default="config.json")
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--entry-interval", type=int, choices=(5, 10))
    parser.add_argument(
        "--compare-intervals",
        help="comma-separated cadence comparison, for example 5,10",
    )
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--theta-root")
    parser.add_argument("--out", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cfg = load_config(args.config)
    if args.entry_interval is not None:
        cfg = cfg.with_interval(args.entry_interval)
    if args.compare_intervals:
        intervals = [int(value) for value in args.compare_intervals.split(",")]
        if not intervals or any(value not in {5, 10} for value in intervals):
            raise SystemExit("--compare-intervals supports only 5 and 10")
        result = run_comparison(
            cfg, intervals, args.start, args.end, args.jobs, args.theta_root
        )
        printed = {
            name: variant["metrics"]
            for name, variant in result["variants"].items()
        }
    else:
        result = run_backtest(cfg, args.start, args.end, args.jobs, args.theta_root)
        printed = result["metrics"]
    output = Path(args.out)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True))
    print(json.dumps(printed, indent=2, sort_keys=True))
    print(f"wrote {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
