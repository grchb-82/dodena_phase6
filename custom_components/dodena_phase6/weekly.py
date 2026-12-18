"""Evaluate the last completed calendar week and distribute its reward budget."""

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


@dataclass(frozen=True)
class Allocation:
    """The share in tenths of a percent and optional whole minutes."""

    share_tenths: int
    minutes: int | None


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


def _distribute(weights: dict[str, int], units: int) -> dict[str, int]:
    """Use largest remainders with a stable tie break."""
    total = sum(weights.values())
    quotients = {
        profile: divmod(weight * units, total) for profile, weight in weights.items()
    }
    allocated = {profile: quotient for profile, (quotient, _) in quotients.items()}
    order = sorted(weights, key=lambda profile: (-quotients[profile][1], profile))
    for profile in order[: units - sum(allocated.values())]:
        allocated[profile] += 1
    return allocated


def allocate(
    activities: dict[str, WeeklyActivity], budget_minutes: int | None
) -> dict[str, Allocation]:
    """Allocate only when coverage is complete and there are practice days."""
    if not all(activity.complete for activity in activities.values()):
        return {}
    weights = {
        profile: activity.practice_days for profile, activity in activities.items()
    }
    if not sum(weights.values()):
        return {}
    shares = _distribute(weights, 1000)
    minutes = {} if budget_minutes is None else _distribute(weights, budget_minutes)
    return {
        profile: Allocation(share, minutes.get(profile))
        for profile, share in shares.items()
    }
