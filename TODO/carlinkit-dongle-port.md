# CarPlay + wireless Android Auto via LIVI (separate program)

**Status:** deferred. Hardware is chosen and being bought (see [`docs/CARPLAY_HARDWARE.md`](../docs/CARPLAY_HARDWARE.md)). No coscar-OS code yet.
**Last updated:** 2026-12-03 (replaces the 2026-05-24 plan to port LIVI's dongle driver into C++)

## Why this is parked here

coscar-OS has no CarPlay support. Its Android Auto path (`src/managers/androidautomanager.{h,cpp}`) launches Google's Desktop Head Unit subprocess and screen-scrapes its window with `QScreen::grabWindow()`. That:

- only works on desktop (DHU is x86_64 and needs the Android SDK installed),
- is fragile (window focus, multi-monitor and DPI scaling all break it),
- has never worked on the Raspberry Pi in the Jeep,
- can't do CarPlay at all (CarPlay needs an Apple MFi authentication chip, which cannot be emulated).

## What changed since the old plan

The 2026-05-24 version of this file planned to port LIVI's TypeScript Carlinkit/Autokit USB driver (`dongleDriver.ts` and friends) into a C++ `carlinkitManager`. That plan is dropped, for two reasons:

1. **License.** LIVI ([`f-io/LIVI`](https://github.com/f-io/LIVI)) is **GPL-3.0**, not MIT as this file used to say. Porting or translating its code into coscar-OS would make the result a derivative work under GPL-3.0. **coscar-OS stays MIT** until Noriel decides otherwise, so no LIVI code is copied, translated or linked into this repository.
2. **LIVI itself changed.** Current LIVI is a Rust + Slint head unit that implements CarPlay and Android Auto natively. It no longer drives the Carlinkit Autokit USB protocol. A Carlinkit CPC200-CCPA is reflashed into a **LIVI Link** network accessory that provides MFi authentication, a Wi-Fi access point and Bluetooth. Android Auto (wired and wireless) works with no dongle at all.

## Plan: LIVI as a separate program

coscar-OS and LIVI run side by side as two independent programs on the Pi. coscar-OS stays the dashboard and launcher; LIVI owns phone projection. They talk only through documented, process-level interfaces, so each keeps its own license (MIT and GPL-3.0).

### Scope

- A small C++ manager `src/managers/projectionmanager.{h,cpp}` (QML name `projectionManager`) that starts, stops and watches the LIVI process (`QProcess`) and brings its window to the front or hides it. This replaces the DHU screen-scraping path, not with a port but with a hand-off to another program.
- A Python peer `backend/projection_manager.py` with the same API, since process management is plain desktop functionality and falls under the parity rule in `CLAUDE.md`.
- Settings: path to the LIVI binary, autostart on/off, which coscar-OS button opens projection. Same keys in both backends.
- Optional: push coscar-OS OBD data into LIVI's documented telemetry endpoint (`POST http://<host>:4000/telemetry`, JSON such as `{"gear":"R"}`), so LIVI's own cluster/dashboard can show it. This is a network API, not linking.

### Public API the QML expects

```cpp
Q_PROPERTY(bool liviAvailable READ ...)     // binary found and executable
Q_PROPERTY(bool liviRunning READ ...)
Q_PROPERTY(QString state READ ...)          // "stopped" | "starting" | "running" | "crashed"
Q_INVOKABLE void startLivi();
Q_INVOKABLE void stopLivi();
Q_INVOKABLE void showProjection();          // raise LIVI's window
Q_INVOKABLE void returnToDashboard();       // raise coscar-OS again
signals:
    void stateChanged();
```

## Prerequisites

1. **Hardware.** Carlinkit CPC200-CCPA, reflashed as a LIVI Link with `livi-link-provision`. Details, supported firmware variants and the return-if-unsupported rule are in [`docs/CARPLAY_HARDWARE.md`](../docs/CARPLAY_HARDWARE.md). Android Auto can be tested before the dongle arrives.
2. **LIVI installed on the Pi** from its own releases, following LIVI's install docs. coscar-OS does not vendor or rebuild it.
3. **Window switching on the Pi.** Confirm how two full-screen apps hand over on the Pi's compositor (labwc/Wayland on current Raspberry Pi OS): raise/lower, or stop/start LIVI. Pick whichever gets back to the dashboard in under a second.

## Order of operations

1. **Spike (half a day).** Install LIVI on the Pi, connect an Android phone (wired, then wireless), confirm projection works with no dongle.
2. **Provision the dongle** once it arrives, then test CarPlay with an iPhone.
3. **`projectionManager` in C++ and Python**, plus a "Phone" tile in the dashboard that calls `showProjection()`.
4. **Return path.** A way back from LIVI to coscar-OS (key binding, hardware button or LIVI-side shortcut). Test in the Jeep with gloves on.
5. **Retire the DHU path.** Keep `androidautomanager` behind a setting (`mediaSettings.useDHUForAndroidAuto`) for about one release as a rollback, then remove it.
6. **Optional telemetry bridge** (OBD to LIVI's telemetry endpoint).
7. **Wiki updates.** New `wiki/projection-manager.html`; update `wiki/hardware-managers.html`, `wiki/hardware-setup.html` and `wiki/signals-slots-reference.html`; rebuild the search index per `CLAUDE.md`.

## Rules (license and clean-room)

- No LIVI source, no translated LIVI code and no LIVI binaries in this repository. Link to LIVI's releases instead.
- No Carlinkit firmware, no dongle backups and no flash dumps in this repository or in releases. Each user provisions their own dongle.
- Integration stays at the process and documented-API level (process start/stop, window raise, the telemetry HTTP endpoint).
- If a coscar-OS OS image ever ships LIVI preinstalled, that image must meet GPL-3.0 for LIVI (source offer, license text). Settle that before publishing such an image.
- Never claim Apple or Google certification. MFi authentication comes from the dongle's own chip; nothing is bypassed.

## Things to watch out for

- **Two apps, one screen.** Audio focus, volume keys and the brightness setting must not fight between coscar-OS and LIVI. Decide which program owns each.
- **Android sideload (`TODO/android-cpp-port.md`).** This plan is Linux/Pi only. Projection on the Android build is a separate question.
- **LIVI is moving fast.** Pin the tested LIVI version in `docs/CARPLAY_HARDWARE.md` and re-test on upgrades.

## Delete this file when

CarPlay and Android Auto work in the Jeep on the Raspberry Pi through LIVI for at least two weeks without manual intervention, the DHU fallback toggle has been removed, and the wiki pages above exist.
