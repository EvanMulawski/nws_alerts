"""Tests for the alerts coordinator."""

from datetime import timedelta
import json

from aioresponses import CallbackResult
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)

from custom_components.nws_alerts.const import COORDINATOR, DOMAIN, EVENT_NEW_ALERT
from custom_components.nws_alerts.coordinator import seen_storage_key
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import CoreState
from homeassistant.util import dt as dt_util
from tests.conftest import ZONE_URL, load_fixture
from tests.const import CONFIG_DATA

pytestmark = pytest.mark.asyncio

NWS_SENSOR = "sensor.nws_alerts_alerts"
HEAT_ID = "7681487b-41c6-0308-1a00-3cade72982c1"
AIR_QUALITY_ID = "cbc5f830-921d-10c7-b447-e9bc1b744965"
# Both fixture alerts are active at this time.
WHILE_ACTIVE = "2024-07-18T20:00:00+00:00"
# Both fixture alerts have ended by this time.
AFTER_END = "2024-07-22T00:00:00+00:00"


class FakeApi:
    """Zone endpoint whose status and body a test can change between calls."""

    def __init__(self, mock_aioclient) -> None:
        """Serve the fixture until a test changes it."""
        self.status = 200
        self.body = load_fixture("api.json")
        mock_aioclient.get(ZONE_URL, callback=self._respond, repeat=True)

    def _respond(self, url, **kwargs) -> CallbackResult:
        return CallbackResult(status=self.status, body=self.body)


@pytest.fixture(name="api")
def api_fixture(mock_aioclient) -> FakeApi:
    """Return a controllable zone endpoint."""
    return FakeApi(mock_aioclient)


def _only_first_alert() -> str:
    data = json.loads(load_fixture("api.json"))
    data["features"] = data["features"][:1]
    return json.dumps(data)


async def _setup(hass) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, title="NWS Alerts", data=CONFIG_DATA)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _refresh(hass, entry) -> None:
    await hass.data[DOMAIN][entry.entry_id][COORDINATOR].async_refresh()
    await hass.async_block_till_done()


async def _flush_store(hass, freezer) -> None:
    freezer.tick(timedelta(seconds=30))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


@pytest.mark.parametrize("status", [500, 503])
async def test_api_error_keeps_previous_alerts(hass, api, freezer, caplog, status):
    """A failed call keeps the last alerts instead of reporting none."""
    freezer.move_to(WHILE_ACTIVE)
    entry = await _setup(hass)
    assert hass.states.get(NWS_SENSOR).state == "2"

    api.status, api.body = status, "busy"
    await _refresh(hass, entry)

    state = hass.states.get(NWS_SENSOR)
    assert state.state == "2"
    assert [alert["ID"] for alert in state.attributes["Alerts"]] == [HEAT_ID, AIR_QUALITY_ID]
    assert f"NWS API returned HTTP {status}" in caplog.text


async def test_bad_response_keeps_previous_alerts(hass, api, freezer):
    """A response without an alert list is treated as a failure."""
    freezer.move_to(WHILE_ACTIVE)
    entry = await _setup(hass)

    api.body = json.dumps({"title": "Unexpected Problem"})
    await _refresh(hass, entry)

    assert hass.states.get(NWS_SENSOR).state == "2"


async def test_api_error_drops_ended_alerts(hass, api, freezer):
    """Kept alerts are dropped once their end time passes."""
    freezer.move_to(WHILE_ACTIVE)
    entry = await _setup(hass)

    api.status, api.body = 503, "busy"
    freezer.move_to(AFTER_END)
    await _refresh(hass, entry)

    state = hass.states.get(NWS_SENSOR)
    assert state.state == "0"
    assert state.attributes["Alerts"] == []


async def test_first_fetch_error_is_unavailable(hass, api):
    """With no previous alerts to keep, a failed call makes the sensor unavailable."""
    api.status, api.body = 503, "busy"
    await _setup(hass)

    assert hass.states.get(NWS_SENSOR).state == STATE_UNAVAILABLE


