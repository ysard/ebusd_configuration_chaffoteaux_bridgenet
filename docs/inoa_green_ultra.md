# Chaffoteaux Inoa Green Ultra

Initial **read-only by default** profile for an Inoa Green Ultra 25, with four
optional write definitions supplied as **comments**, not active commands. This is a separate
configuration, not a claim that every Green Ultra model behaves identically.
It follows the model-specific approach suggested in [PR #15](https://github.com/ysard/ebusd_configuration_chaffoteaux_bridgenet/pull/15).

## Installation and scope

Put [inoa_green_ultra.csv](../inoa_green_ultra.csv) and the shared
[_templates.csv](../_templates.csv) in a dedicated ebusd configuration directory.
Load this profile **instead of** the Mira profile: the circuit and message names
are intentionally reused, so loading both would create duplicate definitions.
Point `--configpath` at that directory as described in the main
[installation instructions](../README.md#how-to-install-it-).

The profile has 20 explicit `3c/2000` read definitions and one passive `37/fe/2020`
definition. There are no **active** setting writes, thermostat emulation messages,
reset commands or automatic polling priorities. A plain `r` is an on-demand read;
`b` only recognizes received updates. Start with individual reads, for example:

```sh
ebusctl read -f -c boiler water_temp_out
ebusctl read -f -c boiler z1_heating_activation
ebusctl read -f -c dhw dhw_target_temp
```

Leaving all `#w` lines commented is not a global transmit lock: ebusd can
still send read requests and expose other interfaces. Existing automations and
polling clients are outside this profile's scope.

## Observed registers

Observations were collected on 10 December 2026 using an ESP32-C3 adapter with
ESP-eBUS INTERNAL firmware `ab9b16744be95ed02af9093e3f3a4bcc1024d544`.
The values below are examples, **not defaults or recommended settings**.
Names and explicit-read layouts are reused from the current Mira configuration
(repository base `e355e1b2e4ddb554b0c6968a56f8d0ba33e4a9ca`), except for the
model-specific temperature-range definitions.

| Register | Definition | Example | Evidence |
| --- | --- | --- | --- |
| `0c19` | `heating_flame` | 0 | Adapter's decoded read cache |
| `0e11` | `flame_active` | 0 | Adapter's decoded read cache |
| `42d8` | `ignition_cycles` | 30400 | Adapter's decoded read cache; long-term counter semantics not independently measured |
| `0120` | `heating_status` | 1 | Read reply `0101` |
| `0220` | `dhw_status` | 1 | Archived read reply and decoded cache |
| `0520` | `sra_status` | 0 | Read reply `0100` and configuration broadcast |
| `6126` | `dhw_target_temp` | 60 °C | Read reply `015802` and configuration broadcast |
| `c028` | `dhw_comfort_mode_status_w` | 0 | Read reply `0100`; inherited name ends in `_w` but this definition is read-only |
| `6810` | `water_temp_out` | 74.1 °C | Adapter's decoded read cache |
| `6910` | `water_temp_in` | 50 °C | Adapter's decoded read cache |
| `1919` | `z1_heating_activation` | 0 | Archived read reply and decoded cache |
| `6071` | `z1_water_max_temp` | 80 °C | Read reply `012003` and configuration broadcast |
| `6171` | `z1_water_min_temp` | 35 °C | Read reply `015e01` and configuration broadcast |
| `6197` | `z1_target_temp` | 72 °C | Adapter's decoded read cache |
| `6571` | `z1_fixed_temp` | 72 °C | Read reply `01d002` and configuration broadcast |
| `6471` | `z1_thermoreg_offset` | 0 °C | Read reply `010000` and configuration broadcast |
| `6a71` | `z1_thermoreg_slope` | 1.5 | Read reply `019600` and configuration broadcast |
| `c079` | `z1_thermoreg_type` | 1 | Read reply `0101` and configuration broadcast |
| `c279` | `z1_room_temp_infl` | 10 | Read reply `010a` and configuration broadcast |
| `0082` | `z2_heat_temp_range` | 1 | Read reply `0101` and configuration broadcast; readable slot only |
| `0081` | `z1_heat_temp_range` | 1 | Configuration broadcast only; explicit-read attempt timed out |

`heating_status` is a general heating permission, not an active demand.
Keep it separate from `z1_heating_activation`, the computed target, and flame
state. The examples above include heating enabled while the Z1 demand and
flame flags were both zero.

An initial `01` byte in the illustrated successful slave replies is skipped
with `IGN:1`, following the upstream definitions. `SIN` and `UIN` are decoded
little-endian; temperatures use a divisor of 10 and the slope a divisor of 100.
For example, `01 d0 02` becomes `0x02d0 / 10 = 72 °C`.

### Temperature range: 0 = low, 1 = high

The Inoa Green Ultra installation/service manual, reference **420000432100**,
menu **420**, page **28**, describes 0 as low temperature (20–45 °C), and 1 as
high temperature (35–82 °C). This profile therefore uses `0=low;1=high`, unlike
the labels in the original proposal. The existing Mira configuration is not
changed. For Z2, applying the same labels to register `0082` is an inference
from the adjacent zone registers and the upstream layout, not a separate
physical Zone 2 test.

Manual: [online copy](https://www.manualslib.fr/manual/293286/Chaffoteaux-Inoa-Green-Ultra.html),
[PDF reference](https://www.expertbynet.fr/img/cms/Notice%20Chaffoteaux/INOA%20GREEN%20ULTRA%2025%20FR_Notice_Installateur.pdf).
The menu text was checked through indexed text and the online copy; the direct
PDF returned HTTP 403. The manual describes menu semantics, **not eBUS register
addresses**: the register association comes from the existing configurations
and the captured bus data.

One observed Z1 configuration broadcast (header and data, without CRC) was:

```text
37 fe 20 20 0f  00 81 01  60 72 34 03  61 72 5e 01  64 72 00 00
               ^0081=1
```

The passive definition matches source `37`, destination `fe`, operation `2020`
and initial ID `0081`, then reads only that first value from the **master**
data. Subsequent register/value pairs are not assigned fixed positions: the
Inoa captures contain mixed register groups, unlike the Mira's zone-group
layouts. A message beginning with another ID will not refresh this definition,
even if `0081` occurs later. Cached absence is not evidence that the option is
unsupported. No unsupported explicit Z1 range query is added.

## Optional read/write controls (disabled by default)

Four `#w` definitions at the end of the CSV document the limited read/write
configuration prepared locally. They use the existing read names and the write
layouts from the upstream Mira profile. The corresponding reads stay active;
the writes are ignored by ebusd until their leading `#` is deliberately removed.
Loading the file unchanged therefore **does not enable these writes**.

| Register | Circuit / name | Encoding | Values / locally selected client limits |
| --- | --- | --- | --- |
| `0120` | `boiler / heating_status` | `onoff` (`UCH`), one byte | `0=off;1=on` |
| `6571` | `boiler / z1_fixed_temp` | `SIN`, little-endian, divisor 10 | 35–80 °C on the observed high-temperature installation |
| `6126` | `dhw / dhw_target_temp` | `SIN`, little-endian, divisor 10 | 40–60 °C, deliberately restricted locally |
| `c028` | `dhw / dhw_comfort_mode_status_w` | `dhw_comfort_mode` (`UCH`), one byte | `0=off;1=delayed_on;2=always_on` |

All four use destination `fe` and operation `2020`, matching the local INTERNAL
write prefixes and upstream ebusd definitions. Unlike an explicit read reply,
the write value has **no leading `01` status byte**. For temperature writes,
60 °C encodes as `5802`; boolean and comfort values use a single byte. ebusd
builds the message from the definition: these examples describe value encoding,
not complete wire frames.

Important distinctions:

- `0120` changes the general heating permission. It does not replace the room
  thermostat or force a Z1 demand. Register `1919` remains read-only here.
- `6571` is the fixed flow-temperature setpoint, not `6071` (the installation's
  maximum flow-temperature limit). Its effect depends on the native regulation
  mode; enabling it does not change `c079`, SRA, the pump or the thermostat.
- The temperature limits above were chosen for the tested installation/client.
  They are **not universal limits**, and the two `SIN` CSV definitions **do not
  enforce them**. Before enabling a write, check the installed temperature range,
  read `6071`/`6171`, and enforce appropriate bounds in the sending client. The
  observed high-temperature range must not be assumed on a low-temperature system.
- Comfort mode 1 uses the boiler's own timing behavior; this contribution does
  not define an external schedule or establish all timing semantics.

To opt in, uncomment **only the individual `#w` lines needed**, leaving the
explanatory comments and all other writes disabled, then reload/check the ebusd
configuration. Do not remove comment markers from the whole file. No write to
temperature-range selection, regulation mode or installation limits is provided.

**Validation:** the local INTERNAL command configuration was evaluated, saved
and reloaded, and read values were received. That checks the stored command
configuration and read path, **not an actual boiler-setting write**. The four
write actions and their native ebusd behavior remain unvalidated on the boiler;
no new device operation was performed to prepare these commented examples.
For any later deliberate write test, record the old value and require a fresh
readback of the same register; successful dispatch alone is not confirmation.
There is no automatic test write, retry loop or restore action in this profile.

## Deliberate exclusions

- `4cd1`, `42d2`, `6847`: excluded pending independent identification of the
  counters and any physical unit/scale. In particular `6847` is not presented
  as measured kW, percentage, energy or gas consumption.
- Room and outdoor temperature: no working room/outdoor sensor was established
  on the tested installation; the outdoor read returned a sentinel-like
  `3276.7 °C`. These are not useful temperatures to publish as measurements.
- Model-specific error decoding, unknown settings and broad Mira broadcast
  layouts: not established for this model.
- Active setting writes: only the four disabled examples above are supplied.
  Other writes, including `1919`, `6071` and `0081`/`0082`, are not provided.
- Firmware images, credentials, installation backups, INTERNAL JSON conversion,
  MQTT discovery payloads and Home Assistant weather compensation: separate
  concerns, not part of this ebusd contribution.

## Validation status

- Hardware evidence: decoded read values, archived slave payloads and
  CRC-validated configuration broadcasts, collected with INTERNAL firmware.
- Offline checks: CSV shape, allowed read/passive directions, unique IDs/names,
  unchanged shared definitions, inherited field layouts and decoding of archived
  slave payloads against the recorded settings.
- **Not yet validated:** native ebusd configuration loading, decoding of a
  complete live session through ebusd, and integration with this repository's
  MQTT/Home Assistant discovery. An ebusd executable and a working Docker
  daemon were unavailable in the preparation environment. These offline checks
  do not replace ebusd's own configuration parser or device testing.

Before enabling regular reads on an ebusd installation, check the dedicated
configuration directory with `ebusd --checkconfig --configpath=/path/to/inoa/`,
then verify the read examples above on the actual device. Start without
automatic polling. This initial profile does not establish support for all
Inoa variants or other Green Ultra boilers.
