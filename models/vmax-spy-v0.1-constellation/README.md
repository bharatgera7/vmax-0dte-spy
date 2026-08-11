# vmax-spy-v0.1-constellation

This is the first intentionally unfiltered VMAX research model. It opens W4
iron condors around 18 absolute delta on a fixed cadence and manages each side
only through the 45% spot-to-short consumption rule or the 15:45 ET flatten.

The frozen research default is the 10-minute cadence. The one-year comparison
showed almost identical risk-adjusted efficiency to 5 minutes while using about
half the capital and taking about half the worst-day and drawdown exposure.

The model has no VIX, IV, VWAP, geometry, path, P&L, loss-streak, credit-floor,
profit-target, or day-type controls. Missing or non-positive four-leg markets
are construction failures, not strategy filters, and cause that slot to sit out.
Incomplete or crossed NBBOs are unusable, option marks are never carried
forward, and scheduled early-close sessions are excluded.

This model is not approved for paper or live execution. Its midpoint edge is
too sensitive to fill drag; see `docs/BASELINE_RESULTS.md`.
