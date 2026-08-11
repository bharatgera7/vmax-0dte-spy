from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, time
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from .config import StrategyConfig
from .greeks import bs_greeks, implied_vol, t_years_remaining


ET = ZoneInfo("America/New_York")


def _decision_tick(dt: datetime) -> datetime:
    """Normalize a decision timestamp to ET and enforce the VMAX clock."""
    if dt.tzinfo is None:
        raise ValueError("VMAX decision timestamps must be timezone-aware")
    normalized = dt.astimezone(ET)
    if normalized.second != 2 or normalized.microsecond != 0:
        raise ValueError("VMAX decisions require an exact :02.000 timestamp")
    return normalized


def _schedule_minute(dt: datetime) -> time:
    """Return the wall-clock minute label for a validated decision tick."""
    normalized = _decision_tick(dt)
    return normalized.timetz().replace(second=0, microsecond=0, tzinfo=None)


class StrategyMarket(Protocol):
    def quote(
        self, strike: float, right: str, ts_ms: int, exact: bool
    ) -> float | None: ...

    def listed_at(
        self, right: str, ts_ms: int
    ) -> list[tuple[float, dict[str, Any]]]: ...


@dataclass
class SpreadSide:
    right: str
    short_strike: float
    long_strike: float
    entry_credit: float
    open: bool = True
    exit_debit: float | None = None
    exit_dt: datetime | None = None
    exit_reason: str | None = None
    pending_exit_reason: str | None = None

    def consumption(self, entry_spot: float, spot: float) -> float:
        if self.right == "P":
            distance = entry_spot - self.short_strike
            return (entry_spot - spot) / distance if distance > 0 else float("inf")
        distance = self.short_strike - entry_spot
        return (spot - entry_spot) / distance if distance > 0 else float("inf")

    def pnl_dollars(self, multiplier: int, quantity: int) -> float:
        if self.exit_debit is None:
            raise RuntimeError("cannot value an open spread side")
        return (self.entry_credit - self.exit_debit) * multiplier * quantity


@dataclass
class ConstellationTrade:
    trade_id: str
    entry_dt: datetime
    entry_spot: float
    put: SpreadSide
    call: SpreadSide
    quantity: int
    option_multiplier: int
    max_capital_dollars: float
    skipped_exit_marks: int = 0

    @property
    def is_open(self) -> bool:
        return self.put.open or self.call.open

    def pnl_dollars(self) -> float:
        if self.is_open:
            raise RuntimeError("trade must be flat before final P&L is read")
        return self.put.pnl_dollars(self.option_multiplier, self.quantity) + self.call.pnl_dollars(
            self.option_multiplier, self.quantity
        )

    def current_max_loss_dollars(self) -> float:
        """Worst loss from inception while at least one side remains open."""
        if not self.is_open:
            return 0.0
        sides = (self.put, self.call)
        total_credit = sum(side.entry_credit for side in sides)
        closed_debits = sum(
            float(side.exit_debit or 0.0) for side in sides if not side.open
        )
        remaining_width = sum(
            abs(side.short_strike - side.long_strike)
            for side in sides
            if side.open
        )
        # Each side can lose serially under independent threatened-side exits.
        # Count realized close debits plus the full width of every side still
        # at risk, net of the credits collected at inception.
        loss = max(0.0, closed_debits + remaining_width - total_credit)
        return loss * self.option_multiplier * self.quantity


@dataclass
class EngineResult:
    trades: list[ConstellationTrade]
    skipped_entries: list[dict] = field(default_factory=list)
    max_open_trades: int = 0
    max_capital_dollars: float = 0.0


def _mid(bar: dict[str, Any] | None) -> float | None:
    if not bar:
        return None
    try:
        value = float(bar.get("close"))
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) and value >= 0 else None


def _seconds_to_close(dt: datetime) -> float:
    expiry = datetime.combine(dt.date(), time(16, 0), tzinfo=ET)
    return max(60.0, (expiry - dt).total_seconds())


def select_short(
    market: StrategyMarket,
    right: str,
    ts_ms: int,
    dt: datetime,
    spot: float,
    target_abs_delta: float,
) -> float | None:
    """Select the listed OTM strike nearest the target in-house delta."""
    is_call = right == "C"
    candidates: list[tuple[float, float]] = []
    t_years = t_years_remaining(_seconds_to_close(dt))
    for strike, bar in market.listed_at(right, ts_ms):
        if is_call and strike <= spot:
            continue
        if not is_call and strike >= spot:
            continue
        price = _mid(bar)
        if price is None or price <= 0:
            continue
        iv = implied_vol(price, spot, strike, t_years, is_call)
        if iv is None:
            continue
        delta = abs(float(bs_greeks(spot, strike, t_years, iv, is_call)["delta"]))
        candidates.append((abs(delta - target_abs_delta), strike))
    return min(candidates)[1] if candidates else None


