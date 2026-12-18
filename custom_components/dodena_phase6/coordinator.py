"""Fetch family data and calculate the weekly screen-time allocation."""

import logging
from dataclasses import dataclass
from datetime import date, timedelta

from aiohttp import ClientSession
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .client import AuthenticationError, Phase6Client, Phase6Error, ReportUnavailable
from .const import CONF_WEEKLY_BUDGET, DOMAIN
from .models import (
    Activity,
    Book,
    Learner,
    Prediction,
    parse_activity,
    parse_books,
    parse_family,
    parse_forecast,
)
from .weekly import Allocation, WeeklyActivity, allocate, evaluate_week, previous_week

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class BookSnapshot:
    """Collection details shown today and in the forecast."""

    book: Book
    today: Activity | None
    forecast: dict[date, Prediction]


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
    allocation: dict[str, Allocation]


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
        today = dt_util.now().date()
        days = previous_week(today)
        account_id = self._entry.unique_id or await self._client.account_id()
        learners = {}
        for learner in parse_family(await self._client.family(account_id)):
            reports = []
            books = {}
            for book in parse_books(await self._client.books(learner.id)):
                activity, forecast = await self._fetch_book(learner, book)
                reports.append(activity)
                books[book.key] = BookSnapshot(book, activity.get(today), forecast)
            learners[learner.id] = LearnerSnapshot(
                learner, books, evaluate_week(days, reports)
            )

        budget = self._entry.options.get(CONF_WEEKLY_BUDGET)
        allocation = allocate(
            {learner_id: result.weekly for learner_id, result in learners.items()},
            budget,
        )
        return FamilySnapshot(learners, days[0], days[-1], allocation)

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
