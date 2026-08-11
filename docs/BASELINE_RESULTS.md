# VMAX v0.1 One-Year Baseline

## Test contract

- Window: 2025-08-11 through 2026-08-10, 247 certified sessions
- Clock: exact SPY NBBO at `:02.000`; same-minute option NBBO at minute `t`
- Data gate: calendar-derived session census, complete `:02.000` decision grid,
  and complete non-crossed two-sided option NBBOs with positive asks; no
  carried-forward option marks
- Exclusions: three scheduled early-close sessions and one session with a
  missing exact `:02.000` SPY decision minute
- Options: SPY 0DTE, quantity 1, 18-delta shorts, $4 wings
- Entries: 10:00-15:00 ET, every 5 or 10 minutes
- Exits: 45% threatened-side cut; flatten remaining sides at 15:45 ET
- No VIX, IV, VWAP, geometry, profit target, day-P&L, or regime filters
- No option PIT input; `:02.700` is explicitly outside this replay contract
- P&L: gross NBBO midpoint, with separate fill-cost sensitivity

## Results

| Metric | 10-minute | 5-minute |
|---|---:|---:|
| Gross midpoint P&L | $16,549.00 | $33,489.50 |
| Sessions / ICs | 247 / 7,600 | 247 / 14,957 |
| Daily win rate | 63.56% | 62.75% |
| Trade win rate | 58.99% | 59.36% |
| Daily mean / SD | $67.00 / $336.91 | $135.59 / $666.95 |
| Worst day | -$1,153.50 | -$2,352.00 |
| Max drawdown | -$1,744.00 | -$3,405.00 |
| CVaR5 | -$822.46 | -$1,628.50 |
| Sharpe / Sortino | 3.16 / 4.73 | 3.23 / 4.84 |
| Calmar proxy | 9.68 | 10.03 |
| Max open ICs | 31 | 61 |
| Peak modeled loss budget | $21,711 | $42,830 |
| Threatened-side cuts | 7,685 | 15,138 |
| Full displayed-spread P&L | -$14,602 | -$27,688 |

### Cost sensitivity

| Assumed total drag per completed IC | 10-minute P&L | 5-minute P&L |
|---|---:|---:|
| $1 | $8,949.00 | $18,532.50 |
| $2 | $1,349.00 | $3,575.50 |
| $4 | -$13,851.00 | -$26,338.50 |

Gross midpoint break-even drag is about $2.18 per IC for the 10-minute arm and
$2.24 for the 5-minute arm. This is a narrow execution margin for a four-leg
strategy.

## Monthly gross midpoint P&L

| Month | 10-minute | 5-minute |
|---|---:|---:|
| 2025-08 | $1,575.00 | $3,205.50 |
| 2025-09 | $862.00 | $2,086.50 |
| 2025-10 | $1,620.00 | $3,160.00 |
| 2025-11 | $689.00 | $1,047.00 |
| 2025-12 | $2,806.00 | $5,444.00 |
| 2026-01 | -$74.00 | $104.00 |
| 2026-02 | $1,546.50 | $3,089.50 |
| 2026-03 | $2,154.50 | $3,254.00 |
| 2026-04 | $2,914.00 | $6,021.00 |
| 2026-05 | $483.50 | $1,397.00 |
| 2026-06 | $468.00 | $1,646.50 |
| 2026-07 | $451.00 | $852.50 |
| 2026-08 | $1,053.50 | $2,182.00 |

## Verdict

The midpoint backtest supports the narrow constellation hypothesis: repeated
independent ICs produced positive gross expectancy across the full year. It
does not validate the stronger claim that 45% threatened-side cuts alone make
the portfolio low risk. Stacking multiplies correlated exposure; the 5-minute
arm approximately doubles both P&L and tail loss rather than creating a safer
equilibrium.

The 10-minute arm is the better research baseline because its risk-adjusted
metrics are nearly identical with roughly half the capital and tail exposure.
Neither arm is ready for paper or live trading: realistic fill quality is the
dominant unresolved variable, and the observed daily loss bounds are too large
for an unfiltered quantity-1 sleeve.