def build_trade(
    cfg: StrategyConfig,
    market: StrategyMarket,
    dt: datetime,
    spot: float,
) -> ConstellationTrade | None:
    """Construct the sole v0.1 structure from the shared strategy core."""
    ts_ms = int(dt.timestamp() * 1000)
    short_put = select_short(market, "P", ts_ms, dt, spot, cfg.short_abs_delta)
    short_call = select_short(market, "C", ts_ms, dt, spot, cfg.short_abs_delta)
    if short_put is None or short_call is None:
        return None
    long_put = short_put - cfg.wing_width
    long_call = short_call + cfg.wing_width
    prices = {
        "sp": market.quote(short_put, "P", ts_ms, True),
        "lp": market.quote(long_put, "P", ts_ms, True),
        "sc": market.quote(short_call, "C", ts_ms, True),
        "lc": market.quote(long_call, "C", ts_ms, True),
    }
    if any(value is None for value in prices.values()):
        return None
    put_credit = float(prices["sp"]) - float(prices["lp"])
    call_credit = float(prices["sc"]) - float(prices["lc"])
    if put_credit <= 0 or call_credit <= 0:
        return None
    total_credit = put_credit + call_credit
    capital = (
        max(0.0, cfg.wing_width - total_credit)
        * cfg.option_multiplier
        * cfg.quantity
    )
    trade_id = f"VMAX-{dt.strftime('%Y%m%d-%H%M')}"
    return ConstellationTrade(
        trade_id=trade_id,
        entry_dt=dt,
        entry_spot=spot,
        put=SpreadSide("P", short_put, long_put, put_credit),
        call=SpreadSide("C", short_call, long_call, call_credit),
        quantity=cfg.quantity,
        option_multiplier=cfg.option_multiplier,
        max_capital_dollars=capital,
    )


class ConstellationEngine:
    """The complete VMAX v0.1 strategy state machine.

    Exits are evaluated before a same-minute entry. A threatened side closes
    independently; the opposite spread remains live until its own cut or the
    configured force-close tick.
    """

    def __init__(self, config: StrategyConfig) -> None:
        config.validate()
        self.config = config
        self.trades: list[ConstellationTrade] = []
        self.skipped_entries: list[dict] = []
        self.max_open_trades = 0
        self.max_capital_dollars = 0.0
        self._entry_slots_seen: set[datetime] = set()

    def _is_entry_slot(self, dt: datetime) -> bool:
        current = _schedule_minute(dt)
        if current < self.config.entry_start or current > self.config.entry_end:
            return False
        elapsed = (current.hour * 60 + current.minute) - (
            self.config.entry_start.hour * 60 + self.config.entry_start.minute
        )
        return elapsed % self.config.entry_interval_minutes == 0

    @staticmethod
    def _close_side(side: SpreadSide, dt: datetime, debit: float, reason: str) -> None:
        side.open = False
        side.exit_dt = dt
        side.exit_debit = float(debit)
        side.exit_reason = reason
        side.pending_exit_reason = None

    def _manage_trade(
        self,
        trade: ConstellationTrade,
        dt: datetime,
        spot: float,
        market: StrategyMarket,
    ) -> None:
        force_close = _schedule_minute(dt) >= self.config.force_close
        for side in (trade.put, trade.call):
            if not side.open:
                continue
            reason = side.pending_exit_reason
            if reason is None and force_close:
                reason = "force_close"
            elif reason is None and (
                side.consumption(trade.entry_spot, spot)
                >= self.config.threatened_consumption - 1e-12
            ):
                reason = "threatened_side_cut"
            if reason is None:
                continue
            side.pending_exit_reason = reason
            short_mid = market.quote(
                side.short_strike, side.right, int(dt.timestamp() * 1000), True
            )
            long_mid = market.quote(
                side.long_strike, side.right, int(dt.timestamp() * 1000), True
            )
            if short_mid is None or long_mid is None:
                trade.skipped_exit_marks += 1
                continue
            self._close_side(side, dt, max(0.0, short_mid - long_mid), reason)

    def on_minute(
        self, dt: datetime, spot: float, market: StrategyMarket
    ) -> None:
        dt = _decision_tick(dt)
        for trade in self.trades:
            if trade.is_open:
                self._manage_trade(trade, dt, spot, market)

        if _schedule_minute(dt) >= self.config.force_close:
            self._update_exposure()
            return
        if not self._is_entry_slot(dt):
            self._update_exposure()
            return

        slot = dt.replace(second=0, microsecond=0)
        if slot in self._entry_slots_seen:
            self._update_exposure()
            return
        self._entry_slots_seen.add(slot)

        trade = build_trade(self.config, market, dt, spot)
        if trade is None:
            self.skipped_entries.append(
                {"time": dt.isoformat(), "reason": "invalid_four_leg_market"}
            )
        else:
            self.trades.append(trade)
        self._update_exposure()

    def _update_exposure(self) -> None:
        open_trades = [trade for trade in self.trades if trade.is_open]
        self.max_open_trades = max(self.max_open_trades, len(open_trades))
        capital = sum(trade.current_max_loss_dollars() for trade in open_trades)
        self.max_capital_dollars = max(self.max_capital_dollars, capital)

    def result(self) -> EngineResult:
        if any(trade.is_open for trade in self.trades):
            raise RuntimeError("session ended with open VMAX trades")
        return EngineResult(
            trades=list(self.trades),
            skipped_entries=list(self.skipped_entries),
            max_open_trades=self.max_open_trades,
            max_capital_dollars=self.max_capital_dollars,
        )
