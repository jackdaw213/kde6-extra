# PomodoroKDE

An enforced Pomodoro timer as a Plasma 6 panel widget. Work Blocks expire into a fullscreen rest overlay that beats even true-fullscreen applications, pauses your media, and waits as long as you actually rest. The default rhythm is 55/5, and a separate Desk Clock reminds you to switch between sitting and standing. Everything is driven by wall-clock deadlines — reboots, logouts and plasmashell restarts never lose or stretch a running timer (a Work Block paused by a screen lock resumes from its frozen remaining time by design).

## Features

- **Panel icon** that shows a timer icon when idle and the remaining `mm:ss` of the Work or Break clock while running. The panel never shows Desk Clock time.
- **Popup card** with a compact main page: a status heading, a Cycle caption (for example "Block 2 of 4"), one row of three presets, the running actions, and the Desk Clock line with its pause button. The gear (top right) opens a settings page, and each page has its own height.
  - **Three presets**, all editable: 55/5 (the default, marked ★), 25/5 and 45/15. Each preset has Work, Break and Large minutes. Large 0 means the automatic rule. No preset can be added or deleted, and duplicates are allowed. Labels are derived from the minutes ("55/5").
  - Clicking a preset starts a Work Block immediately. The row is disabled while a Work Block times or a Break runs.
  - The settings page holds the star picker, the three preset editors, the Desk Clock section and the Auto-start section.
- **Fullscreen Break overlay** (Wayland layer-shell, overlay layer — above fullscreen apps):
  - announces **Rest time** with the remaining break `mm:ss`,
  - **Continue** is disabled *and* visibly grayed for the whole break and enables itself exactly when the wall-clock break deadline passes (even after a restart) — then waits indefinitely for however long you rest,
  - **Skip** requires two clicks (first click arms *"Really skip work?"*, the second confirms),
  - **Delay break 5 minutes** — repeatable; each click adds five more minutes and resumes work.
- **Large Break cadence**: every 4th Work Block earns a Large Break. The cycle length is config-file only (the `cycleLength` entry, default 4). The Cycle resets every Work Day at 06:00 local time (SPEC-008), so a Large Break never carries over from the day before. A Large Break's length is the preset's explicit Large value if set, otherwise derived automatically: normal break ≤6 min → 20, 7–12 → 30, ≥13 → 40. Hand-edited configs keep working: an explicit `largeBreakMin` is kept and wins.
- **Media Pause** at break start: all *playing* MPRIS players are paused. Paused media is never auto-resumed — anywhere.
- **Chime** when a Break starts and when a Desk Clock prompt appears — a bundled, soft ~2.6 s piano-style arpeggio, no external sound-theme dependency.
- **Desk Clock** (SPEC-006): an independent sit/stand clock. It sits for 40 minutes, then stands for 20, and repeats. Both periods and an on/off switch are in the settings page. It runs whenever the computer is in use — Idle, Work Block or Disabled — and freezes during a Break and the finished-break wait. When a period ends, the overlay shows "Time to stand up" (while sitting) or "Time to sit down" (while standing), with "Change your desk height." and one button, "Done — I switched", which starts the other posture. A prompt that is already due when a Break begins shows again after it. A screen lock resets the Desk Clock to sitting. The Desk Clock never starts, extends or enforces a Break.
  - **Pause desk clock** in the popup is for meetings. It is separate from *Disable for now*.
- **Presence auto-start and lock-paused work** (SPEC-003): an unlocked session is *Presence*. After the configurable Presence window (default 5 minutes, 1–60 in the settings page) with no timing phase, a Work Block of the Default Preset starts by itself and sends **one informational desktop notification** ("Pomodoro started", naming the preset) — no chime, no popup. A manual *Disable for now* stays in force until the screen locks once; the next unlock re-arms auto-start. A screen lock **pauses a running Work Block** and resets the Desk Clock to sitting; unlocking resumes the Work Block from its exact frozen remaining time. A Break keeps its wall-clock deadline, so time away during a Break still counts as rest. If the lock-state source is unavailable, the switch is inert and the hint says so; manual timing works as before, except that a Work Block already paused by a lock stays frozen until the source returns (or you Disable and Enable again).
- **Start Break Now** in the popup cuts a delayed work period short.
- **Disable for now** (meeting mode) suspends the Pomodoro; the Desk Clock keeps running. Re-enabling starts a fresh Work Block of the Default Preset (★, chosen in the card).
- **Work Minutes** (SPEC-007): a Work Minute is a minute of a Work Block that runs unpaused while the focused window is a *Work App* (the comma-separated **Work apps** list on the settings page; by default `code`, `konsole`, `firefox`, `zen`, `obsidian` and others). Breaks, the finished-break wait, Idle, Disabled and a locked screen never count. The popup shows **Worked today h:mm / 8:00**. The **Work target** is 8 hours per Work Day, a day that runs from 06:00 local time to the next 06:00 (SPEC-008). Reaching it ends the day at once: the Work Block in which it is reached stops on the next tick (within a second), no Break follows, and the timer goes idle with a notification ("8 hours done — Pomodoro stopped."). Auto-start stays quiet until 06:00 the next day. Today's total is written to a state file for the browser bridge (see **State file**).
- **Rest day** (SPEC-009): Sunday is a rest day, the Work Day from Sunday 06:00 to Monday 06:00. At its first tick any running Work Block, Break or finished-break wait stops, the timer goes idle, and a notification ("Sunday — Pomodoro off.") says so. Auto-start never fires on the rest day; its Presence window stays open, so it fires at Monday 06:00. A block you start by hand on Sunday runs normally, and the Desk Clock is unchanged.
- **Persistence**: every state change snapshots `phase, deadline, preset, completedBlocks, cycleDay, cycleLength, pendingBreak, phaseStartedAt, largeBreak, paused, pausedRemainingMs, deskUserPaused, autoStartArmed, workDay, workedMs, workTargetReachedAt, restDayStopKey` into the plasmoid config; on load the snapshot is restored and settled with one wall-clock tick — a deadline crossed while away transitions immediately, anchored at the original expiry instant. The Cycle count survives a restart for the same Work Day. A **Paused Work Block survives plasmashell restart, logout and reboot** with its frozen remaining time and resumes on the next unlock. The Desk Clock restarts as a fresh sitting period after a restart; only its meeting pause survives. The Presence window itself is never persisted (the first unlocked observation after a restart opens a fresh one).

