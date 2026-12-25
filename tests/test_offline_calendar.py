"""Restart during an API outage, empty answers, calendar and countdown."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from unittest.mock import patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
import pytest

from custom_components.school_holidays import api
from custom_components.school_holidays.const import CONF_SUBDIVISION, DOMAIN
from custom_components.school_holidays.coordinator import stale_issue_id

from .test_init import API, _eid, _period, _setup

RAW = [
    _period(date(2026, 9, 1), date(2026, 9, 4), "Past break"),
    _period(date(2026, 10, 12), date(2026, 10, 16), "Autumn break"),
    _period(date(2026, 12, 23), date(2027, 1, 9), "Christmas break"),
]


@pytest.fixture(autouse=True)
def noon(hass, freezer) -> None:
    """2026-10-14, 12:00 local time: in the middle of the autumn break."""
    freezer.move_to(
        dt_util.as_utc(datetime(2026, 10, 14, 12, 0, tzinfo=dt_util.get_default_time_zone()))
    )


async def _restart_offline(hass, entry) -> None:
    assert await hass.config_entries.async_unload(entry.entry_id)
    with patch(API, side_effect=api.OpenHolidaysError("down")):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


async def test_restart_while_api_is_down(hass, config_entry, freezer) -> None:
    await _setup(hass, config_entry, RAW)
    before = config_entry.runtime_data.last_successful_update
    freezer.tick(timedelta(days=1))
    await _restart_offline(hass, config_entry)
    assert config_entry.state is ConfigEntryState.LOADED
    today = hass.states.get(_eid(hass, config_entry, "binary_sensor", "today"))
    assert (today.state, today.attributes["holiday_name"]) == ("on", "Autumn break")
    assert config_entry.runtime_data.last_successful_update == before

    # The age of the data survives the restart as well.
    freezer.tick(timedelta(days=8))
    await _restart_offline(hass, config_entry)
    assert ir.async_get(hass).async_get_issue(DOMAIN, stale_issue_id(config_entry.entry_id))


async def test_outdated_or_foreign_dates_are_not_restored(hass, config_entry, freezer) -> None:
    await _setup(hass, config_entry, RAW)
    hass.config_entries.async_update_entry(
        config_entry, data={**config_entry.data, CONF_SUBDIVISION: "DE-BY"}
    )
    await hass.async_block_till_done()
    await _restart_offline(hass, config_entry)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_dates_in_the_past_are_not_restored(hass, config_entry, freezer) -> None:
    await _setup(hass, config_entry, RAW)
    freezer.tick(timedelta(days=200))
    await _restart_offline(hass, config_entry)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


@pytest.mark.parametrize("answer", [[], RAW[:1]])
async def test_empty_answer_keeps_dates(hass, config_entry, answer) -> None:
    await _setup(hass, config_entry, RAW)
    coordinator = config_entry.runtime_data
    before = coordinator.last_successful_update
    with patch(API, return_value=answer):
        await coordinator.async_refresh()
    assert coordinator.data["today"] is True
    assert coordinator.last_successful_update == before


async def test_stored_dates_are_deleted_with_the_entry(hass, config_entry, hass_storage) -> None:
    await _setup(hass, config_entry, RAW)
    key = f"{DOMAIN}.{config_entry.entry_id}"
    assert key in hass_storage
    await hass.config_entries.async_remove(config_entry.entry_id)
    assert key not in hass_storage


async def _events(hass, entity_id: str, start: str, end: str) -> list[dict]:
    response = await hass.services.async_call(
        "calendar",
        "get_events",
        {"entity_id": entity_id, "start_date_time": start, "end_date_time": end},
        blocking=True,
        return_response=True,
    )
    return response[entity_id]["events"]


async def test_calendar(hass, config_entry) -> None:
    await _setup(hass, config_entry, RAW)
    eid = _eid(hass, config_entry, "calendar", "calendar")
    assert eid == "calendar.hesse_school_holidays"
    state = hass.states.get(eid)
    assert state.state == "on"
    assert state.attributes["message"] == "Autumn break"
    assert state.attributes["all_day"] is True

    events = await _events(hass, eid, "2026-09-01 00:00:00", "2026-12-24 00:00:00")
    assert [(e["summary"], e["start"], e["end"]) for e in events] == [
        ("Past break", "2026-09-01", "2026-09-05"),
        ("Autumn break", "2026-10-12", "2026-10-17"),
        ("Christmas break", "2026-12-23", "2027-01-10"),
    ]
    # The last day belongs to the break, the day after does not.
    assert len(await _events(hass, eid, "2026-10-16 12:00:00", "2026-10-18 00:00:00")) == 1
    assert await _events(hass, eid, "2026-10-17 00:00:00", "2026-10-18 00:00:00") == []


async def test_days_until(hass, config_entry, freezer) -> None:
    await _setup(hass, config_entry, RAW)
    eid = _eid(hass, config_entry, "sensor", "days_until")
    state = hass.states.get(eid)
    assert (state.state, state.attributes["unit_of_measurement"]) == ("0", "d")
    freezer.tick(timedelta(days=7))
    config_entry.runtime_data._handle_midnight(dt_util.now())
    await hass.async_block_till_done()
    assert hass.states.get(eid).state == "63"
