"""Home Assistant sensors for phase6 activity and screen-time shares."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.const import PERCENTAGE, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import (
    BookSnapshot,
    FamilySnapshot,
    Phase6ConfigEntry,
    Phase6Coordinator,
)


@dataclass(frozen=True, kw_only=True)
class BookSensorDescription(SensorEntityDescription):
    """A book sensor and its value lookup."""

    value: Callable[[BookSnapshot], Any]


BOOK_SENSORS = (
    BookSensorDescription(
        key="due",
        translation_key="due",
        value=lambda data: data.today.due if data.today else None,
    ),
    BookSensorDescription(
        key="open",
        translation_key="open",
        value=lambda data: data.today.open if data.today else None,
    ),
    BookSensorDescription(
        key="recommended_today",
        translation_key="recommended_today",
        value=lambda data: data.book.recommended_today,
    ),
    BookSensorDescription(
        key="recommended_tomorrow",
        translation_key="recommended_tomorrow",
        value=lambda data: data.book.recommended_tomorrow,
    ),
    BookSensorDescription(
        key="regular_today",
        translation_key="regular_today",
        value=lambda data: data.today.regular if data.today else None,
    ),
    BookSensorDescription(
        key="learned_share_today",
        translation_key="learned_share_today",
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=1,
        value=lambda data: (
            progress.percent if (progress := data.today_progress) else None
        ),
    ),
    BookSensorDescription(
        key="minutes_today",
        translation_key="minutes_today",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        value=lambda data: round(data.today.seconds / 60, 2) if data.today else None,
    ),
    BookSensorDescription(
        key="last_practiced",
        translation_key="last_practiced",
        device_class=SensorDeviceClass.DATE,
        value=lambda data: data.book.last_practiced,
    ),
    BookSensorDescription(
        key="forecast",
        translation_key="forecast",
        value=lambda data: (
            sum(day.recommended for day in data.forecast.values())
            if data.forecast
            else None
        ),
    ),
)

WEEK_SENSORS = (
    SensorEntityDescription(key="practice_days", translation_key="practice_days"),
    SensorEntityDescription(
        key="weekly_minutes",
        translation_key="weekly_minutes",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
    SensorEntityDescription(
        key="screen_share",
        translation_key="screen_share",
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=1,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Phase6ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the initial entities and discover collections added later."""
    coordinator = entry.runtime_data
    known: set[tuple[str, tuple[str, str] | None]] = set()

    @callback
    def add_new_entities() -> None:
        entities = []
        for learner_id, data in coordinator.data.learners.items():
            learner_key = learner_id, None
            if learner_key not in known:
                known.add(learner_key)
                entities.extend(
                    WeeklySensor(
                        coordinator,
                        entry.entry_id,
                        learner_id,
                        data.learner.name,
                        description,
                    )
                    for description in WEEK_SENSORS
                )
            for book_key, snapshot in data.books.items():
                key = learner_id, book_key
                if key not in known:
                    known.add(key)
                    entities.extend(
                        BookSensor(
                            coordinator,
                            entry.entry_id,
                            learner_id,
                            data.learner.name,
                            snapshot,
                            description,
                        )
                        for description in BOOK_SENSORS
                    )
        if entities:
            async_add_entities(entities)

    add_new_entities()
    entry.async_on_unload(coordinator.async_add_listener(add_new_entities))


