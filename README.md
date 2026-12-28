# Alerts from the US National Weather Service  (nws_alerts)

## BREAKING CHANGES IN V5.0

This is a pretty much complete rewrite of the integration to better organize the data for the alerts. All of the data provided by the older versions is still included but it's laid out very differently and as such none of the associated automations package or dashboard examples will continue to function as there currently are.

There are newly updated code examples in this repo "packages" and "lovelace" folders. I have done extensive testing to ensure that the new updated package examples work as desired but of course I couldn't test every situation.

For further support and actual attribute examples please go to the "official" integration thread on the HA forum. The information about the update starts at post #545:

https://community.home-assistant.io/t/severe-weather-alerts-from-the-us-national-weather-service/71853/545

<s><b>Use at your own risk!</b></s>

That was probably overly fatalistic. I just wanted people to understand that there could be unforseen bugs in the integration or more likely the code examples and to be aware of that.

## Description:

An updated version of the nws_alerts custom integration for Home Assistant originally found at github.com/eracknaphobia/nws_custom_component

This integration retrieves updated weather alerts every minute from the US NWS API (by default but it can be changed in the config options).

You can configure the integration to use your NWS Zone, your precise location via GPS coordinates or you can get dynamic location alerts by configuring the integration to use a device_tracker entity from HA as long as that device tracker provides GPS coordinates.

The integration presents the number of currently active alerts as the state of the sensor and lists many alert details as a list in the attributes of the sensor.

The sensor that is created is used in my ["NWS Alerts" package](https://github.com/finity69x2/nws_alerts/tree/a31ed70c568f942bb09306ee3580d25ba9811d5a/packages). Use the package appropriate for your version.

You can also display the generated alerts in your frontend. For example usage see [here](https://github.com/finity69x2/nws_alerts/blob/a31ed70c568f942bb09306ee3580d25ba9811d5a/lovelace/alerts_tab.yaml)

## Installation:

<b>Manually:</b>

Clone the Repository and copy the "nws_alerts" directory to your "custom_components" directory in your config directory

```<config directory>/custom_components/nws_alerts/...```
  
<b>HACS:</b>

open the HACS section of Home Assistant.

Click the "+ Explore & Download Repositories" button in the bottom right corner.

In the window that opens search for "NWS Alerts".

In the window that opens when you select it click on "Install This Repository in HACS"

After installing the integration you can then configure it using the instructions in the following section.
  
## Configuration:

<b>NOTE: As of HA versoin 2024.5.x the yaml configuration option is broken. I don't know if it will ever be fixed so the only viable config option is via the UI</b>

<b>You can configure the integration via the "Configuration->Integrations" section of the Home Assistant UI:</b>

Click on "+ Add Integration" buuton in the bottom right corner.

Search for "NWS Alerts" in the list of integrations and follow the UI prompts to configure the sensor.

You can find your Zone or County ID by going to https://alerts.weather.gov/, click on "Land areas with zones", scroll down to your state, then click on either "public zones" or "county zones". Then scroll to find your location (county) from the list(s). The desired zone or county code (depending on which link you used) will be listed above the location

There are a few configuration method options to select from. 

Please see the following link to help you decide which option to use:

https://github.com/finity69x2/nws_alerts/blob/master/lookup_options.md

If you select the "Using a device tracker" option under the "GPS Location" option then HA will use the GPS coordinates provided by that tracker to query for alerts so you should follow the same recommendations for using GPS coordinates when using that option.

After you restart Home Assistant then you should have a new sensor (by default) called "sensor.nws_alerts" in your system.

## Announcing new alerts

The integration fires a `nws_alerts_new_alert` event the first time it sees each alert. Trigger TTS and notifications from this event instead of watching the sensor's `Alerts` attribute for changes.

- It fires once per alert ID. The NWS API sometimes leaves an alert out of one response and returns it in the next; that does not fire the event again.
- Each update to an alert has its own ID, so an update fires the event again. Its `Type` is `Update` (or `Cancel`).
- Seen IDs are kept in Home Assistant's `.storage` folder, so restarting Home Assistant does not announce active alerts again. Each ID is forgotten 24 hours after its alert ends.
- Automations only start listening once Home Assistant has finished starting, so alerts first seen during startup are announced at the first update after that (one update interval later).
- If the API call fails (an HTTP error, a timeout or a malformed response), the sensor keeps the last alerts it received instead of reporting zero. It drops any of them whose end time has passed.

The event data holds every field of the alert (as in the sensor's `Alerts` attribute), plus `entry_id` and `name` to tell configured locations apart:

```yaml
triggers:
  - trigger: event
    event_type: nws_alerts_new_alert
    event_data:
      name: NWS Alerts
actions:
  - action: tts.speak
    target:
      entity_id: tts.piper
    data:
      media_player_entity_id: media_player.kitchen
      message: "{{ trigger.event.data.SpokenText }}"
```

### Text for speech

Each alert has two fields cleaned up for text-to-speech:

- `SpokenHeadline`: the event, whether it was issued, updated or cancelled, and the headline, e.g. `Wind Advisory issued. WIND ADVISORY IN EFFECT UNTIL 6 PM.`
- `SpokenText`: `SpokenHeadline` followed by the description and instruction.

Both read `...` as a sentence break, drop `*` bullets, time zone abbreviations, state codes after place names, and web addresses beyond the domain name, spell out `mph`, `kt`, `ft` and `"` (inches), read measurement ranges such as `1-3"` as `1 to 3 inches`, and read times such as `247 PM` as `2:47 PM` and `700 PM` as `7 PM`. Use `SpokenHeadline` for alerts whose full text is too long to read out.

## Testing

If there are currently no active alerts for your location but you want to do testing you can use any manually configured location ID that has an active alert.

To find those locations go to: https://api.weather.gov/alerts/active/count you will see a list of all areas with active alerts and how many alerts are active for each area.

You can use the given code(s) in your config to get the alerts for the selected zones in the integration.
