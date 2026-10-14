# ha-intergas-xtend-local-ap

Monitor and manage Intergas Xtend in HomeAssistant using the Xtend's local AP

This is a Home Assistant custom integration, installed with HACS. It reads the status of an
Intergas Xtend through the Wi-Fi access point (AP) of the Xtend. The integration changes one setting
on the boiler: the **DHW tank** switch (installer parameter P046). It can also reset the active
notification. Everything else is read-only.

## Installation

### HACS (Recommended)

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=svdlinde42&repository=ha-intergas-xtend-local-ap&category=integration)

Alternatively:

1. Install [HACS](https://hacs.xyz) if not already installed
2. In HACS, open the menu (**⋮**) → **Custom repositories**
3. Add `https://github.com/svdlinde42/ha-intergas-xtend-local-ap` with type **Integration**
4. Search for "Intergas Xtend" in HACS and click **Download**
5. Restart Home Assistant
6. Add via **Settings** → **Devices & Services**

### Manual Installation

1. Copy `custom_components/intergas_xtend` to your `<config>/custom_components/` directory
2. Restart Home Assistant
3. Add via **Settings** → **Devices & Services**

## Configuration

1. Navigate to **Settings** → **Devices & Services**
2. Click **+ Add Integration**
3. Search for **"Intergas Xtend"**
4. Enter the IP address of the Xtend (default `10.20.30.1`), the poll interval and the settings
   poll interval, both in seconds

The integration does one request to the Xtend before it creates the entry. If that fails, check
the network (see below).

### Options

After setup, configure these options via the integration's **Configure** button:

| Option | Default | Description |
|--------|---------|-------------|
| Poll interval (seconds) | 10 | How often the status is read (5–60). Polling also keeps the access point awake. |
| Settings poll interval (seconds) | 60 | How often the installer settings are read (10–300). |

The settings are read together with a status poll, so during a backoff they are read less often
too. After every change from Home Assistant, the status and the settings are read again straight
away.

## Network

The Xtend only answers on its own Wi-Fi access point. The Home Assistant host must stay wired to
your LAN and must also be joined to the Xtend Wi-Fi network. The Xtend has the IP address
`10.20.30.1` on that network by default.

## Access point timeout

The access point of the Xtend switches itself off after about 15 minutes without requests.
Polling every few seconds keeps it alive. Once the AP is off, the integration cannot switch it
on again.

When the Xtend does not answer:

- The sensors become unavailable.
- From the 3rd failed poll the integration waits longer between polls: the wait doubles each
  time, up to at most 5 minutes. It also creates a repair issue in Home Assistant.
- One successful poll puts the interval back to the configured value and removes the issue.

How to recover:

1. Switch the access point on again on the Xtend.
2. Reconnect the Wi-Fi on the Home Assistant host if it did not reconnect by itself.
3. Press the **Poll now** button of the Xtend device (Dutch: **Nu pollen**).

## Entities

All entities belong to one device, **Intergas Xtend**. The device page links to the web page of
the Xtend and shows the firmware version. Names follow the labels of the Xtend summary page.
Field meanings, scale factors and units come from [docs/stats-mapping.md](docs/stats-mapping.md).

There are two buttons:

- **Poll now** (diagnostic). It is always available, also when the Xtend is unreachable.
- **Reset notification** (configuration). It resets the active notification code, for example
  `n095`, on the Xtend. It is only available while a notification is active. After the reset
  the status is read again straight away.

There is one switch, **DHW tank** (configuration). It turns the domestic hot water tank on or
off through installer parameter P046 (1 = on, 0 = off). It is unavailable when the settings
could not be read.

> **Warning:** the **DHW tank** switch changes the configuration of the boiler (installer
> parameter P046). To write it, the integration logs in on the Xtend with the default service
> code from the installer manual. The calls are described in
> [docs/params-api.md](docs/params-api.md).

There are 57 sensors: one for each of the 55 polled fields and 2 COP totals that the integration
calculates. A value of 32767 from the device means "not available" and shows as unknown.

| Sensor | Unit | Enabled by default |
| --- | --- | --- |
| Room temperature | °C | yes |
| Room target temperature | °C | yes |
| Outside temperature | °C | yes |
| CH water return | °C | yes |
| CH water supply | °C | yes |
| CH water setpoint | °C | yes |
| Aux 1 temperature | °C | yes |
| Aux 2 temperature | °C | yes |
| DHW actual | °C | yes |
| DHW setpoint | °C | yes |
| Heat pump power | W | yes |
| Boiler power | W | yes |
| Total thermal power | W | yes |
| Retrieved power | W | yes |
| COP | none | yes |
| CH water flow | L/min | yes |
| CH water pressure | bar | yes |
| DHW available | % | yes |
| DHW volume | L | yes (diagnostic) |
| Notification code | none | yes (diagnostic) |
| Lockout code | none | yes (diagnostic) |
| Boiler fault code | none | yes (diagnostic) |
| Firmware version | none | yes (diagnostic) |
| Operating mode | enum | yes |
| DHW state | enum | yes |
| Burner status (raw) | none | no (diagnostic) |
| Status flags (raw) | none | no (diagnostic) |
| System I/O (raw) | none | no (diagnostic) |
| Bivalent service flags (raw) | none | no (diagnostic) |
| Volume 6101 (raw) | L | no (diagnostic) |
| Raw 7774 | none | no (diagnostic) |
| Raw 77de | none | no (diagnostic) |
| CH heat pump energy used | kWh | yes |
| CH heat pump energy generated | kWh | yes |
| CH boiler energy generated | kWh | yes |
| DHW heat pump energy used | kWh | yes |
| DHW heat pump energy generated | kWh | yes |
| DHW boiler energy generated | kWh | yes |
| Compressor starts CH | none | yes (diagnostic) |
| Compressor starts DHW | none | yes (diagnostic) |
| Compressor runtime CH | h | yes (diagnostic) |
| Compressor runtime DHW | h | yes (diagnostic) |
| Uptime | h | yes (diagnostic) |
| Power cycles | none | yes (diagnostic) |
| Defrost cycles | none | yes (diagnostic) |
| Water pump hours | h | yes (diagnostic) |
| Crank heater hours | h | yes (diagnostic) |
| Base pan heater hours | h | yes (diagnostic) |
| Water pump starts | none | yes (diagnostic) |
| Crank heater starts | none | yes (diagnostic) |
| Base pan heater starts | none | yes (diagnostic) |
| Boiler starts | none | yes (diagnostic) |
| Boiler runtime CH | h | yes (diagnostic) |
| Boiler runtime DHW | h | yes (diagnostic) |
| Boiler flame loss | none | yes (diagnostic) |
| COP total CH | none | yes |
| COP total DHW | none | yes |

The raw sensors show the number from the device without any meaning. Their meaning is not known
yet. You can enable them in the entity registry.

The states of **Operating mode** and **DHW state** are translated in English and Dutch. The
translations are our own; the codes come from the owner's mapping
([docs/operating-modes.json](docs/operating-modes.json)).

The energy totals are whole kWh since commissioning and can be used in the Home Assistant
Energy dashboard. **COP total CH** and **COP total DHW** are energy generated divided by energy used,
the same as on the statistics page of the Xtend.

There are 7 binary sensors. Each one reads one status bit of a polled field
([docs/xtend-enums.json](docs/xtend-enums.json)).

| Binary sensor | Device class | Enabled by default |
| --- | --- | --- |
| Compressor running | running | yes |
| CH pump | running | yes |
| DHW pump | running | yes |
| Silent mode | none | yes |
| Heat demand heat pump | heat | yes |
| Heat demand boiler | heat | yes |
| Defrost active | none | yes |

### Notification and lockout codes

The **Notification code** (for example `n095`) and **Lockout code** (for example `F037`) sensors
show the code as the display of the Xtend shows it. The sensor is unknown when there is no code.
Each sensor has two attributes:

- `description`: the description of the code.
- `cause_solution`: a list with the possible causes and solutions.

Both attributes are in Dutch, quoted word for word from the Intergas installation manual
(document 88104401, chapter 12.1 and 12.2). Home Assistant cannot translate attribute values.
The full list is in [docs/fault-codes.md](docs/fault-codes.md). A code that is not in the manual
shows `description: null`.

The **Boiler fault code** sensor shows the own fault code of the CH boiler (OpenTherm). The
manual of the Xtend does not cover it, so it has no attributes.

## Notes

- The unique ID of the entry is the host. The status data has no serial number or MAC address.
  If you change the IP address of the Xtend, Home Assistant creates a new entry.
- The minimum Home Assistant version is 2025.11.0, the first release that runs on Python 3.14.
