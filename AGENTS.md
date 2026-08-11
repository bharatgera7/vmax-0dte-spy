# VMAX Agent Rules

## Repository Safety

- Treat `/Users/bratg/LocalBacktests/vmax-0dte-spy` as the future live execution
  folder. Never branch, switch, or run experiments there.
- Every agent works on a private `codex/`, `claude/`, or `grok/` branch in an
  isolated worktree created from refreshed `origin/main`.
- Never copy credentials, caches, logs, controller state, or broker artifacts
  into Git.
- No agent may enable live order emission without an explicit user request and
  a separately reviewed live-readiness PR.

## Strategy Integrity

- Replay and live execution must use the same shared strategy state machine.
- The baseline VMAX model permits only schedule gates, the 45% threatened-side
  cut, and the 15:45 ET flatten. Any additional entry, exit, risk, or sizing
  rule requires an explicit model version and A/B evidence.
- Market-data decisions use the SPY modern clock: every exact `:02.000`
  underlying minute is required, and option marks must be complete two-sided
  NBBOs with positive asks from that decision minute. Do not carry option marks
  forward or use option PIT overlays, including `:02.700`, for ordinary
  research.
- Enumerate sessions from the certified exchange calendar before checking cache
  availability. A wholly absent data day must be reported as skipped, never
  disappear from the requested replay window.
- Compute strike deltas with in-house Black-Scholes/IV inversion. Vendor Greeks
  are diagnostics only.
- Failed or incomplete leg construction must skip the entry. It must never
  substitute a different structure.

## Validation

- Start strategy research with a trailing one-year replay for iteration speed.
- Report total P&L, daily and trade win rates, worst day, max drawdown, daily
  standard deviation, CVaR5, trade count, maximum concurrent risk, and per-year
  or per-month stability as applicable.
- Compare 5-minute and 10-minute schedules before freezing the first model.
- Add deterministic unit tests for cadence, leg selection, threatened-side
  cuts, independent-side lifecycle, force close, and no-filter invariants.
- Run an independent Codex CLI review before proposing any live-capable change.

## Publishing

- Keep changes focused and auditable. Do not import IBKR or unrelated legacy
  strategy code.
- Open a PR; do not merge strategy or live-engine changes without review.
- Never touch another agent's dirty worktree or revert user-owned changes.
