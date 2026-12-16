# AirNexus Pill for Home Assistant

Local control of a split system through an AirNexus Pill. Home Assistant talks to the Pill
straight over the LAN (HTTP port 1880); no cloud account is needed.

## What you get

- A climate entity: off, heat, cool, dry, fan only, auto (heat/cool), set point 16 to 31 C in
  0.5 C steps, fan (auto, quiet, speed 1 to 4), vane (auto, positions 1 to 5, swing) and wide vane.
- Sensors: unit room temperature, outdoor temperature, compressor frequency, error code, and
  supply air, return air, coil and room probe temperatures when those probes are configured on the
  Pill. Clamp current (amps) when an amp clamp is configured. Power, energy and
  run time appear when the unit itself reports them.
- Binary sensors: fault, running, unit link.
- Optional room sensor: pick any Home Assistant temperature sensor and the Pill controls the
  split to that reading. Clear it and the Pill goes back to the control source it had before.

## Install

[![Open this repository in the Home Assistant Marketplace](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=airnexusio&repository=ha-airnexus-pill&category=integration)

1. Press the button above and confirm. It opens the AirNexus Pill page in your own Home Assistant
   (Settings, Marketplace). The first time, Home Assistant asks for the address of your Home
   Assistant and for a free GitHub account (you enter a short code on github.com). Then download it.
2. Restart Home Assistant.
3. The Pill is found on the network by itself (Settings, Devices and services, Discovered).
   Otherwise add the integration "AirNexus Pill" and enter the Pill's IP address.

By hand instead: copy `custom_components/airnexus_pill` into the `custom_components` folder of the
Home Assistant config directory, then do steps 2 and 3.

The Pill must be on the same network as Home Assistant. Give it a fixed address (DHCP
reservation) if mDNS does not cross your network.

## Room sensor

Settings, Devices and services, AirNexus Pill, Configure, then pick a temperature sensor. The
integration sets the Pill's control source to "controller" and sends the reading on every
change and every minute. The Pill ignores a reading older than 10 minutes, so if Home Assistant
stops, the split falls back to its own sensor.

## Notes

- Requires Home Assistant 2026.12 or later.
- Requests to the Pill go one at a time and close their connection, because the Pill serves only
  a few sockets, shared with the AirNexus app and cloud.
- A Pill that is a zone of an AirNexus controller is already driven by that controller; control it
  from one place only.
