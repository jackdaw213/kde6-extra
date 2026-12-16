# SPEC 008: The Work Day starts at 06:00, and Auto-start ends the Desk Clock pause

Glossary: `CONTEXT.md` ("Work Day", "Work Minute", "Work target", "Cycle", "Auto-start", "Desk Clock pause"). Related: `docs/SPEC-007-work-minutes-bridge.md` (the Work Minutes and the state file), `docs/SPEC-006-desk-clock-daily-cycle-compact-popup.md` (the Cycle and the Desk Clock). The browser extension (ScreenTimeManager, ADR-0010) also uses a day that starts at 06:00.

## Problem Statement

A day that ends at local midnight splits a late-night Work Block between two totals. The browser extension uses a day that starts at 06:00. The widget and the browser side must agree on which day a minute belongs to.

Auto-start can begin a Work Block while the Desk Clock is in its meeting pause. The posture prompts must come back with the new block.

## Solution

A **Work Day** runs from 06:00 local time to the next 06:00. Its key is the calendar date on which it started. A minute before 06:00 belongs to the previous Work Day. Work Minutes, the Work target, the Cycle count and the state file's `dayKey` all use the Work Day key. The reset is lazy. The first tick after 06:00 starts the new Work Day, even when nothing accrues. That tick rewrites the snapshot and the state file with the new key and zero minutes. A restored total from an earlier Work Day reads as zero at once.

When Auto-start fires, the operator's meeting pause ends, so the Desk Clock runs with the new Work Block. A manual start keeps the pause. Auto-start never changes the Desk Clock setting, and it never clears a due Desk prompt.

## User Stories

1. As a user, I want the Work Day to run from 06:00 to 06:00, so that work done at 01:00 counts toward the day before.
2. As a user, I want Work Minutes and the Work target to reset at 06:00, so that the new day starts when I wake.
3. As a user, I want the Cycle to restart at 06:00, so that my first Break of the morning is Break 1 and never Large.
4. As a user who wakes late, I want yesterday's total to read zero as soon as the widget runs after 06:00, so that the popup never shows yesterday's eight hours for the new day.
5. As a user, I want the state file to carry the new Work Day's key with zero minutes at 06:00, even while I am idle, locked or in Disabled, so that the browser side sees the new day at once.
6. As a user, I want Auto-start to fire from 06:05 after a day whose target I reached, so that the new day's first Work Block starts.
7. As a user, I want Auto-start to end a meeting pause of the Desk Clock, so that the posture prompts resume with the new Work Block.
8. As a user, I want a Work Block that I start by hand to keep my meeting pause, because I chose it.

## Scenarios

The Work Day scenarios are in `features/pomodoro.feature`.

## Implementation Decisions

- **Work Day (pure).** `plasmoid/contents/ui/pomodoro-machine.js` provides `workDayBoundary(y, m, d)` (local 06:00, built with the `Date` constructor, so DST days are correct), `workDayStart(ms)` (the latest local 06:00 at or before `ms`), `workDayKey(ms)` (`dayKey(workDayStart(ms))`) and `workDayChanged(prevKey, ms)`. The 06:00 comes from `WORKING_HOURS_START_MIN` (360), the constant that the Working hours also use.
- **`dayKey` is a formatter only.** It formats a calendar date and is called only by `workDayKey`. No rule compares calendar dates.
- **Uses.** `accrueWork` compares and resets the total with `workDayChanged`. Its accrual floor is `workDayStart(t)`, so a block that runs across 06:00 credits its later part to the new Work Day. `workTargetReached` and `workInfo` compare with `workDayKey(now)`. `cycleInfo` and `enterBreak` use the Work Day key for `cycleDay`. The state file's `dayKey` is `Machine.workDayKey(now)`.
- **Day change in `main.qml`.** A day change is detected with `Machine.workDayChanged(before.workDay, now)`. It fires on the first tick after 06:00. The tick accrues in every phase (Idle, Break, wait, locked and Disabled), so the tick rewrites the snapshot and the file with the new key and zero minutes, whether or not anything accrues.
- **Catch-up.** The reset is lazy. It happens at the first tick after the boundary, including after sleep, a late wake-up or a plasmashell restart. A restored snapshot from an earlier Work Day reads as zero in `workInfo`. `workTargetReached` is false before any accrual, because both functions compare the stored key with `workDayKey(now)`.
- **Working hours.** Auto-start fires from 06:00 until the current Work Day's target is reached (SPEC-004). Before 06:00 it never fires. From 06:00 on, the target is judged against the new Work Day's key, so yesterday's total never blocks it.
- **Cycle.** A Break before 06:00 counts in the previous Work Day's Cycle, so the fourth Break before 06:00 is Large. The first Break after 06:00 is Break 1 of the new Cycle.
- **Auto-start and the Desk Clock (SPEC-006).** `presenceTick` clears `deskUserPaused` on the machine it returns, after `enterWork`. `deskSync` then starts the Desk Clock with the frozen remainder, or with a full sitting period. `deskEnabled` is not changed. A due prompt is not changed either: it stays due and holds the countdown. `startPreset` keeps the pause.
- **Snapshot and state file.** The snapshot fields keep their names. `workDay` and `cycleDay` hold Work Day keys. The state file's `dayKey` is the Work Day key (SPEC-007). The bridge does not change.

## Testing Decisions

- **Machine.** `tests/tst_machine.qml` covers the Work Day keys at 05:59 and 06:00, the month and year edges, `workDayStart` before and after 06:00, DST days, an accrual split at 06:00, a block that starts at 01:00 and counts for the previous Work Day, a target of yesterday that does not block Auto-start at 06:05, a restore after a late wake-up that reads zero before any accrual, the state-file key, the Cycle restart at 06:00, the write decision (`workDayChanged`), the first tick after 06:00 in the Idle, locked and Disabled states, and the Desk Clock rules (the cleared pause, the Desk Clock switched off, a due prompt kept, a manual start that keeps the pause).
- **Time zones.** All instants come from `localOn` or `atLocal`, with no 24-hour arithmetic. The suite passes in several zones, including zones with half-hour, 45-minute and southern DST offsets.
- **Adapters.** `main.qml` writes the file through `workDayChanged` and the result of `accrueWork`. `WorkStateWriter` is not in the gate (SPEC-007).
