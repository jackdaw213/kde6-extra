# SPEC 002: Preset card, Desk prompt and chime

Glossary: `CONTEXT.md`. Base spec: `docs/SPEC.md`. Desk Clock timing: `docs/SPEC-006-desk-clock-daily-cycle-compact-popup.md`.

## Problem Statement

Presets must be edited where they are used, in the popup card. A separate dialog is too far away. The Break-start alarm was too harsh and rang too long.

## Solution

The popup card shows the three presets in one row. Each preset has Work, Break and Large minutes. The starred preset is the Default Preset. The card edits all three presets. Presets cannot be added or deleted. The chime is a soft piano arpeggio of about 2.6 seconds. It plays at Break start and when a Desk prompt appears. A Desk prompt is an overlay with one button. A due Break always has priority over a Desk prompt.

## User Stories

1. As a user, I want the three presets in one row in the popup card, so that a rhythm is one click away.
2. As a user, I want to edit the Work, Break and Large minutes of each preset in the card, so that I need no other dialog.
3. As a user, I want each preset labeled by its minutes ("55/5"), so that I never type a name.
4. As a user, I want to mark any preset as the Default Preset, so that Enable and Auto-start use the rhythm I choose.
5. As a user, I want a click on a preset to start its Work Block at once.
6. As a user, I want a soft chime at Break start and when a Desk prompt appears, so that the sound is pleasant and I still notice it.
7. As a user, I want a due Break to win over a Desk prompt, so that enforced rest is never blocked by a posture prompt.
8. As a user, I want one button on the Desk prompt, "Done — I switched", so that acknowledging takes one action.

## Scenarios

The preset and card scenarios are in `features/pomodoro.feature`.

## Implementation Decisions

- **Storage.** The config key `workPresets` holds a JSON array of exactly three objects: `workMin`, `breakMin` and an optional `largeBreakMin`. The config key `defaultWorkPreset` (0 to 2, default 0) selects the Default Preset. The seeds are 55/5, 25/5 and 45/15. A missing or invalid entry is replaced by its seed at the same index.
- **Derived labels.** A label is `derivedLabel(workMin, breakMin)`, for example "55/5". No name field exists. The card shows the derived label everywhere.
- **Large Break per preset.** The card's Large spin box goes from 0 to 600. Zero means the automatic rule (`largeBreakMinutes`): a Break of up to 6 minutes gives a Large Break of 20 minutes, 7 to 12 gives 30, and 13 or more gives 40. The card stores an explicit value only when it is above zero. Committing zero removes a stored value. An explicit value in a hand-edited config still wins.
- **Card layout.** The main page shows the preset row, with the star on the Default Preset. Each preset button is disabled while a Work Block is timing or a Break runs. The settings page has the default picker and three editor rows (Work, Break, Large). Each row fits on one line. The page layout is in SPEC-006.
- **Chime.** The file `plasmoid/contents/sounds/pomodoro-chime.ogg` is a soft piano-like arpeggio of about 2.6 seconds: three ascending notes, a soft attack and an exponential decay. `Chimer.qml` plays it through QtMultimedia `MediaPlayer`. When QtMultimedia is missing, the chime logs a message and skips. The chime does not play at Auto-start (SPEC-003).
- **Desk prompt.** The overlay has two modes. The Break content has priority. In prompt mode, the title is "Time to stand up" while sitting, or "Time to sit down" while standing. The text is "Change your desk height." The one button is "Done — I switched", which sends `deskAck`. The prompt timing is in SPEC-006.

## Testing Decisions

- The machine tests cover the preset normalization, the derived labels, the explicit Large rule, the Default Preset, and the precedence of a Break over a Desk prompt.
- The card test (`tests/tst_full.qml`) covers the three-cell row with the star, the writes of the three-entry JSON, the Large spin box limits, and the default picker.
- The gate checks the chime file: it exists, decodes, and lasts 2 to 3 seconds. Audibility is a manual check (`TODOs.md`).

## Out of Scope

- Reordering presets, naming presets, and more than three presets.
- A separate configuration dialog.
- Per-posture Desk intervals and a second Desk chime melody.
