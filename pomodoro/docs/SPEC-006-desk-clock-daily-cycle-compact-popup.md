# SPEC 006: Cycle per Work Day, Desk Clock and compact popup

Glossary: `CONTEXT.md` ("Cycle", "Desk Clock", "Desk Clock pause", "Preset", "Default Preset"). Related: `docs/SPEC-002-presets-card-desk-chime.md` (preset card, Desk prompt overlay, chime), `docs/SPEC-008-day-starts-0600.md` (the Work Day).

## Problem Statement

The Cycle must restart each Work Day, so that a Large Break never carries over from the day before. A sit and stand reminder must run on its own clock while the computer is in use. The panel must show the Work clock only. The popup must be compact.

## Solution

- The Cycle counts Work Blocks per Work Day. It restarts at 06:00 (SPEC-008).
- The Desk Clock is a separate clock. It runs in 40-minute sitting periods and 20-minute standing periods. It asks for a posture switch when a period ends. It has its own meeting pause, separate from Disable for now.
- The main page of the popup is compact. The settings page is taller, and each page has its own height.

## User Stories

1. As a user, I want the Cycle to restart each Work Day, so that a Large Break never comes after the first Work Block of the morning.
2. As a user, I want a Desk Clock that runs whenever the computer is in use: 40 minutes sitting, then 20 minutes standing, then repeat.
3. As a user, I want a Desk Clock pause for meetings, separate from Disable for now.
4. As a user, I want the panel to show the Work clock only.
5. As a user, I want a compact popup whose main page is short, and a settings page that is taller.

## Scenarios

The Cycle, Desk Clock and popup scenarios are in `features/pomodoro.feature`.

## Implementation Decisions

### Cycle

- `cycleDay` holds the Work Day key (`YYYY-MM-DD`) of the last counted Break. An empty value means unknown.
- A Break that starts on a different Work Day is Break 1 of the new Cycle. The count restarts before that Break is added. Later Breaks of the same Work Day count up.
- `cycleInfo(state, now)` returns `blockNo` (the number of the Work Block that is running or runs next), `cycleLength`, and `largeNext` (true when the Break after that block is Large).
- `cycleDay` is persisted. On restore, a string is kept and any other value becomes empty.

### Desk Clock

- Config keys: `deskReminderEnabled` (bool, default true; the switch for the Desk Clock), `deskSitMinutes` (int, default 40) and `deskStandMinutes` (int, default 20). The settings page accepts 1 to 240 minutes for each period. A hostile stored value falls back to the default.
- State: `deskPosture` (`"sit"` or `"stand"`), `deskDeadline` (epoch ms while the clock runs, 0 while frozen), `deskRemainingMs` (frozen time; 0 means a full period of the current posture), `deskDue` (the posture prompt is up) and `deskUserPaused` (the meeting pause, persisted).
- The prompt asks for the posture opposite to `deskPosture`.
- The clock runs when all hold: the Desk Clock is enabled; it is not in its meeting pause; the screen is not locked; and the phase is idle, a Work Block or Disabled. A Break and the finished-break wait freeze it, and it keeps the remaining time. Disable for now does not stop it.
- One function, `deskSync(state, now)`, applies these rules after every intent and every tick. When the Desk Clock is disabled, it clears all Desk Clock state. When it runs and has no deadline, it starts a period. When it stops running, it stores the remaining time. When a running period reaches its end, `deskDue` becomes true, the deadline clears, and a `chime` effect plays. A due prompt holds the clock until it is acknowledged.
- `deskAck` ("Done — I switched") works only while a prompt is due. It switches the posture, clears the prompt and starts the new period when the clock runs.
- `screenLocked` resets the Desk Clock to sitting. It clears a due prompt and the remaining time. On unlock, the Desk Clock starts a full sitting period.
- `deskPause` sets `deskUserPaused`. It also clears a due prompt, and the posture stays the same. `deskResume` clears the pause, and the Desk Clock continues from its frozen time.
- A prompt that is due when a Break starts stays due. It shows again after the Break.
- On restore after a restart, the Desk Clock starts a fresh sitting period. The meeting pause is kept.
- `deskInfo(state, now)` gives the popup its values: enabled, posture, running, pause state, due state and remaining time.
- The overlay shows the Desk prompt while `deskDue` is true and no Break or wait is up (SPEC-002).

### Presets

- The three presets, their storage and their editing are in SPEC-002. `defaultWorkPreset` selects the Default Preset. Presets cannot be added or deleted.

### Popup

- The popup height follows the visible page. The main page is compact. The settings page is taller. A short host window scrolls. A page switch resets the scroll position to the top.
- The main page, from top to bottom:
  1. A header row with the status ("Work 42:13", "Break 04:10", "Idle", "Break finished", "Disabled") and the gear button at the top right.
  2. A caption with the Cycle text, for example "Block 2 of 4". The text "large break next" is added when the next Break is Large.
  3. The line "Worked today h:mm / 8:00" (SPEC-007).
  4. One row of three preset buttons. The star marks the Default Preset. A click starts that preset's Work Block. The buttons are disabled while a Work Block times or a Break runs.
  5. The action row. While working, it has "Start break now" and "Delay 5 min" (Delay only while a Break is pending). It also has "Disable for now" or "Enable". Start break now and the Disable or Enable button have the same width and font.
  6. The Desk row, shown when the Desk Clock is enabled. It shows the Desk text ("Sitting · stand in 22:41", "Standing · sit in 04:05", "Desk clock paused" or "Desk clock waits for the break to end") and a "Pause desk clock" or "Resume desk clock" button.
- The settings page holds: the default preset picker (three buttons); three editor rows for Work, Break and Large; the Desk Clock section (the switch, the sit minutes and the stand minutes, and a short hint); the Auto-start section (SPEC-003); and the Work apps field (SPEC-007).
- The compact panel representation shows the Work clock only.

## Testing Decisions

- The machine tests cover: the Cycle reset at a new Work Day (a Break there is Break 1, never Large; a Break on the same day keeps counting; a snapshot without `cycleDay` resets on its next Break); `cycleInfo`; the Desk Clock in Idle, Work and Disabled; the freeze in a Break and in the wait, with the resume; the meeting pause and its resume; the sit, prompt, acknowledge, stand, prompt, acknowledge cycle; the reset at a lock; the switch off; hostile minutes; a prompt due at Break start that shows after the Break; and the preset normalization.
- The card test (`tests/tst_full.qml`) covers the layout of each page, the Desk row and its pause button, the settings sections, and the config writes.

## Out of Scope

- Desk Clock periods that differ by posture within a period.
- Desk Clock timing during a Break.
- A Desk Clock sound that differs from the chime.
- Any check of which posture the user is in. The prompt only asks for a switch.
