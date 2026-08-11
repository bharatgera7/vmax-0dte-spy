# VMAX SPY 0DTE

VMAX is an experimental SPY 0DTE iron-condor constellation. It studies whether
frequent, small, independently managed iron condors can follow the intraday SPY
path and converge to positive portfolio expectancy without regime prediction.

The initial research contract is deliberately narrow:

- enter one quantity-1 SPY iron condor every 5 or 10 minutes;
- accept entries from 10:00 through 15:00 America/New_York;
- select both short legs near 18 absolute delta and use $4 protective wings;
- manage the put and call spreads independently;
- close a threatened side when spot consumes 45% of its entry distance to the
  short strike;
- apply no VIX, IV, VWAP, geometry, profit-target, daily-P&L, or discretionary
  entry filters; and
- flatten every remaining leg at 15:45 ET.

The strategy, replay adapter, and future live adapter must call the same shared
state machine. Live trading is disabled until replay evidence and an independent
review establish that the implementation is suitable for paper testing.

This project is inspired by the high-frequency SPX credit-spread discussion in
the tastylive video [*How 0 DTE Turned This Uber Driver Into A
Millionaire*](https://www.youtube.com/watch?v=-kLqp_4JLmU), but it does not
claim to reproduce that trader's portfolio, long-tail hedges, execution,
sizing, or results.

## Replay

The default replay clock requires every exact SPY NBBO at `:02.000` from 10:00
through 15:45 and complete, non-crossed, same-minute ThetaData option NBBOs
with a positive ask. A calendar-derived session census prevents wholly absent
cache days from disappearing silently. Option marks are never carried forward.
Scheduled early-close sessions are excluded from this fixed-hours baseline.
The adapter does not inspect VIX, VWAP, option PIT (including `:02.700`), vendor
Greeks, or live audit logs.

```sh
./vmax-theta backtest \
  --start 2025-08-11 \
  --end 2026-08-10 \
  --compare-intervals 5,10 \
  --jobs 1 \
  --out outputs/vmax-v0.1-one-year.json
```

Replay P&L is gross midpoint P&L. It is suitable for testing the strategy
shape, not for claiming executable returns. A later execution study must
apply commissions and bid/ask or measured fill slippage before paper-live
promotion.

## Safety

`./vmax-theta live` is intentionally disabled. The shared strategy state
machine has a live adapter interface, but production ThetaData and broker
adapters are outside the v0.1 research baseline.
