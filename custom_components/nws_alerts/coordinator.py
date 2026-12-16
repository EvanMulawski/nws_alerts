"""Coordinator for nws_alerts."""

from asyncio import timeout
from datetime import datetime, timedelta
import hashlib
import logging
from typing import Any
import uuid

import aiohttp

from homeassistant.const import CONF_NAME
from homeassistant.core import CoreState
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    API_ENDPOINT,
    CONF_GPS_LOC,
    CONF_INTERVAL,
    CONF_TIMEOUT,
    CONF_TRACKER,
    CONF_ZONE_ID,
    DOMAIN,
    EVENT_NEW_ALERT,
    SEEN_RETENTION,
    STORAGE_VERSION,
    USER_AGENT,
)
from .speech import spoken_headline, spoken_text

_LOGGER = logging.getLogger(__name__)

SAVE_DELAY = 10  # seconds


def seen_storage_key(entry_id: str) -> str:
    """Return the storage key for an entry's announced alert IDs."""
    return f"{DOMAIN}.{entry_id}.seen_alerts"


class AlertsApiError(Exception):
    """The NWS API did not return a usable alert list."""


class AlertsDataUpdateCoordinator(DataUpdateCoordinator):
    """Class to manage fetching NWS Alert data."""

    def __init__(self, hass, config):
        """Initialize."""
        self.interval = timedelta(minutes=config.data.get(CONF_INTERVAL))
        self.name = config.data.get(CONF_NAME)
        self.timeout = config.data.get(CONF_TIMEOUT)
        self._config = config
        self.hass = hass
        # Alert ID -> ISO end time, for alerts already announced with EVENT_NEW_ALERT.
        self._store: Store[dict[str, str]] = Store(
            hass, STORAGE_VERSION, seen_storage_key(config.entry_id)
        )
        self._seen: dict[str, str] = {}

        _LOGGER.debug("Data will be update every %s", self.interval)

        super().__init__(
            hass,
            _LOGGER,
            config_entry=config,
            name=self.name,
            update_interval=self.interval,
        )

    async def async_load_seen(self) -> None:
        """Load the IDs of alerts already announced, so a restart does not announce them again."""
        stored = await self._store.async_load()
        self._seen = stored if isinstance(stored, dict) else {}

    async def _async_update_data(self):
        """Fetch data, keeping the last good alerts if the API call fails.

        A failed call must not look like "no alerts": the next good call would
        then make every alert look new.
        """
        coords = None
        if CONF_TRACKER in self._config.data:
            coords = await self._get_tracker_gps()
        try:
            async with timeout(self.timeout):
                data = await self.update_alerts(coords)
        except Exception as error:
            if self.data is None:
                raise UpdateFailed(error) from error
            _LOGGER.warning("Error fetching NWS Alerts data: %s. Keeping previous alerts.", error)
            return self._without_ended(self.data)
        self._announce_new(data["alerts"])
        _LOGGER.debug("Data: %s", data)
        return data

    @staticmethod
    def _end_time(alert: dict[str, Any]) -> datetime | None:
        """Return the later of an alert's end and expiry times, if any."""
        times = [
            parsed
            for value in (alert.get("Ends"), alert.get("Expires"))
            if value and (parsed := dt_util.parse_datetime(value)) is not None
        ]
        return max(times) if times else None

    def _without_ended(self, data: dict[str, Any]) -> dict[str, Any]:
        """Return the previous data without alerts whose end time has passed."""
        now = dt_util.utcnow()
        alerts = [
            alert for alert in data["alerts"] if (end := self._end_time(alert)) is None or end > now
        ]
        return {**data, "state": len(alerts), "alerts": alerts}

    def _announce_new(self, alerts: list[dict[str, Any]]) -> None:
        """Fire an event for each alert ID not seen before and remember it."""
        if self.hass.state is not CoreState.running:
            # Automations attach their triggers only once Home Assistant has started, so an
            # event fired now would be lost. Leave these alerts unseen; the first update
            # after startup announces them.
            return
        now = dt_util.utcnow()
        changed = False
        for alert in alerts:
            alert_id = alert["ID"]
            if alert_id not in self._seen:
                self.hass.bus.async_fire(
                    EVENT_NEW_ALERT,
                    {"entry_id": self._config.entry_id, "name": self.name, **alert},
                )
            end = dt_util.as_utc(self._end_time(alert) or now).isoformat()
            if self._seen.get(alert_id) != end:
                self._seen[alert_id] = end
                changed = True

        # Forget alerts that left the feed and ended more than SEEN_RETENTION ago.
        current = {alert["ID"] for alert in alerts}
        cutoff = now - timedelta(hours=SEEN_RETENTION)
        for alert_id, end in list(self._seen.items()):
            ended = dt_util.parse_datetime(end) if isinstance(end, str) else None
            if alert_id not in current and (ended is None or ended < cutoff):
                del self._seen[alert_id]
                changed = True

        if changed:
            self._store.async_delay_save(lambda: self._seen, SAVE_DELAY)

    async def _get_tracker_gps(self):
        """Return device tracker GPS data."""
        tracker = self._config.data.get(CONF_TRACKER)
        entity = self.hass.states.get(tracker)
        if entity and "source_type" in entity.attributes:
            # Check that latitude and longitude actually exist
            if "latitude" in entity.attributes and "longitude" in entity.attributes:
                return f"{entity.attributes['latitude']},{entity.attributes['longitude']}"
            _LOGGER.warning("Tracker %s found but missing latitude/longitude attributes", tracker)
        return None

    async def update_alerts(self, coords) -> dict:
        """Fetch new state data for the sensor.

        This is the only method that should fetch new data for Home Assistant.
        """

        return await self.async_get_state(coords)

    async def async_get_state(self, coords) -> dict:
        """Query API for status."""

        zone_id = ""
        gps_loc = ""
        values = {"state": 0, "alerts": [], "last_updated": datetime.now().isoformat()}

        if CONF_ZONE_ID in self._config.data:
            zone_id = self._config.data[CONF_ZONE_ID]
            _LOGGER.debug("Fetching alerts for zone: %s", zone_id)
            # Directly fetch alerts for zone_id, don't rely on count endpoint
            values = await self.async_get_alerts(zone_id=zone_id)
        elif CONF_GPS_LOC in self._config.data or CONF_TRACKER in self._config.data:
            if coords is not None:
                gps_loc = coords
            elif CONF_GPS_LOC in self._config.data:
                gps_loc = self._config.data[CONF_GPS_LOC].replace(" ", "")
            else:
                raise AlertsApiError("Tracker configured but no GPS coordinates available")

            _LOGGER.debug("Fetching alerts for GPS location: %s", gps_loc)
            values = await self.async_get_alerts(gps_loc=gps_loc)

        return values

    async def async_get_alerts(self, zone_id: str = "", gps_loc: str = "") -> dict:
        """Query API for Alerts."""

        url = ""
        alerts: dict[str, Any] = {
            "state": 0,
            "alerts": [],
            "last_updated": datetime.now().isoformat(),
        }
        headers = {"User-Agent": USER_AGENT, "Accept": "application/geo+json"}
        data = None

        if zone_id != "":
            url = f"{API_ENDPOINT}/alerts/active?zone={zone_id}"
            _LOGGER.debug("getting alert for %s from %s", zone_id, url)
        elif gps_loc != "":
            url = f"{API_ENDPOINT}/alerts/active?point={gps_loc}"
            _LOGGER.debug("getting alert for %s from %s", gps_loc, url)

        async with aiohttp.ClientSession() as session, session.get(url, headers=headers) as r:
            if r.status != 200:
                body = await r.text()
                raise AlertsApiError(f"NWS API returned HTTP {r.status}: {body[:200]}")
            data = await r.json(content_type=None)

        if not isinstance(data, dict) or not isinstance(data.get("features"), list):
            raise AlertsApiError("NWS API response has no alert list")

        features = data["features"]
        alert_list: list[Any] = []
        for alert in features:
            try:
                tmp_dict: dict[str, Any] = {}

                # Ignore expired events
                if "Past" in alert["properties"]["urgency"]:
                    continue

                # Generate stable Alert ID
                alert_id = await self.generate_id(alert["id"])

                tmp_dict["Event"] = alert["properties"]["event"]
                tmp_dict["ID"] = alert_id
                tmp_dict["URL"] = alert["id"]

                if "NWSheadline" in alert["properties"]["parameters"]:
                    tmp_dict["Headline"] = alert["properties"]["parameters"]["NWSheadline"][0]
                else:
                    tmp_dict["Headline"] = alert["properties"]["headline"]

                # Valid Time Event Coding (https://www.weather.gov/bmx/vtec)
                if "VTEC" in alert["properties"]["parameters"]:
                    tmp_dict["VTEC"] = alert["properties"]["parameters"]["VTEC"][0]

                tmp_dict["Type"] = alert["properties"]["messageType"]
                tmp_dict["Status"] = alert["properties"]["status"]
                tmp_dict["Severity"] = alert["properties"]["severity"]
                tmp_dict["Certainty"] = alert["properties"]["certainty"]
                tmp_dict["Urgency"] = alert["properties"]["urgency"]
                tmp_dict["Sent"] = alert["properties"]["sent"]
                tmp_dict["Onset"] = alert["properties"]["onset"]
                tmp_dict["Expires"] = alert["properties"]["expires"]
                tmp_dict["Ends"] = alert["properties"]["ends"]
                tmp_dict["Description"] = alert["properties"]["description"]
                tmp_dict["Instruction"] = alert["properties"]["instruction"]

                # eventCode.SAME and eventCode.NationalWeatherService are always included
                # code list: https://vlab.noaa.gov/web/nws-common-alerting-protocol/cap-documentation#_eventcode_inclusion-16
                tmp_dict["SAMEEventCode"] = alert["properties"]["eventCode"]["SAME"][0]
                tmp_dict["NWSEventCode"] = alert["properties"]["eventCode"][
                    "NationalWeatherService"
                ][0]

                tmp_dict["SpokenHeadline"] = spoken_headline(tmp_dict)
                tmp_dict["SpokenText"] = spoken_text(tmp_dict)

                alert_list.append(tmp_dict)
            except (KeyError, TypeError) as error:
                _LOGGER.warning("Error parsing alert data: %s. Skipping this alert.", error)
                continue

        alerts["state"] = len(alert_list)
        alerts["alerts"] = alert_list
        alerts["last_updated"] = datetime.now().isoformat()

        return alerts

    async def generate_id(self, val: str) -> str:
        """Generate a unique ID for alerts."""
        hex_string = hashlib.md5(val.encode("UTF-8")).hexdigest()
        return str(uuid.UUID(hex=hex_string))
