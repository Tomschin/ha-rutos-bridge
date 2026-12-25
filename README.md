# RutOS Bridge for Home Assistant

**RutOS Bridge** brings Teltonika routers running **RutOS 7.06 or newer**
(RUT, RUTX, RUTC, RUTM, TRB, …) into Home Assistant. It talks to the router's official **Web API**
(`https://<router>/api`), so no Modbus, SSH, scripts or MQTT setup is needed.

> Not the built-in **Teltonika** integration: see
> [the difference](#the-built-in-teltonika-integration).

> **Beta.** Developed and used daily on a RUTC50 (RutOS 7.26.4) in a van.
> Features marked *not tested* are built from the router's API but have not
> run on a real router yet. Feedback is welcome, see
> [Troubleshooting](#troubleshooting--contributing-data).

## Features

Entities are only created for what your router actually reports, so a model
without GPS simply gets no tracker. They appear as soon as the router delivers
them (e.g. once the modem has started, or after the first speed test); a value
that is missing for the moment shows *unknown*.

| Platform | Entities |
|---|---|
| `update` | **Firmware**: asks the router regularly (every 6 hours) whether Teltonika's FOTA server offers new firmware and installs updates (keeps settings) with progress. Offers the *stable* channel by default; *latest* can be chosen on the Firmware device |
| `update` | **Modem firmware**: shows when Teltonika offers a newer modem firmware (the router does not say which version) and installs it like *System → Firmware* in the router. The router downloads it over its mobile connection and has no mobile connection during the update, so remote access through it drops; the update goes on, and a notification tells you how it ended. Do not restart or unplug the router meanwhile |
| `update` | **Packages**: one per installed RutOS package, shows available updates and installs them like *Upgrade* in *System → Package Manager* (installing: not tested yet) |
| `device_tracker` | **Location** from the built-in GNSS receiver |
| `sensor` | Router: last boot, last poll, WAN IP, WAN IPv6, WAN interface, WAN type, mobile data today / this month, devices on the Wi-Fi; GPS: speed, altitude, course, satellites; Tailscale: status, devices online, IP address, version, warnings; further values of the router (system usage, ports, ...) |
| `sensor` (per modem) | Operator, network type, band, RSSI, RSRP, RSRQ, SINR, signal quality, modem temperature, modem/SIM state, network registration, active SIM, cell ID, ICCID, IMEI |
| `binary_sensor` | WAN connected, GPS fix, inputs, running services, firmware notifications; per modem: roaming, mobile data |
| `button` | Reboot router, poll now, start speed test; per modem: restart mobile connection, switch SIM, restart modem |
| `switch` | Feature *Internet*: one switch per internet connection (SIM, cable, Wi-Fi) |
| `switch` | Feature *I/O*: one switch per digital output, named as in the router (needs **write** *Services → Input/Output*) |
| `switch` | Automatic SIM switching per SIM, FOTA on/off, home location follows the router |
| `select` | Which internet connection is used first, default SIM, firmware channel (*stable* / *latest*) |

Each feature has its own device: *Firmware*, *Mobile*, *Internet*, *Local
network*, *VPN and remote access*, *GPS*, *I/O*, *Service status*, *Wi-Fi
devices* and *Wired devices*. System values (reboot, uptime, RAM, ...) stay on
the router device. Routers with two modems (e.g. RUTX50 dual-modem variants,
RUTM) get one device per modem for the modem values.

## The built-in "Teltonika" integration

Home Assistant (2026.3 and newer) comes with an integration called
**Teltonika**. This one is called **RutOS Bridge** and is independent of it.

| | Teltonika (built in) | RutOS Bridge (this one) |
|---|---|---|
| Modem values (signal, operator, network type, temperature) | yes | yes |
| Everything else listed under [Features](#features) (updates, GPS, internet connections, presence, buttons and switches, ...) | no | yes |
| Installation | part of Home Assistant | Marketplace / HACS |
| Finds routers by itself | yes | no, you add the router |

* **Which one?** If the modem values are all you need, the built-in one is
  enough. You do not need both; they can run side by side, but then the router
  is read twice and the modem values exist twice.
* **"Discovered: Teltonika"** on the integrations page comes from the built-in
  integration, also when your router is already set up here. It can show up again
  after the router got a new name or IP address. Choose *Ignore*; this
  integration is not affected.

## Installation

Requires Home Assistant 2026.11 or newer.

### Marketplace / HACS (custom repository)
1. Add `https://github.com/Tomschin/ha-rutos-bridge` as a custom repository, category *Integration*:
   *Settings → Marketplace → Add from link*.
2. Install **RutOS Bridge**, restart Home Assistant.
3. *Settings → Devices & services → Add integration → RutOS Bridge*.

### Manual
Copy `custom_components/rutos_bridge` into your `config/custom_components/` and restart.

## Choosing features

When you add the router, you get a checklist of the features it offers, by
group, each with a short note on what it brings. Nothing is ticked: you only get what you
choose. On the integration page the features are shown in three groups:

| Group | Features |
|---|---|
| **System** | *Basic functions* (the router itself: restart, last boot, system usage, poll now), *Firmware*, *Service status* |
| **Connectivity** | *Mobile*, *Internet*, *VPN and remote access*, *GPS* |
| **Home network** | *Local network*, *Wi-Fi devices*, *Wired devices*, *I/O* |

* **Add a feature later:** *Settings → Devices & services → RutOS Bridge →
  Add feature*. It joins its group.
* **Remove a feature:** ⋮ next to its device → *Remove device*. A group goes
  when its last feature is gone.
* **Delete a whole group:** ⋮ next to the group → *Delete*. Deleting **System**
  removes the router from Home Assistant; add it again to get it back.
* **Presence detection** (*Wi-Fi devices*, *Wired devices*) asks for your
  consent first.

## Options

*Settings → Devices & services → RutOS Bridge → Configure* sets the **read
interval** for the whole integration (default 1 min, at least 30 s). Router and
modem firmware are checked every 6 hours, wired devices are scanned at most
every 5 minutes, and a speed test only runs when you start it. The button
**Poll now** reads everything right away; the sensor **Last poll** shows when
that last happened. All reads go over the local network (no mobile data).

The same dialog has a link to the router's web interface, and so does the page
of each device. It opens the address set in the integration, so your browser
must be able to reach the router.

If the router gets a new IP address, the integration takes it over by itself, as
long as Home Assistant is in the router's network and the user and password still
work. Otherwise set the address with ⋮ → *Reconfigure*.

Rights are given in the router to the group of the user Home Assistant logs in
with, see [Router setup](#router-setup-recommended).

### FOTA (router's own update check)

The router's FOTA settings (*System → Firmware → FOTA Settings*) are always read
with the firmware check and become entities on the Firmware device:

* **FOTA** (switch): on/off, e.g. switched off by an automation on a slow connection. With FOTA off, Home Assistant does not look for updates.
* **Firmware update preference** (select): *stable* or *latest*; the firmware update entity offers this channel.
* **Firmware update notifications** (binary sensor, display only).

Changing them needs **write** access to *System → Firmware* for the router user's group.

## What is read: features

The integration asks the router for every value it knows and only offers what
the router answers. Features your hardware lacks (e.g. GPS) are not shown. If an
added feature loses its permission, a notice appears under *Settings →
Repairs*. After changing rights or installing packages on the router, reload the
integration.

**Switched off in the router:** GPS, Tailscale and Wi-Fi devices are not offered
while they are switched off in the router; the dialog names them and the router
page. If you switch one of them off later, a Repairs entry tells you, for GPS
also that the home location no longer follows the router. It disappears a few
minutes after you switch the feature on again. Another entry tells you when
Tailscale is on but has been disconnected for more than 10 minutes, e.g. because
the login has expired. The entries link to the matching page of the router.

**Gone from the router:** if the router no longer delivers some entities for an
hour (a network was deleted, a package uninstalled, the router set up again), a
Repairs entry lists them and offers to remove them. Nothing is removed without
your click.

Features with hand-made entities have proper names and units. For the other
features the useful values become sensors named after the router's field.
Yes/no values (enabled, running, up, online, ...) become binary sensors (on/off).
All values stay in your Home Assistant, personal ones too (GPS position, IP
addresses, ...); **passwords, keys and tokens never become entities**. The
diagnostics download and the tools redact personal data.

| Feature | Contains | RutOS rights needed on top of the built-in group "user" |
|---|---|---|
| (the router itself) | restart, last boot, system usage (not tested), poll now | reading: none; restarting needs **write** *System → Reboot* |
| Firmware | router and modem firmware updates, package updates, FOTA settings | read *System → Firmware* and *System → Package Manager*; changing FOTA or installing firmware needs **write** *System → Firmware*, installing packages **write** *System → Package Manager* |
| Mobile | modem values and buttons, data usage, default SIM, automatic SIM switching, data limit | none for the modem values; automatic SIM switching needs read *Network*; the buttons and changing settings need **write** *Network → Mobile* |
| Internet | connection status, failover, switch connections and their order, speed test | read *Network*; switching needs **write** *Network → WAN*, *Network → Mobile* and *Network → Failover*; speed test needs **write** *System → Maintenance → Speed Test* |
| Local network | Wi-Fi radios, Ethernet ports and traffic counters (not tested), Samba shares (not tested) | read *Network* |
| VPN and remote access | Tailscale: status, devices online, IP address, version, warnings | none; the package must be installed and Tailscale switched on |
| GPS | location, satellites, optional home location follows the router | none; GPS must be on in the router (*Services → GPS*) |
| I/O | digital inputs and outputs | none; switching an output needs **write** *Services → Input/Output* |
| Service status | status of all router services | none |
| Wi-Fi devices | presence of devices on the router's Wi-Fi | read *Network* |
| Wired devices | presence of devices on the cable | **write** *Status → Network → Topology* (starts the network scan) |

The router's own answers decide: a feature with no permission is reported, not
guessed. The read rights were measured on a RUTC50 with RutOS 7.26.4 and factory
settings; other models or versions may differ. The easiest way to give all of
them is a group of its own, see [Router setup](#router-setup-recommended).

### Devices in the network (presence detection)

The feature *Wi-Fi devices* shows which devices are connected to the router's
Wi-Fi, like the router integrations for FRITZ!Box and others. Adding it asks you
to confirm that you may track these devices, because this is data about other
people.

* Every device that connects gets a `device_tracker` (home / away),
  enabled (you agreed to tracking). Disable the ones you don't
  need under *Device → Entities*. Names and IPv4
  addresses come from the router's DHCP leases; a device another integration
  knows (e.g. a Shelly) keeps that name.
* The trackers are on the devices *Wi-Fi devices* and *Wired
  devices*, by how the device is connected. A device ever seen on the router's
  Wi-Fi stays a Wi-Fi device (the network scan lists Wi-Fi devices too).
* The sensor *Clients* on the device *Wi-Fi devices* counts the devices connected right now.
* Each tracker shows how the device is connected: attribute `connection`
  (`wifi` with `ssid`, `band` and `signal_strength`, or `wired` with the LAN
  `port`) and `network` (the router network, e.g. `lan` or a guest network).
  The icon shows Wi-Fi or cable, crossed out while the device is away.
* Presence means "associated with the router's Wi-Fi". Devices only holding a
  DHCP lease are not tracked (a lease lasts for hours after a device left).
* The router user needs read access to *Network*: with *Read action: Deny*,
  remove *Network* from the *Read access* list of the user's group.

**Wired devices.** The separate feature *Wired devices* adds devices on the
router's LAN ports (and behind switches). The router keeps no live list of
them, so the integration starts the router's own network scan (*Status →
Network → Topology*) every 5 minutes; one scan takes about 30 seconds on a
RUTC50. Wired devices get the same trackers as Wi-Fi devices.

* A wired device turns **away only after up to one scan interval** (plus the
  scan time), not within seconds as on Wi-Fi. Each scan briefly
  probes every address of the LAN.
* How long to wait for a result is taken from the router's own start/stop times
  of the previous scan; if the scan is not finished yet, the result is read
  again a few seconds later.
* If scans fail or the last result is too old (two missed scans), wired devices
  show **unknown**, not away.
* Starting the scan is a write action: add *Status → Network → Topology* to the
  *Write access* list of the router user's group (*Write action: Allow*).
  Without it, a Repairs entry explains this.
* Deselecting both features removes all trackers. The diagnostics download never
  contains this data.

### Speed test

The feature *Internet* shows the result of the router's last speed test
(download, upload, provider, state) and adds a button **Start speed test**.
The result values appear after the first test.

* The router has no schedule for speed tests (its page is *System → Maintenance
  → Speed Test*). To test regularly, press the button from an automation, e.g.
  at night.
* **A test uses a lot of data**: one test on a 5G connection downloaded about
  460 MB. It runs over the router's active internet connection, which may be
  mobile data with a monthly limit.
* The integration picks the router's preferred, else nearest server, waits for
  the test (about half a minute), then reads the result. The result is not read
  on a schedule; it is read once at start, after each test started from Home
  Assistant and with **Poll now**. So a test started in the router's web UI shows
  up after pressing that button.
* Starting a test is a write action: add *System → Maintenance → Speed Test* to
  the *Write access* list of the router user's group (*Write action: Allow*).

### Internet connections and failover order

The feature *Internet* adds one switch per
internet connection the router has set up (mobile SIMs, the cable WAN port,
Wi-Fi used as WAN) and a select *First internet connection*.

* The switch turns the connection on or off, like the toggle in *Network →
  WAN* or *Network → Mobile*. Turning off the connection Home Assistant is
  reached through from outside cuts that access.
* **Remote access:** putting another connection first moves all internet
  traffic to it. Access from outside that needs incoming connections (port
  forwarding, a public or fixed IP of one SIM, a VPN server on the router)
  stops working if the new first connection does not offer that (e.g. a phone
  hotspot). Switch back from inside your network, or use remote access that
  works outgoing (e.g. Home Assistant Cloud, Tailscale), which reconnects over
  the new connection.
* Wi-Fi as WAN (e.g. a phone hotspot) connects only to the network set up in
  the router (*Network → WAN*, Wi-Fi client); the switch does not choose the
  network.
* The select puts the chosen connection first; the others keep their order.
  It changes both the interface priority (used while failover is off) and the
  order of the active failover policy (used while failover is on).
* The router may reload its network after a change; values update a moment
  later. Changes made in the router's web interface show up with the next read.
* IPv6 helper interfaces (e.g. `wan6`) are not changed.

### GPS: home location follows the router

For routers in vans, boats or other vehicles: on the *GPS* device, switch on *Home location follows the router*. The
home location (and with it the home zone) then follows the router's position,
so "home" means "at the vehicle".

* While driving it moves after more than 100 m, at most every 10 minutes.
  Once the vehicle stops it moves right away, and while parked it follows
  any change of more than 20 m, so a rough first fix gets corrected.
* A zone named "Home" created in the zone editor or in YAML replaces the
  built-in home zone and does not move; a Repairs entry points this out.
* GPS speed (whole km/h), altitude (10 m) and accuracy (1 m) are rounded, so
  jitter while parked does not write a new state on every poll.

### Read now from an automation

The action `homeassistant.update_entity` on an entity of this integration reads
its feature from the router right away (one request, other features are not
touched). The feature's next regular read is then one interval later. Example:
a value read fresh right before an automation uses it:

```yaml
- action: homeassistant.update_entity
  target:
    entity_id: sensor.my_router_data_limit
```

## Router setup (recommended)

Give Home Assistant its own user **and its own group** on the router. The
built-in group *user* then stays as Teltonika ships it, other users in it get no
extra rights, and you can remove everything again in one go.

Log in to the router as the main user *admin*; other users, even in the group
*admin*, may not see the page for groups.

1. Open *System → Administration → User Settings → System Users*.
2. *Add new group*: name it e.g. `ha`, then *Edit* it. Leave *Hide sensitive
   information* on.
3. Set **Write action** to *Allow* and add to **Write access** only what you want
   to control from Home Assistant:

   | Write access | Needed for |
   |---|---|
   | *System → Firmware* | installing firmware updates, FOTA settings |
   | *System → Package Manager* | installing package updates |
   | *System → Reboot* | restarting the router |
   | *System → Maintenance → Speed Test* | starting a speed test |
   | *Network → Mobile* | modem buttons, SIM settings, switching mobile connections |
   | *Network → WAN* | switching internet connections |
   | *Network → Failover* | order of the internet connections |
   | *Services → Input/Output* | switching outputs |
   | *Status → Network → Topology* | finding wired devices |

4. Set **Read action** to *Deny*. **Read access** is now a list of blocked pages.
   These are not needed and best blocked:
   * *System → Administration → User Settings* and *Access Control*
   * *System → Maintenance → Backup*, *CLI*, *Custom Scripts* and *Troubleshoot*
   * *System → Setup Wizard*
   * *Status → Wireless → Channel Analysis*
   * *Services → Hotspot → General → Userscripts*
   * *Services → Mobile Utilities → Messages*
5. *Save & Apply*, then *Add new user* with a password of its own and this group.
   Use this user in Home Assistant.

A page with write access must be readable too, so do not block it in step 4. For
**read-only** monitoring, remove all pages from *Write access*. After changing
rights, reload the integration.

With restricted read rights RutOS strips fields from its answers. For example,
`interfaces/status` then only returns `up`, `ipaddrs` and `area_type`.
The integration copes with that, but *WAN interface*, *WAN type*, *WAN IPv6*
and *Last boot* are only created when the user can read the full network
interface details (read access to *Network*).

The integration tries HTTPS first and falls back to HTTP; an address typed with
`http://` or `https://` is used as it is. The router's certificate is
self-signed, so leave *Verify SSL certificate* off unless you installed your own
certificate. With it on, only HTTPS is used.

## Firmware updates: please read

Installing firmware reboots the router. If Home Assistant reaches the internet
through that router, it will be offline for a few minutes. The update is
downloaded over the router's WAN (mobile data!) and flashed with
**"keep settings"** enabled. Do not power off the router while it is flashing.

## Troubleshooting / contributing data

RutOS response formats differ between models and firmware releases. If an
entity is missing or wrong:

1. *Settings → Devices & services → RutOS Bridge → ⋮ → Download diagnostics*.
   This contains the raw (redacted) API responses.
2. Or run the probe from a copy of this repository (Python 3.9+, read-only,
   standard library only; it needs the repository because it uses the same
   redaction rules as the diagnostics):
   ```
   python tools/rutos_probe.py 192.168.1.1 admin
   ```
   To see **everything** your router can report, run the full dump instead.
   It downloads Teltonika's public API description for your model and
   firmware and reads every documented read endpoint (only GET requests,
   nothing is changed; takes a few minutes, about 900 requests on a RUTC50).
   Use an admin user, otherwise many answers are "permission denied".
   `--status` limits it to live values and leaves out the settings:
   ```
   python tools/rutos_dump_all.py 192.168.1.1 admin
   python tools/rutos_dump_all.py 192.168.1.1 admin --status
   ```
   On top of the usual redaction it hides IP/MAC addresses and the router's
   name inside longer texts. The full dump still shows how your router is set
   up, so check it with extra care.
3. **Look through the file before you share it.** Passwords, Wi-Fi and VPN
   keys, serial numbers, IMEI/ICCID, MAC and IP addresses, GPS position, cell
   location and the router name are redacted, but you decide what leaves your
   house.
4. Open an issue with the *Missing or wrong value* template and attach the file.

Debug logging:
```yaml
logger:
  logs:
    custom_components.rutos_bridge: debug
```

## Tested devices

| Model | Firmware | Status |
|---|---|---|
| RUTC50 (Quectel RG520N, 5G) | RUTC_R_00.07.24.8, RUTC_R_00.07.26.4 | API responses verified, HA runtime in testing |

PRs that add your model to this list are welcome.

## Support

RutOS Bridge is free and open source. If it helps you, you can support its
maintenance and new features on [Patreon](https://www.patreon.com/Tomschin).

## Disclaimer

RutOS Bridge is an independent project, not affiliated with or endorsed by
Teltonika. Teltonika and RutOS are names of Teltonika Networks. Use firmware
and package updates at your own risk.