## Install

```sh
kpackagetool6 -t Plasma/Applet -i plasmoid
```

(Home install, no root needed. Re-install cleanly with `kpackagetool6 -t Plasma/Applet -r org.kde.plasma.pomodoro` first if you have an older copy.)

To let the browser extension read today's Work Minutes, register the browser bridge once:

```sh
./bridge/install.sh
```

The bridge lives in `bridge/` (`pomodoro_work_bridge.py`, `install.sh`, `test_bridge.py`). It reads the state file described under **State file** below and never writes to it.

## Add to a panel

1. Right-click the Plasma panel → *Enter Edit Mode* → *Add Widgets…*
2. Find **Pomodoro** and drag it onto the panel (or click it to place it in the system tray area of your choice).
3. Leave Edit Mode.

## Usage

- **Start**: left-click the icon → click one of the three presets (55/5, 25/5, 45/15 by default; you can edit them on the settings page).
- **Panel while running**: the icon shows the remaining `mm:ss` of the Work Block or Break.
- **When a Work Block expires**: the screen is covered by the Rest overlay and the break begins instantly — media pauses, chime sounds.
- **Continue**: enabled when the break's countdown reaches zero; starts a fresh full Work Block of the current preset.
- **Skip**: mid-flow escape hatch; two clicks on purpose (arm → *Yes*). The cycle advances as if the break had run.
- **Delay break 5 minutes**: on the overlay (or *Delay* in the popup while working through a delayed break); each click adds five minutes.
- **Cut a delay short**: popup → *Start break now*.
- **Meeting**: popup → *Disable for now*; *Enable* starts a fresh block of the Default Preset. A Disable also suppresses Auto-start until the screen locks once; after the next unlock, a full Presence window starts the Default Preset again.
- **Desk Clock meeting pause**: popup → *Pause desk clock*; *Resume desk clock* continues it from the time it had left. An automatic start (Auto-start) ends the pause so the Desk Clock runs with the new Work Block; a manual start keeps it (SPEC-008).
- **Auto-start**: settings page → *Auto-start* switch and 1–60 minute window (default on, 5 minutes). It starts the Default Preset only from Idle or Disabled, never during a Work Block, Break, or the finished-break wait, and never chimes. It starts only from 06:00 local time, with no evening end, never on the rest day (Sunday, SPEC-009), and only until the Work target of the current Work Day is reached. If screen-lock detection is unavailable the switch is disabled and the hint explains why.
- **Locking the screen**: a running Work Block freezes and the Desk Clock resets to sitting; unlock resumes the Work Block with its full remaining time. A Break is never paused — real rest time away counts. The panel keeps showing the frozen `mm:ss` while paused.
- **Work apps**: settings page → *Work apps*, a comma-separated list of app ids (for example `konsole, zen`). Focused time in one of them during a Work Block counts; the hint under the field says so. Without focus detection the hint says no Work Minutes are counted.
- **Presets & Desk Clock**: the preset row in the popup starts a block. The gear opens the settings page: the starred Default Preset picker, the three preset editors (Work, Break, Large), the Desk Clock switch with its sit and stand minutes (1–240), and Auto-start. A Large value of `0` means *the automatic rule*.
- **Cycle**: counts Work Blocks per Work Day, restarting at 06:00 local time. The popup caption shows the block within the Cycle (for example "Block 2 of 4" or "Break after block 4 of 4"). Its length is config-file only (the `cycleLength` entry in the widget's config group, default 4); no UI edits it.

## State file

The widget writes `~/.local/state/pomodoro/work-today.json` (SPEC-007), replacing it atomically:

```json
{"dayKey":"2026-12-07","workedMinutes":312.5,"updatedAt":1765100000000}
```

- `dayKey` is the Work Day key (SPEC-008): the local date on which the Work Day started. A Work Day runs from 06:00 local time to the next 06:00. A reader trusts `workedMinutes` only when `dayKey` is the current Work Day's key; any other key reads as zero.
- `workedMinutes` is the current Work Day's Work Minutes to two decimals; `updatedAt` is the write time in epoch milliseconds.
- The file is written at startup, every 30 seconds while Work Minutes accrue, on a Work Day change at 06:00 (even when nothing accrues), and when the Work target is reached. It may therefore trail the widget by up to 30 seconds.

## Architecture

- All domain behavior (phases, deadlines, cycle math, presets, the Desk Clock) lives in one pure module, `plasmoid/contents/ui/pomodoro-machine.js` (no Qt/Plasma imports) — the single test seam, exercised by `tests/tst_machine.qml` via `qmltestrunner` (Qt 6):

  ```sh
  QT_QPA_PLATFORM=offscreen /usr/lib/qt6/bin/qmltestrunner -input tests/tst_machine.qml
  ```

- The break overlay is a widget-owned Wayland layer-shell surface (`org.kde.layershell`, `LayerOverlay`) per `docs/adr/0002`. Its visibility is derived from the state: break or wait content, or a due Desk Clock prompt, shows it. (The originally planned KWin-script overlay from `docs/adr/0001` was probed and found unable to return button intents on stock KWin 6.7.5 — see ADR-0002 for the evidence and the amendment.)
- Media pause uses plasma-workspace's own `org.kde.plasma.private.mpris` QML module (`Mpris2Model` → `Pause()`); the chime uses QtMultimedia (`MediaPlayer`) with the bundled `contents/sounds/pomodoro-chime.ogg` arpeggio. Both are loaded via loaders and degrade to a logged no-op if the module is unavailable.
- Work Minutes read the focused window's app id from `org.kde.taskmanager` (`TasksModel`, its active task and the `AppId` role, falling back to `AppName`) through `ActiveAppMonitor.qml`. The state file is written by `WorkStateWriter.qml` through `org.kde.plasma.plasma5support`'s executable data engine (`mkdir`, `printf`, then `mv`). Both sit behind loaders and degrade to no Work Minutes and no file, respectively.
- Presence uses `org.kde.plasma.workspace.dbus` (`SignalWatcher` + `SessionBus.asyncCall`) to observe `org.freedesktop.ScreenSaver.GetActive`/`ActiveChanged`, with a one-second poll as the safety net; if the screen saver service is absent it falls back to logind's `LockedHint` over `SystemBus` (`org.freedesktop.login1`), polled once per second. The auto-start notification is `Notifier.qml` calling `org.freedesktop.Notifications.Notify`. Both sit behind loaders and degrade to logged no-ops.

## Limitations

- **Work Minutes need focus data**: they count only when the task manager reports a focused window whose app id is in the Work apps list. Where it does not (or the module is missing), no Work Minutes count, and the settings page says so.
- **Single display**: the overlay covers the screen the compositor hands it (`ScreenFromCompositor`); no multi-monitor spreading.
- **Layer-shell attachment from the plasmashell process** is the one integration point that cannot be fully verified from a sandboxed development environment. The overlay logs whether the layer surface attached (`layerSurfaceDefined`); if attachment ever fails in practice, the window still shows but as a plain top-level window, which true-fullscreen applications may cover — that degraded mode is a known, documented fallback (ADR-0002), never a silent one.
- **Enforcement is compositor-grade, not kiosk-grade**: a determined user can still kill the plasmoid from a TTY. That is out of scope.
- Media pause is best-effort per player: it needs the player to honor MPRIS `CanControl`/`Pause`; players ignoring MPRIS are not stopped.
- The chime is bundled with the widget, so playback depends only on QtMultimedia being present; if it is not, the chime logs and skips.
- No statistics/history and no auto-resume of media (deliberately never).
- Presence is the **unlocked session**, not keyboard/mouse idle time: a screen that only blanks through DPMS without locking or activating the screen saver is not detected as away. Presence therefore continues while the screen is merely blanked but unlocked, so Auto-start can fire and a running Work Block keeps counting.
- Screen-lock observation and desktop-notification delivery are thin D-Bus adapters. The API shapes, the `GetActive` poll, and a real `Notify` call were verified on the live session; the `SignalWatcher` transition path, the logind fallback, and the notification's visual appearance remain live manual checks. The headless suite covers the machine, the card, and the monitor's retry contract, not the compositor/notification-daemon round-trip.
- A changed Desk Clock period length applies from the next period; the running period keeps its end time.
- Development of this widget happened inside a sandbox with read-only `~/.local/share`; end-to-end install verification on the real home directory is left to the user's own `kpackagetool6` run (packaging itself is verified: install/list/uninstall all pass with a redirected data home).
