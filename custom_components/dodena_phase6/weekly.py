"""Evaluate the last completed calendar week and calculate screen-time shares."""

from dataclasses import dataclass
from datetime import date, timedelta

from .models import Activity


@dataclass(frozen=True)
class WeeklyActivity:
    """The totals and completeness of a child's previous week."""

    practice_days: int
    regular: int
    test: int
    new: int
    seconds: int
    complete: bool


def previous_week(today: date) -> tuple[date, ...]:
    """Return Monday to Sunday of the preceding week in HA's local date."""
    monday = today - timedelta(days=today.weekday() + 7)
    return tuple(monday + timedelta(days=offset) for offset in range(7))


def evaluate_week(
    days: tuple[date, ...], reports: list[dict[date, Activity]]
) -> WeeklyActivity:
    """Count each practice day once across all of a learner's collections."""
    practiced = set()
    regular = test = new = seconds = 0
    complete = True
    for report in reports:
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
    return WeeklyActivity(len(practiced), regular, test, new, seconds, complete)


def calculate_shares(activities: dict[str, WeeklyActivity]) -> dict[str, int]:
    """Return tenths of a percent, using largest remainders for rounding."""
    if not all(activity.complete for activity in activities.values()):
        return {}
    weights = {
        profile: activity.practice_days for profile, activity in activities.items()
    }
    total = sum(weights.values())
    if not total:
        return {}
    quotients = {
        profile: divmod(weight * 1000, total) for profile, weight in weights.items()
    }
    shares = {profile: quotient for profile, (quotient, _) in quotients.items()}
    order = sorted(weights, key=lambda profile: (-quotients[profile][1], profile))
    for profile in order[: 1000 - sum(shares.values())]:
        shares[profile] += 1
    return shares
