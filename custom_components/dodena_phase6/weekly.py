"""Evaluate learning activity and target completion over the previous week."""

from dataclasses import dataclass
from datetime import date, timedelta

from .models import Activity, LearningProgress


@dataclass(frozen=True)
class WeeklyActivity:
    """The totals and completeness of a child's previous week."""

    practice_days: int
    regular: int
    test: int
    new: int
    seconds: int
    complete: bool
    progress: LearningProgress


def previous_week(today: date) -> tuple[date, ...]:
    """Return Monday to Sunday of the preceding week in HA's local date."""
    monday = today - timedelta(days=today.weekday() + 7)
    return tuple(monday + timedelta(days=offset) for offset in range(7))


def evaluate_week(
    days: tuple[date, ...], reports: list[tuple[dict[date, Activity], int | None]]
) -> WeeklyActivity:
    """Sum target and credited reviews across book days with complete coverage."""
    practiced = set()
    regular = test = new = seconds = 0
    target = credited = 0
    complete = True
    for report, daily_limit in reports:
        for day in days:
            activity = report.get(day)
            if activity is None:
                complete = False
                continue
            if activity.practiced:
                practiced.add(day)
            regular += activity.regular
            test += activity.test
            new += activity.new
            seconds += activity.seconds
            progress = activity.progress(daily_limit)
            target += progress.target
            credited += progress.credited
    return WeeklyActivity(
        len(practiced),
        regular,
        test,
        new,
        seconds,
        complete,
        LearningProgress(target, credited),
    )
