from vmax.metrics import summarize_days


def test_cost_sensitivity_is_per_completed_ic() -> None:
    metrics = summarize_days(
        [
            {
                "pnl": 10.0,
                "trade_pnl": [4.0, 6.0],
                "natural_fill_pnl": 2.0,
                "natural_fill_trades": 2,
            }
        ]
    )
    assert metrics["cost_sensitivity_total_pnl"] == {
        "$1_per_ic": 8.0,
        "$2_per_ic": 6.0,
        "$4_per_ic": 2.0,
    }
