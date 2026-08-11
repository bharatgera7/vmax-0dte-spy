"""Exchange-session exceptions used by the fixed-hours VMAX experiment."""
from __future__ import annotations

from datetime import date, timedelta


# The first research baseline is deliberately calendar-certified only for its
# requested one-year window. Extending the replay beyond these years requires
# adding the exchange holiday census first; silently treating holidays as data
# outages would contaminate both coverage and performance statistics.
MARKET_HOLIDAY_DAYS = frozenset(
    {
        "2025-01-01",
        "2025-01-09",
        "2025-01-20",
        "2025-02-17",
        "2025-04-18",
        "2025-05-26",
        "2025-06-19",
        "2025-07-04",
        "2025-09-01",
        "2025-11-27",
        "2025-12-25",
        "2026-01-01",
        "2026-01-19",
        "2026-02-16",
        "2026-04-03",
        "2026-05-25",
        "2026-06-19",
        "2026-07-03",
        "2026-09-07",
        "2026-11-26",
        "2026-12-25",
    }
)
SUPPORTED_CALENDAR_YEARS = frozenset({2025, 2026})


# VMAX v0.1 intentionally excludes shortened sessions rather than pretending
# that its 10:00-15:00 admission window exists after the 13:00 exchange close.
# This list mirrors the certified SPY replay calendar through 2026.
EARLY_CLOSE_DAYS = frozenset(
    {
        "2018-07-03",
        "2018-11-23",
        "2018-12-24",
        "2019-07-03",
        "2019-11-29",
        "2019-12-24",
        "2020-11-27",
        "2020-12-24",
        "2021-11-26",
        "2022-11-25",
        "2023-07-03",
        "2023-11-24",
        "2024-07-03",
        "2024-11-29",
        "2024-12-24",
        "2025-07-03",
        "2025-11-28",
        "2025-12-24",
        "2026-07-02",
        "2026-11-27",
        "2026-12-24",
    }
)


def is_early_close(day_iso: str) -> bool:
    return day_iso in EARLY_CLOSE_DAYS


def expected_sessions(start_iso: str, end_iso: str) -> list[str]:
    """Enumerate every scheduled NYSE session in the certified date range."""
    start = date.fromisoformat(start_iso)
    end = date.fromisoformat(end_iso)
    if end < start:
        raise ValueError("end date must not precede start date")
    years = set(range(start.year, end.year + 1))
    unsupported = years.difference(SUPPORTED_CALENDAR_YEARS)
    if unsupported:
        raise ValueError(
            "VMAX exchange calendar is not certified for year(s): "
            + ", ".join(str(year) for year in sorted(unsupported))
        )

    sessions: list[str] = []
    cursor = start
    while cursor <= end:
        day_iso = cursor.isoformat()
        if cursor.weekday() < 5 and day_iso not in MARKET_HOLIDAY_DAYS:
            sessions.append(day_iso)
        cursor += timedelta(days=1)
    return sessions
