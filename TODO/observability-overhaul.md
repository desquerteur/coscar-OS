# Observability overhaul — make coscar-OS post-mortem-debuggable

**Status:** in progress — Chunks 1, 2 and 4 done, Chunks 3, 5 and 6 open.
**Last updated:** 2026-12-19

## Why this exists

coscar-OS is a daily-driver head unit in a real Jeep. When the app crashes, an OBD adapter drops mid-drive, or the UI freezes, **the user currently cannot tell why after the fact.** The Python backend has decent rotating file logging, but Python is desktop-only — the Android sideload is C++, and the C++ build has effectively no persistent logging. This file plans the work to fix that.

This is not a feature ask. This is so that real-world failures stop being unrecoverable mysteries.

## What the audit found (2026-05-07)

| Area | Status | Notes |
|---|---|---|
| Python rotating logs (`backend/logging_config.py`) | ✓ working | 5 MB × 4 main, 2 MB × 6 error, 10 MB × 3 debug. Used by 9 of 10 backend managers. |
| Python `elm327_protocol.py` | ✗ **0 logger calls** | Exception handlers at lines 226, 254, 294 swallow errors silently. The layer where mysterious OBD drops actually happen is dark. |
| C++ logging categories | ⚠ declared but unused | 16 managers declare `Q_LOGGING_CATEGORY` then never call `qCDebug()` on it (`audioanalyzer.cpp`, `networkmanager.cpp`, `spotifymanager.cpp`, etc.). |
| Android log retrieval | ✗ broken | Logs land in `/data/data/.../files/...` private app storage. No in-app viewer, no "Share Logs" button, no `FileProvider`. Recovery requires laptop + `adb pull`. |
| Java `OctaveOBDBridge.java` BLE state | ⚠ logcat-only | Lines 256–258 / 262–282 use `Log.i(TAG, ...)` — never reach coscar-OS's own log files. |
| Watchdog for hung event loop | ✗ none | If Qt event loop locks for 5 seconds mid-drive, no record exists. |

## The plan

Six chunks, sequenced so each one delivers value standalone. Stop after any of them and the codebase is still in a better state.

### Chunks 1 and 2 — done (2026-12-17)

The C++ logger (`src/util/logger.{h,cpp}` → `octave-cpp.log`) and the crash handlers in both backends (`src/util/crashhandler.{h,cpp}`, `install_crash_handlers()` in `backend/logging_config.py` → `octave-crash.log`) are in. Checked on Linux, the crash handler also on Windows. The Android and macOS code paths have not been run yet.

### Chunk 4 — done (2026-12-19)

Settings > About > Diagnostics (`frontend/settings/DiagnosticsCard.qml`) shows the last 100 lines of the main log, copies a report (device info + last 200 lines) and, on Android, zips every log file with `device-info.txt` and opens the share sheet ("Share Logs", or "Email Logs" limited to mail apps, subject `coscar-OS bug report — <date>`). Desktop opens the log folder instead. Manager: `DiagnosticsManager` in both backends; Android side `OctaveDiagnosticsBridge.java` + `OctaveLogProvider.java` (an own read-only provider, because androidx FileProvider needs compileSdk 34). Deviations from the original plan: the card sits on the About page itself, so the long-press shortcut was not needed; the zip holds the C++ files (`octave-cpp.log*`, `octave-crash.log`), since `octave.log` / `octave-error.log` exist only in the desktop Python backend; there is no stored "my address" — the mail app asks for the recipient.

Checked: Python unit + QML load tests (`tests/test_diagnostics.py`), the C++ manager in a small Linux test program (Qt 6.4), the Java files with `javac` against `android.jar`. **Not yet run on a device:** the share sheet, the provider grant and the zip need an APK build on a phone — do that first when the next APK is built, and check that Gmail attaches the zip.

### Chunk 3 — Instrument `elm327_protocol` on both sides

**Goal:** every ELM327 command sent, response received, parse failure, and timeout is logged with enough context to reconstruct a failed OBD session.

