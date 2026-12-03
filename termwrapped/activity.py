"""How long the machine was switched on each day, and which days came in a row.

The journal writes entries all the time while the machine is awake and stops
while it sleeps or is off. So "on time" is the total of the gaps between
journal entries, as long as no gap is longer than GAP seconds.
"""

from __future__ import annotations

import collections
import datetime as dt
from dataclasses import dataclass

from termwrapped.util import run

GAP = 15 * 60      # a longer silence means sleep or power off
ACTIVE = 15 * 60   # a day counts as "active" with at least this much on time


@dataclass
class ActivityStats:
    on: collections.Counter  # ISO day -> seconds switched on
    first: float             # first journal entry we saw, epoch seconds

    @property
    def total_hours(self) -> float:
        return sum(self.on.values()) / 3600

    @property
    def days_tracked(self) -> int:
        return len(self.on)

    def longest_day(self) -> tuple[str, float]:
        day, secs = max(self.on.items(), key=lambda kv: kv[1])
        return day, secs / 3600

    def active_days(self) -> list[dt.date]:
        return sorted(dt.date.fromisoformat(d) for d, s in self.on.items() if s >= ACTIVE)

    def longest_streak(self) -> tuple[int, dt.date, dt.date] | None:
        """Most consecutive active days, with the first and last day of that run."""
        days = self.active_days()
        if not days:
            return None
        best_len, best_start, best_end = 1, days[0], days[0]
        run_len, run_start = 1, days[0]
        for prev, day in zip(days, days[1:]):
            if (day - prev).days == 1:
                run_len += 1
            else:
                run_len, run_start = 1, day
            if run_len > best_len:
                best_len, best_start, best_end = run_len, run_start, day
        return best_len, best_start, best_end

    def to_dict(self) -> dict:
        streak = self.longest_streak()
        day, hours = self.longest_day()
        return {
            "hours_on": round(self.total_hours, 1),
            "days_tracked": self.days_tracked,
            "longest_day": {"day": day, "hours": round(hours, 1)},
            "longest_streak": streak[0] if streak else 0,
        }


def parse(lines: str, year: int) -> ActivityStats | None:
    stamps = []
    for line in lines.splitlines():
        head = line.split(" ", 1)[0]
        try:
            stamps.append(float(head))
        except ValueError:
            continue
    stamps.sort()
    on: collections.Counter = collections.Counter()
    for a, b in zip(stamps, stamps[1:]):
        gap = b - a
        if gap > GAP:
            continue
        day = dt.datetime.fromtimestamp(a)
        if day.year == year:
            on[day.date().isoformat()] += gap
    if not on:
        return None
    return ActivityStats(on, stamps[0])


def collect(year: int) -> ActivityStats | None:
    out = run(
        ["journalctl", "--no-pager", "-q", "-o", "short-unix",
         "--since", f"{year}-01-01", "--until", f"{year + 1}-01-01"],
        timeout=120,
    )
    return parse(out, year) if out else None
