"""greeks - Black-Scholes pricing + greeks + IV inversion for the replay
backtester.

Used by sim_master / sim_trade to compute:
  - entry-time greeks for each open trade's short legs (cached on SimTrade)
  - per-tick greeks during defensive-rule evaluation
  - per-tick ATM IV skew for market-regime detection

Pure functions - no I/O, no state. Tested against the 2025-10-16 hand
calculation (660P at spot=666.95, T=5.5h, IV=15.7% -> gamma=0.033).

Performance: each implied_vol() call ~0.1ms via brentq. For a 9-month
backtest with ~250k tick-evaluations x 2 short legs = ~50s of greeks
overhead - acceptable.
"""
from __future__ import annotations
import math
from scipy.special import ndtr  # exact function scipy.stats.norm.cdf wraps
from scipy.optimize import brentq

# Risk-free rate; small influence on near-expiry greeks. Use a single value
# rather than fetching daily for now; backtest sensitivity is very low.
RISK_FREE_RATE = 0.05

# Trading-time annualization (252 trading days x 6.5 hours = 1638 hrs/yr).
# Matches v3_snapshot/core/iv_solver.expected_move() T_years convention.
SEC_PER_TRADING_YEAR = 252 * 6.5 * 3600

# Standard-normal pdf (matches scipy.stats.norm.pdf; skips the slow rv wrapper).
_SQRT_2PI = math.sqrt(2.0 * math.pi)


def _npdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / _SQRT_2PI


def bs_price(S: float, K: float, T: float, sigma: float, is_call: bool,
             r: float = RISK_FREE_RATE) -> float:
    """Black-Scholes price for a European option. Returns intrinsic if T or
    sigma <= 0 (replay safety; never blocks the loop)."""
    if T <= 0 or sigma <= 0:
        return max(0.0, S - K) if is_call else max(0.0, K - S)
    sqrt_t = math.sqrt(T)
    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * sqrt_t)
    d2 = d1 - sigma * sqrt_t
    if is_call:
        return S * ndtr(d1) - K * math.exp(-r * T) * ndtr(d2)
    return K * math.exp(-r * T) * ndtr(-d2) - S * ndtr(-d1)


def bs_greeks(S: float, K: float, T: float, sigma: float, is_call: bool,
              r: float = RISK_FREE_RATE) -> dict:
    """Returns delta, gamma, vega (per 1% vol), theta (per day).
    Returns zeros if T or sigma <= 0."""
    if T <= 0 or sigma <= 0:
        return {"delta": 0.0, "gamma": 0.0, "vega": 0.0, "theta": 0.0}
    sqrt_t = math.sqrt(T)
    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * sqrt_t)
    d2 = d1 - sigma * sqrt_t
    pdf_d1 = _npdf(d1)
    delta = ndtr(d1) if is_call else ndtr(d1) - 1.0
    gamma = pdf_d1 / (S * sigma * sqrt_t)
    vega = S * pdf_d1 * sqrt_t / 100.0           # per 1% vol
    theta_per_year = (-(S * pdf_d1 * sigma) / (2.0 * sqrt_t)
                       - r * K * math.exp(-r * T)
                          * (ndtr(d2) if is_call else -ndtr(-d2)))
    theta = theta_per_year / 252.0                # per trading day
    return {"delta": delta, "gamma": gamma, "vega": vega, "theta": theta}


def implied_vol(price: float, S: float, K: float, T: float, is_call: bool,
                  r: float = RISK_FREE_RATE,
                  iv_lo: float = 0.005, iv_hi: float = 5.0) -> float | None:
    """Invert Black-Scholes for sigma. Returns None when:
      - price <= 0 or T <= 0
      - price below intrinsic (no positive IV exists)
      - brentq fails to bracket (rare, e.g. extreme parameters)
    """
    if price <= 0 or T <= 0:
        return None
    intrinsic = max(0.0, S - K) if is_call else max(0.0, K - S)
    if price <= intrinsic + 1e-4:
        return None
    try:
        return brentq(lambda s: bs_price(S, K, T, s, is_call, r) - price,
                       iv_lo, iv_hi, xtol=1e-4, maxiter=50)
    except (ValueError, RuntimeError):
        return None


def t_years_remaining(now_seconds_to_expiry: float) -> float:
    """Convert seconds-until-expiry to fraction of a trading year."""
    return max(60.0, now_seconds_to_expiry) / SEC_PER_TRADING_YEAR
