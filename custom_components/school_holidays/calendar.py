"""Calendar with all known school holidays of the region."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import logic
from .coordinator import SchoolHolidaysConfigEntry, SchoolHolidaysCoordinator
from .entity import SchoolHolidaysEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SchoolHolidaysConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the calendar."""
    async_add_entities([SchoolHolidaysCalendar(entry.runtime_data)])


class SchoolHolidaysCalendar(SchoolHolidaysEntity, CalendarEntity):
    """Read-only calendar; one all-day event per break."""

    _attr_translation_key = "holidays"

    def __init__(self, coordinator: SchoolHolidaysCoordinator) -> None:
        super().__init__(coordinator, "calendar")

    def _event(self, period: logic.Period) -> CalendarEvent:
        return CalendarEvent(
            start=period.start,
            # The end of an all-day event is exclusive in Home Assistant.
            end=period.end + timedelta(days=1),
            summary=period.name or self.coordinator.region_name,
        )

    @property
    def event(self) -> CalendarEvent | None:
        """The current or next break."""
        period = logic.current_or_next(dt_util.now().date(), self.coordinator.periods)
        return self._event(period) if period else None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        """All breaks overlapping the requested range."""
        return [
            self._event(p)
            for p in self.coordinator.periods
            if dt_util.start_of_local_day(p.start) < end_date
            and dt_util.start_of_local_day(p.end + timedelta(days=1)) > start_date
        ]