async def test_new_alert_event_fires_once(hass, api, freezer):
    """An alert that drops out of the feed and returns is not announced again."""
    freezer.move_to(WHILE_ACTIVE)
    events = async_capture_events(hass, EVENT_NEW_ALERT)
    entry = await _setup(hass)

    assert [event.data["ID"] for event in events] == [HEAT_ID, AIR_QUALITY_ID]
    assert events[0].data["entry_id"] == entry.entry_id
    assert events[0].data["name"] == "NWS Alerts"
    assert events[0].data["Event"] == "Excessive Heat Warning"
    assert events[0].data["SpokenText"].startswith("Excessive Heat Warning updated.")

    api.body = _only_first_alert()
    await _refresh(hass, entry)
    assert hass.states.get(NWS_SENSOR).state == "1"
    api.body = load_fixture("api.json")
    await _refresh(hass, entry)
    assert hass.states.get(NWS_SENSOR).state == "2"

    assert len(events) == 2


async def test_no_events_until_started(hass, api, freezer, hass_storage):
    """Alerts seen while Home Assistant starts are announced after it has started."""
    freezer.move_to(WHILE_ACTIVE)
    hass.set_state(CoreState.not_running)
    events = async_capture_events(hass, EVENT_NEW_ALERT)
    entry = await _setup(hass)
    await _flush_store(hass, freezer)

    assert hass.states.get(NWS_SENSOR).state == "2"
    assert events == []
    assert seen_storage_key(entry.entry_id) not in hass_storage

    hass.set_state(CoreState.running)
    await _refresh(hass, entry)

    assert [event.data["ID"] for event in events] == [HEAT_ID, AIR_QUALITY_ID]


async def test_seen_alerts_survive_restart(hass, mock_api, freezer, hass_storage):
    """Alerts announced before a restart are not announced again."""
    freezer.move_to(WHILE_ACTIVE)
    entry = MockConfigEntry(domain=DOMAIN, title="NWS Alerts", data=CONFIG_DATA)
    hass_storage[seen_storage_key(entry.entry_id)] = {
        "version": 1,
        "minor_version": 1,
        "key": seen_storage_key(entry.entry_id),
        "data": {HEAT_ID: "2024-07-21T03:00:00+00:00"},
    }
    events = async_capture_events(hass, EVENT_NEW_ALERT)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert [event.data["ID"] for event in events] == [AIR_QUALITY_ID]


async def test_seen_alerts_saved_and_pruned(hass, mock_api, freezer, hass_storage):
    """Announced IDs are saved, and old IDs no longer in the feed are forgotten."""
    freezer.move_to(WHILE_ACTIVE)
    entry = MockConfigEntry(domain=DOMAIN, title="NWS Alerts", data=CONFIG_DATA)
    key = seen_storage_key(entry.entry_id)
    hass_storage[key] = {
        "version": 1,
        "minor_version": 1,
        "key": key,
        "data": {
            "ended-long-ago": "2024-07-10T00:00:00+00:00",
            "ended-recently": "2024-07-18T12:00:00+00:00",
        },
    }
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await _flush_store(hass, freezer)

    assert set(hass_storage[key]["data"]) == {"ended-recently", HEAT_ID, AIR_QUALITY_ID}
    assert hass_storage[key]["data"][HEAT_ID] == "2024-07-21T03:00:00+00:00"


async def test_remove_entry_deletes_seen_alerts(hass, mock_api, freezer, hass_storage):
    """Removing the entry deletes its stored alert IDs."""
    freezer.move_to(WHILE_ACTIVE)
    entry = await _setup(hass)
    await _flush_store(hass, freezer)
    key = seen_storage_key(entry.entry_id)
    assert key in hass_storage

    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()

    assert key not in hass_storage
