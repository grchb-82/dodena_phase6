"""Versioned, read-only exchange of cached phase6 learning data.

This is an in-process Python interface for other HA integrations, not an HTTP
endpoint or a Home Assistant service. It never authenticates or requests data.
"""

from datetime import date, timedelta, timezone
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import (
    BookSnapshot,
    FamilySnapshot,
    LearnerSnapshot,
    Phase6Coordinator,
)

SCHEMA_VERSION = 1
MAX_AGE = timedelta(hours=2)


def _book_data(book: BookSnapshot, as_of: date) -> dict[str, Any]:
    """Export only normalized learning metrics and collection identity."""
    activity = []
    for day, row in sorted(book.activity.items()):
        if day > as_of:
            continue
        progress = row.progress(book.daily_limit)
        activity.append(
            {
                "date": day.isoformat(),
                "due_cards": row.due,
                "open_cards": row.open,
                "regular_cards": row.regular,
                "test_cards": row.test,
                "new_cards": row.new,
                "learning_seconds": row.seconds,
                "target_cards": progress.target,
                "credited_cards": progress.credited,
                "percent": progress.percent,
            }
        )
    return {
        "collection_id": book.book.id,
        "owner_id": book.book.owner_id,
        "name": book.book.name,
        "daily_limit": book.daily_limit,
        "last_practiced": (
            book.book.last_practiced.isoformat() if book.book.last_practiced else None
        ),
        "recommended_today": book.book.recommended_today,
        "recommended_tomorrow": book.book.recommended_tomorrow,
        "activity": activity,
        "forecast": [
            {
                "date": day.isoformat(),
                "recommended_cards": row.recommended,
                "overdue_cards": row.overdue,
            }
            for day, row in sorted(book.forecast.items())
            if day >= as_of
        ],
    }


def _learner_data(learner: LearnerSnapshot, as_of: date) -> dict[str, Any]:
    """A weekly percentage is usable only with complete collection coverage."""
    week = learner.weekly
    complete = week.complete and bool(learner.books)
    return {
        "learner_id": learner.learner.id,
        "name": learner.learner.name,
        "collections": [
            _book_data(book, as_of) for _, book in sorted(learner.books.items())
        ],
        "previous_week": {
            "coverage_complete": complete,
            "practice_days": week.practice_days if complete else None,
            "learning_seconds": week.seconds if complete else None,
            "regular_cards": week.regular if complete else None,
            "test_cards": week.test if complete else None,
            "new_cards": week.new if complete else None,
            "target_cards": week.progress.target if complete else None,
            "credited_cards": week.progress.credited if complete else None,
            "percent": week.progress.percent if complete else None,
        },
    }


def _snapshot_data(entry_id: str, snapshot: FamilySnapshot) -> dict[str, Any]:
    """Return a detached JSON-compatible value; no mutable source data escapes."""
    observed_at = snapshot.observed_at
    as_of = observed_at.date()
    return {
        "schema_version": SCHEMA_VERSION,
        "entry_id": entry_id,
        "date": as_of.isoformat(),
        "observed_at": observed_at.isoformat(),
        "week_start": snapshot.week_start.isoformat(),
        "week_end": snapshot.week_end.isoformat(),
        "learners": [
            _learner_data(learner, as_of)
            for _, learner in sorted(snapshot.learners.items())
        ],
    }


@callback
def async_get_learning_snapshot(
    hass: HomeAssistant, entry_id: str
) -> dict[str, Any] | None:
    """Read a loaded account's current-day snapshot, or None if unavailable.

    Call on the HA event loop. Missing activity dates and empty lists do not
    establish that a child did not study; no zero-valued records are synthesized.
    """
    entry = hass.config_entries.async_get_entry(entry_id)
    if (
        entry is None
        or entry.domain != DOMAIN
        or entry.state != ConfigEntryState.LOADED
    ):
        return None
    coordinator = getattr(entry, "runtime_data", None)
    if (
        not isinstance(coordinator, Phase6Coordinator)
        or not coordinator.last_update_success
    ):
        return None
    snapshot = coordinator.data
    if not isinstance(snapshot, FamilySnapshot):
        return None
    observed_at = snapshot.observed_at
    now = dt_util.now()
    if observed_at.tzinfo is None or observed_at.date() != now.date():
        return None
    age = now.astimezone(timezone.utc) - observed_at.astimezone(timezone.utc)
    if not timedelta(0) <= age <= MAX_AGE:
        return None
    return _snapshot_data(entry.entry_id, snapshot)