**Touch:**
- `backend/elm327_protocol.py` — add `logger = get_logger(__name__)`, log at DEBUG for command/response pairs, WARNING for timeouts, ERROR for parse failures. Replace the silent `except` at lines 226, 254, 294 with `logger.exception(...)`.
- `src/managers/elm327protocol.cpp` — mirror with `qCDebug(elm327Cat) << ...`.
- Make sure command logging includes the AT command string and the raw bytes received (truncated to 200 chars).

**Done when:** running an OBD session with `--debug` produces a readable transcript of every protocol exchange in the debug log.

**Effort:** ~2 hours. Pure instrumentation, no logic changes.

### Chunk 4 — Android log retrieval (in-app)

**Goal:** the user can extract logs from the Jeep without a laptop.

**Touch:**
- New "Diagnostics" page under Settings → System (or wherever the dev/about screen lives). Shows: app version, last 100 log lines, "Share logs" + "Copy to clipboard" + "Email logs to me" buttons.
- Android `FileProvider` declared in `AndroidManifest.xml` for the log directory so the share intent works.
- "Email logs" auto-attaches `octave.log` + `octave-error.log` + device info (model, Android version, app version) and pre-fills subject `coscar-OS bug report — <date>`.
- Add a quick-access trigger: long-press the version label on the splash/about screen → opens diagnostics. (Discoverability without cluttering the main UI.)

**Done when:** from the parked Jeep, the user can hit "Share logs" and email themselves the last 32 MB of logs without plugging anything in.

**Effort:** ~1 day. Most of it is the QML page; the `FileProvider` is small.

### Chunk 5 — Java BLE bridge logging into coscar-OS's log files

**Goal:** `OctaveOBDBridge.java` BLE state transitions show up in `octave-cpp.log`, not just logcat.

**Touch:**
- `android/src/org/octave/app/OctaveOBDBridge.java` — JNI callback `nativeOnBLEEvent(String level, String message)` that crosses into the C++ logger.
- C++ side registers the JNI method, forwards into the same logger Chunk 1 wired up.
- Replace `Log.i(TAG, ...)` calls at the connection/disconnection/error sites (lines ~256–282) to also call the JNI method.

**Done when:** an Android BLE disconnect produces a log line in coscar-OS's own log file, retrievable via Chunk 4's share button.

**Effort:** ~3 hours.

### Chunk 6 — UI watchdog (optional, lowest priority)

**Goal:** detect when the Qt event loop is hung and log it (and ideally write a thread dump).

**Touch:**
- Background `QTimer` on a separate `QThread` that pings the main thread every 2 s. If the main thread doesn't respond within 5 s, log `WARNING — UI thread blocked for Ns` and dump active thread states.
- Threshold tuning matters — don't trigger on legitimate slow operations (image decoding, dashboard JSON load).

**Done when:** intentionally `sleep(10)` in a QML `onClicked` handler produces a watchdog log entry.

**Effort:** ~3 hours.

## Order of operations

1. ~~**Chunk 4** (Android share)~~ — done 2026-12-19; still to verify on a phone (see above).
2. **Chunk 3** (ELM327 instrumentation) — next. Small, isolated, can be done any time.
3. **Chunk 5** (Java BLE forwarding).
4. **Chunk 6** (watchdog) — last, optional.

## Prerequisites and blockers

- None blocking. All chunks are self-contained code work in this repo.
- Parity rule (`CLAUDE.md`): Chunk 3 must touch both `backend/elm327_protocol.py` AND `src/managers/elm327protocol.cpp` in the same change set.

## Cross-references

- `TODO/error-notification-ui.md` — driver-actionable error UI is deferred by design, but a Diagnostics page (Chunk 4) is *not* a notification UI; it's a parked-and-tap recovery tool. Different scope.
- `TODO/android-cpp-port.md` Phase 4 (sideload polish) — Chunks 1, 2, 4, 5 are arguably part of Phase 4. Could be folded in or kept separate. Keeping separate so the work is concrete.
- `TODO/god-object-splits.md` — no overlap, but observability lands first because splitting god objects without logs is reckless.

## Delete this file when done

Delete after Chunks 1–5 ship. Watchdog (Chunk 6) is optional and can be re-parked in its own file if abandoned.
