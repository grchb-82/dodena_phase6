"""Fetch family data and calculate daily and weekly learning progress."""

import logging
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta

from aiohttp import ClientSession
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .client import AuthenticationError, Phase6Client, Phase6Error, ReportUnavailable
from .const import CONF_BOOK_LIMITS, DOMAIN, book_option_key
from .models import (
    Activity,
    Book,
    Learner,
    LearningProgress,
    Prediction,
    parse_activity,
    parse_books,
    parse_family,
    parse_forecast,
)
from .weekly import WeeklyActivity, evaluate_week, previous_week

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class BookSnapshot:
    """Collection activity, forecast and configured review cap."""

    book: Book
    current_day: date
    activity: dict[date, Activity]
    forecast: dict[date, Prediction]
    daily_limit: int | None

    @property
    def today(self) -> Activity | None:
        return self.activity.get(self.current_day)

    @property
    def today_progress(self) -> LearningProgress | None:
        activity = self.today
        return activity.progress(self.daily_limit) if activity is not None else None


@dataclass(frozen=True)
class LearnerSnapshot:
    """HA data for one confirmed child profile."""

    learner: Learner
    books: dict[tuple[str, str], BookSnapshot]
    weekly: WeeklyActivity


@dataclass(frozen=True)
class FamilySnapshot:
    """One consistent family update."""

    learners: dict[str, LearnerSnapshot]
    week_start: date
    week_end: date
    observed_at: datetime = field(compare=False)


class Phase6Coordinator(DataUpdateCoordinator[FamilySnapshot]):
    """Share one family update among all entities."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        session: ClientSession,
        client: Phase6Client,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(hours=1),
            always_update=False,
        )
        self._entry = entry
        self.session = session
        self._client = client

    async def _async_update_data(self) -> FamilySnapshot:
        try:
            return await self._fetch_family()
        except AuthenticationError:
            raise ConfigEntryAuthFailed("phase6 needs a new sign-in") from None
        except Phase6Error as err:
            raise UpdateFailed(str(err)) from None

    async def _fetch_family(self) -> FamilySnapshot:
        observed_at = dt_util.now()
        today = observed_at.date()
        days = previous_week(today)
        account_id = self._entry.unique_id or await self._client.account_id()
        book_limits = self._entry.options.get(CONF_BOOK_LIMITS, {})
        learners = {}
        for learner in parse_family(await self._client.family(account_id)):
            books = {}
            for book in parse_books(await self._client.books(learner.id)):
                activity, forecast = await self._fetch_book(learner, book)
                limit = book_limits.get(book_option_key(book.key))
                if limit is not None:
                    book = replace(
                        book,
                        recommended_today=_capped(book.recommended_today, limit),
                        recommended_tomorrow=_capped(book.recommended_tomorrow, limit),
                    )
                    forecast = {
                        day: replace(row, recommended=min(row.recommended, limit))
                        for day, row in forecast.items()
                    }
                books[book.key] = BookSnapshot(book, today, activity, forecast, limit)
            learners[learner.id] = LearnerSnapshot(
                learner,
                books,
                evaluate_week(
                    days, [(book.activity, book.daily_limit) for book in books.values()]
                ),
            )

        return FamilySnapshot(learners, days[0], days[-1], observed_at)

    async def _fetch_book(
        self, learner: Learner, book: Book
    ) -> tuple[dict[date, Activity], dict[date, Prediction]]:
        try:
            activity = parse_activity(
                await self._client.activity(learner.id, book.id, book.owner_id)
            )
        except ReportUnavailable:
            activity = {}
        try:
            forecast = parse_forecast(
                await self._client.forecast(learner.id, book.id, book.owner_id)
            )
        except ReportUnavailable:
            forecast = {}
        return activity, forecast


Phase6ConfigEntry = ConfigEntry[Phase6Coordinator]


def _capped(value: int | None, limit: int) -> int | None:
    return min(value, limit) if value is not None else None
