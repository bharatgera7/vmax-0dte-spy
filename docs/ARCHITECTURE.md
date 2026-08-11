# Architecture

## Shared strategy core

`vmax.strategy.ConstellationEngine` owns schedule admission, in-house-delta
strike selection, four-leg construction, independent put and call side state,
the 45% threatened-side cut, and end-of-day flattening. Both replay and any
future live adapter call `on_minute`; adapters expose market data only and may
not carry a private copy of strategy behavior.

## Replay input contract

`vmax.data.thetadata_loader` is deliberately small and fail-closed:

- `stock_quote_1s/SPY/...` supplies exact `:02.000` SPY NBBO and the engine
  preserves that timestamp;
- `option_quote_1m/SPY/...` supplies the same-minute 0DTE option NBBO surface;
- every required SPY decision minute and both sides of every option NBBO must
  be complete, finite, non-crossed, and have a positive ask;
- option marks are never carried forward or mixed across timestamps;
- a threatened-side cut latches until a complete same-minute spread mark can
  execute it; and
- scheduled early-close sessions are excluded from the fixed-hours v0.1 test;
- strike deltas are derived from in-house IV inversion and Black-Scholes; and
- missing exact SPY or four-leg option markets skip the affected day or slot.

No VIX, VWAP, option-PIT, audit-log, or legacy fallback path exists in this
adapter.

## Live boundary

`vmax.live` defines market-data and signal-sink protocols around the same
engine. The repository does not yet contain a production adapter and the CLI
rejects `live`. Enabling paper or live execution requires a separate reviewed
change covering durable trade contracts, restart adoption, stale-data gates,
single-process locking, side-specific closure signals, and dashboard health.
