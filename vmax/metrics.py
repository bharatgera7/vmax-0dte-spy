from __future__ import annotations

import math
import statistics
from typing import Any


def max_drawdown(values: list[float]) -> float:
    equity = 0.0
    peak = 0.0
    worst = 0.0
    for value in values:
        equity += value
        peak = max(peak, equity)
        worst = min(worst, equity - peak)
    return worst


def summarize_days(days: list[dict[str, Any]]) -> dict[str, Any]:
    pnl = [float(day["pnl"]) for day in days]
    trade_pnl = [float(value) for day in days for value in day.get("trade_pnl", [])]
    natural_fill_pnl = [
        float(day.get("natural_fill_pnl", 0.0)) for day in days
    ]
    if not pnl:
        return {}
    daily_sd = statistics.pstdev(pnl)
    tail_count = max(1, math.ceil(len(pnl) * 0.05))
    cvar5 = statistics.mean(sorted(pnl)[:tail_count])
    daily_mean = statistics.mean(pnl)
    downside = [min(0.0, value) for value in pnl]
    downside_sd = math.sqrt(statistics.mean(value * value for value in downside))
    annual_return = daily_mean * 252.0
    annual_volatility = daily_sd * math.sqrt(252.0)
    sharpe = annual_return / annual_volatility if annual_volatility else None
    sortino = annual_return / (downside_sd * math.sqrt(252.0)) if downside_sd else None
    drawdown = max_drawdown(pnl)
    calmar = annual_return / abs(drawdown) if drawdown else None
    gross_total = sum(pnl)
    trade_count = len(trade_pnl)
    return {
        "sessions": len(days),
        "total_pnl": round(gross_total, 2),
        "daily_mean": round(daily_mean, 4),
        "daily_sd": round(daily_sd, 4),
        "annualized_return": round(annual_return, 2),
        "annualized_volatility": round(annual_volatility, 2),
        "worst_day": round(min(pnl), 2),
        "best_day": round(max(pnl), 2),
        "max_drawdown": round(drawdown, 2),
        "cvar5": round(cvar5, 2),
        "daily_win_rate": round(sum(value > 0 for value in pnl) / len(pnl), 6),
        "red_days": sum(value < 0 for value in pnl),
        "flat_days": sum(value == 0 for value in pnl),
        "trades": len(trade_pnl),
        "trade_win_rate": round(sum(value > 0 for value in trade_pnl) / len(trade_pnl), 6)
        if trade_pnl
        else None,
        "natural_fill_total_pnl": round(sum(natural_fill_pnl), 2),
        "natural_fill_daily_mean": round(statistics.mean(natural_fill_pnl), 4),
        "natural_fill_coverage": round(
            sum(int(day.get("natural_fill_trades", 0)) for day in days)
            / len(trade_pnl),
            6,
        )
        if trade_pnl
        else None,
        "cost_sensitivity_total_pnl": {
            f"${cost:.0f}_per_ic": round(gross_total - cost * trade_count, 2)
            for cost in (1.0, 2.0, 4.0)
        },
        "sharpe": round(sharpe, 4) if sharpe is not None else None,
        "sortino": round(sortino, 4) if sortino is not None else None,
        "calmar": round(calmar, 4) if calmar is not None else None,
        "threatened_side_cuts": sum(int(day.get("threatened_side_cuts", 0)) for day in days),
        "max_open_trades": max(int(day.get("max_open_trades", 0)) for day in days),
        "max_capital_dollars": round(
            max(float(day.get("max_capital_dollars", 0)) for day in days), 2
        ),
        "skipped_entries": sum(int(day.get("skipped_entries", 0)) for day in days),
    }
