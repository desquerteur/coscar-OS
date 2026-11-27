# CarPlay Hardware: Carlinkit CPC200-CCPA as a LIVI Link

**Status:** hardware chosen, being purchased. No coscar-OS code yet.
**Last updated:** 2026-11-27
**Related:** [`TODO/carlinkit-dongle-port.md`](../TODO/carlinkit-dongle-port.md)

## Why a dongle at all

CarPlay requires the head unit to authenticate against the iPhone with an Apple
**MFi authentication coprocessor**. That chip cannot be emulated, and neither
LIVI nor coscar-OS ships or bypasses it. The practical way to get one is a
retail CarPlay dongle that already contains it.

Current LIVI ([`f-io/LIVI`](https://github.com/f-io/LIVI), GPL-3.0) implements
CarPlay and Android Auto natively and uses a reflashed dongle, the
**LIVI Link**, as a network accessory that provides:

- MFi authentication over the network,
- a Wi-Fi access point,
- Bluetooth (as a vhci on Linux).

Android Auto (wired and wireless) needs no dongle at all on that path.

## Hardware to buy

**Carlinkit CPC200-CCPA** (wireless + wired CarPlay / Android Auto).

- Listing being bought: <https://www.amazon.de/dp/B0H7GRL6YJ> (CCPA, €50.41 at time of purchase)
- Alternatives seen: billiger.de / Geizhals list the CCPA from about €36–48.

Do **not** buy the Carlinkit U2W / U2W Plus / U2AW. They convert a car's
existing wired CarPlay to wireless and are not head-unit dongles.

## Supported firmware variants

The CCPA uses an **NXP i.MX6UL** SoC, but the Wi-Fi/Bluetooth module varies
between production batches. LIVI Link firmware exists for these CCPA variants
(source: [`LIVI-LINK.md`](https://github.com/f-io/LIVI/blob/main/LIVI-LINK.md)):

| Firmware           | SoC         | Wi-Fi / Bluetooth module | Notes                                   |
| ------------------ | ----------- | ------------------------ | --------------------------------------- |
| `imx6ul_iw416`     | NXP i.MX6UL | NXP IW416                | Wi-Fi 4, 1x1, 5 GHz; Wi-Fi + Bluetooth  |
| `imx6ul_rtl8822cs` | NXP i.MX6UL | Realtek RTL8822CS        | Wi-Fi 5, 2x2, 5 GHz; Wi-Fi + Bluetooth  |
| `imx6ul_rtl8822bs` | NXP i.MX6UL | Realtek RTL8822BS        | **Wi-Fi only**, module Bluetooth unsupported |
| `imx6ul_bcm4354`   | NXP i.MX6UL | Broadcom BCM4354         | **Wi-Fi only**, module Bluetooth unsupported |

The Wi-Fi-only variants are still usable: MFi authentication works, and the
Raspberry Pi's own Bluetooth covers pairing.

Community teardowns also report CCPA batches with modules that have no LIVI
firmware (e.g. RTL8733BS, SD8987). Buy from a shop that accepts returns.

## The chip does not need to be looked up by hand

The LIVI provisioning tool (`livi-link-provision`, from the
[firmware page](https://f-io.github.io/LIVI/firmware/)) **detects the dongle's
SoC and radio module itself** and picks the matching firmware. Before writing
anything it **backs up the dongle** to `~/.local/share/LIVI/dongle-backup/`
(Linux) or `~/Library/Application Support/LIVI/backup/dongle-backup/` (macOS).

So the workflow is:

1. Plug in the dongle (some units also need you to join their Wi-Fi with the
   default password).
2. Run the tool:

   ```bash
   chmod +x livi-link-provision
   ./livi-link-provision
   ```

3. If the tool reports a module without supported firmware, stop there and
   return the dongle. Nothing has been written at that point.
4. After provisioning, the dongle's web interface is at
   <http://livi-link.local/> or <http://10.10.10.1/>.

Flashing is at your own risk (see LIVI's notes); keep the backup.

## Rules for the repository

- Never commit Carlinkit vendor firmware or the provisioning backup to this
  repository or attach it to releases.
- coscar-OS does not redistribute LIVI Link firmware; every user provisions
  their own dongle with LIVI's tool.
- Integration work targets LIVI's public documentation and source. We do not
  reverse-engineer the dongle ourselves.
- LIVI is GPL-3.0. Porting or linking its code into coscar-OS needs a licence
  check against coscar-OS's licence first. Note that
  `TODO/carlinkit-dongle-port.md` still describes LIVI as MIT-licensed and
  targets the older Autokit USB protocol; it predates the LIVI Link approach.
- Never describe coscar-OS CarPlay as Apple-certified.
