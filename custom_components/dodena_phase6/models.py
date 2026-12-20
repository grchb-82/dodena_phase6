"""Normalize phase6 family, activity and forecast responses."""

from dataclasses import dataclass
from datetime import date

from .client import Phase6Error


@dataclass(frozen=True)
class Book:
    """A learner's collection and its current recommendations."""

    id: str
    owner_id: str
    name: str
    last_practiced: date | None
    recommended_today: int | None
    recommended_tomorrow: int | None

    @property
    def key(self) -> tuple[str, str]:
        return self.id, self.owner_id


@dataclass(frozen=True)
class Learner:
    """A confirmed child profile."""

    id: str
    name: str


@dataclass(frozen=True)
class LearningProgress:
    """Regular cards learned toward a vocabulary target."""

    target: int
    learned: int

    @property
    def credited(self) -> int:
        """Count work toward the target only."""
        return min(self.learned, self.target)

    @property
    def percent(self) -> float | None:
        """Return the completion percentage when there is a target."""
        return round(100 * self.credited / self.target, 1) if self.target else None


@dataclass(frozen=True)
class Activity:
    """One day of activity with raw learning duration in seconds."""

    due: int
    open: int
    regular: int
    test: int
    new: int
    seconds: int

    @property
    def practiced(self) -> bool:
        return self.regular + self.test + self.new > 0

    def progress(self, daily_limit: int | None) -> LearningProgress:
        """Measure regular reviews against the due cards and optional cap."""
        target = self.due if daily_limit is None else min(self.due, daily_limit)
        return LearningProgress(target, self.regular)


@dataclass(frozen=True)
class Prediction:
    """Recommended and overdue card counts on one forecast date."""

    recommended: int
    overdue: int


def _value(value: dict, key: str, expected: type):
    result = value[key]
    if type(result) is not expected:
        raise ValueError(f"Unexpected type for {key}")
    return result


def _count(value: dict, key: str) -> int:
    result = _value(value, key, int)
    if result < 0:
        raise ValueError(f"Negative count for {key}")
    return result


def _date(value: dict, key: str) -> date:
    return date.fromisoformat(_value(value, key, str).split("T", 1)[0])


def _recommendation(data: dict, key: str) -> int | None:
    if key not in data:
        return None
    return _count(_value(data, key, dict), "cardCount")


def _book(identifier: dict, collection: dict) -> Book:
    content = _value(collection, "subjectContent", dict)
    metadata = _value(collection, "subjectMetadata", dict)
    counters = collection.get("groupedCardCount", {}).get("cardCounts", {})
    return Book(
        _value(identifier, "id", str),
        _value(identifier, "ownerId", str),
        _value(content, "name", str),
        _date(metadata, "lastPracticedDate")
        if metadata.get("lastPracticedDate")
        else None,
        _recommendation(counters, "SHOULD_PRACTICE_TODAY"),
        _recommendation(counters, "SHOULD_PRACTICE_TOMORROW"),
    )


def parse_family(payload: dict) -> tuple[Learner, ...]:
    """Return all confirmed children in the account's family groups."""
    try:
        family_groups = {
            _value(group, "id", str)
            for group in _value(payload, "groups", list)
            if _value(group, "type", str) == "Family"
        }
        learners = {}
        for profile in _value(payload, "members", list):
            if (
                _value(profile, "isAdmin", bool)
                or not _value(profile, "isConfirmed", bool)
                or not family_groups.intersection(_value(profile, "groupIds", list))
            ):
                continue
            learner_id = _value(profile, "id", str)
            learners[learner_id] = Learner(learner_id, _value(profile, "name", str))
        return tuple(learners.values())
    except (AttributeError, KeyError, TypeError, ValueError):
        raise Phase6Error("Invalid family data from phase6") from None


def parse_books(payload: dict) -> tuple[Book, ...]:
    """Read the learner's full collection list and deduplicate subject IDs."""
    try:
        books = {}
        for identifier, collection in _value(payload, "subjects", list):
            book = _book(identifier, collection)
            books[book.key] = book
        return tuple(books.values())
    except (AttributeError, KeyError, TypeError, ValueError):
        raise Phase6Error("Invalid collection data from phase6") from None


def parse_activity(payload: dict) -> dict[date, Activity]:
    """Return one activity record per date. Conflicting records are invalid."""
    try:
        records = {}
        for row in _value(payload, "dayActivityList", list):
            day = _date(row, "date")
            activity = Activity(
                _count(row, "totalDueCards"),
                _count(row, "dueCardsLeft"),
                _count(row, "dueCards"),
                _count(row, "notDueCards"),
                _count(row, "newCards"),
                _count(row, "learningDuration"),
            )
            if day in records and records[day] != activity:
                raise ValueError("Conflicting activity for the same day")
            records[day] = activity
        return records
    except (AttributeError, KeyError, TypeError, ValueError):
        raise Phase6Error("Invalid activity data from phase6") from None


def parse_forecast(payload: dict) -> dict[date, Prediction]:
    """Read the forecast exactly as supplied by phase6, date by date."""
    try:
        return {
            _date(row, "date"): Prediction(
                _count(row, "recommendedCards"), _count(row, "overdueCards")
            )
            for row in _value(payload, "predictionList", list)
        }
    except (AttributeError, KeyError, TypeError, ValueError):
        raise Phase6Error("Invalid forecast data from phase6") from None
