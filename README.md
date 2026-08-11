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
the tastylive video *How 0 DTE Turned This Uber Driver Into A Millionaire*, but
it does not claim to reproduce that trader's portfolio, long-tail hedges,
execution, sizing, or results.