class Phase6Sensor(CoordinatorEntity[Phase6Coordinator], SensorEntity):
    """A sensor associated with a learner's device."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: Phase6Coordinator,
        entry_id: str,
        learner_id: str,
        learner_name: str,
    ) -> None:
        super().__init__(coordinator)
        self._learner_id = learner_id
        self._identity = f"{entry_id}/{learner_id}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._identity)},
            name=learner_name,
            manufacturer="phase6",
        )

    @property
    def available(self) -> bool:
        """Mark sensors unavailable when their child is absent from the source."""
        return super().available and self._learner_id in self.coordinator.data.learners


class BookSensor(Phase6Sensor):
    """A sensor for a learner's collection."""

    entity_description: BookSensorDescription

    def __init__(
        self,
        coordinator: Phase6Coordinator,
        entry_id: str,
        learner_id: str,
        learner_name: str,
        snapshot: BookSnapshot,
        description: BookSensorDescription,
    ) -> None:
        super().__init__(coordinator, entry_id, learner_id, learner_name)
        self.entity_description = description
        self._book_key = snapshot.book.key
        self._attr_unique_id = f"{self._identity}/{snapshot.book.id}/{snapshot.book.owner_id}/{description.key}"
        self._attr_translation_placeholders = {"book": snapshot.book.name}

    @property
    def _book(self) -> BookSnapshot | None:
        learner = self.coordinator.data.learners.get(self._learner_id)
        return learner.books.get(self._book_key) if learner else None

    @property
    def available(self) -> bool:
        """Mark sensors unavailable when the collection is absent."""
        return super().available and self._book is not None

    @property
    def native_value(self):
        """Read the current book metric."""
        return self.entity_description.value(book) if (book := self._book) else None

    @property
    def extra_state_attributes(self) -> dict | None:
        """Expose dated progress and forecasts for dashboard templates."""
        if not (book := self._book):
            return None
        if self.entity_description.key == "learned_share_today":
            today = book.today_progress
            days = []
            for day, activity in sorted(book.activity.items()):
                progress = activity.progress(book.daily_limit)
                days.append(
                    {
                        "date": day.isoformat(),
                        "target": progress.target,
                        "learned": progress.learned,
                        "percent": progress.percent,
                    }
                )
            return {
                "date": book.current_day.isoformat(),
                "target_cards": today.target if today is not None else None,
                "learned_cards": today.learned if today is not None else None,
                "days": days,
            }
        if self.entity_description.key != "forecast":
            return None
        return {
            "days": [
                {
                    "date": day.isoformat(),
                    "recommended": row.recommended,
                    "overdue": row.overdue,
                }
                for day, row in sorted(book.forecast.items())
            ]
        }


class WeeklySensor(Phase6Sensor):
    """A weekly learning result for one profile."""

    def __init__(
        self,
        coordinator: Phase6Coordinator,
        entry_id: str,
        learner_id: str,
        learner_name: str,
        description: SensorEntityDescription,
    ) -> None:
        super().__init__(coordinator, entry_id, learner_id, learner_name)
        self.entity_description = description
        self._attr_unique_id = f"{self._identity}/{description.key}"

    @property
    def _snapshot(self) -> FamilySnapshot:
        return self.coordinator.data

    @property
    def native_value(self) -> int | float | None:
        """Expose a value only when the corresponding data is complete."""
        key = self.entity_description.key
        learner = self._snapshot.learners.get(self._learner_id)
        if learner is None or not learner.weekly.complete:
            return None
        week = learner.weekly
        if key == "practice_days":
            return week.practice_days
        if key == "weekly_minutes":
            return round(week.seconds / 60, 2)
        return week.progress.percent

    @property
    def extra_state_attributes(self) -> dict | None:
        """Expose the evaluated date range and weekly learning breakdown."""
        learner = self._snapshot.learners.get(self._learner_id)
        if learner is None:
            return None
        week = learner.weekly
        return {
            "week_start": self._snapshot.week_start.isoformat(),
            "week_end": self._snapshot.week_end.isoformat(),
            "coverage_complete": week.complete,
            "family_coverage_complete": all(
                data.weekly.complete for data in self._snapshot.learners.values()
            ),
            "regular_cards": week.regular if week.complete else None,
            "test_cards": week.test if week.complete else None,
            "new_cards": week.new if week.complete else None,
            "target_cards": week.progress.target if week.complete else None,
            "credited_cards": week.progress.credited if week.complete else None,
        }
