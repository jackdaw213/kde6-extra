# SPEC 008: The Work Day starts at 06:00, and Auto-start starts the Desk Clock

Status: ready-for-agent
Glossary: `CONTEXT.md` ("Work Day", "Work Minute", "Work target", "Cycle", "Auto-start", "Desk Clock pause") · Amends: `docs/SPEC-007-work-minutes-bridge.md` (the day is the Work Day, and `dayKey` is its key) and `docs/SPEC-006-desk-clock-daily-cycle-compact-popup.md` (the Cycle's day key) · Consumer: ScreenTimeManager ADR-0010 "Feed Day starts at 06:00" (branch `feat/six-am-day-boundary`), which reads `~/.local/state/pomodoro/work-today.json`.

## Problem Statement

The widget's day ends at local midnight. Work Minutes, the Work target and the Cycle all reset at 00:00, and the state file's `dayKey` is the calendar date. For me the day ends at 06:00: work done at 01:00 belongs to the day before, and a Work Block running across midnight is split between two totals. The browser extension already treats its Feed Day as starting at 06:00, so the two sides disagree on which day a minute belongs to.

Separately, a Desk Clock left in the meeting pause stays frozen when Auto-start later begins a Work Block, so the posture reminders do not come back with the new block.

## Solution

A **Work Day** runs from 06:00 local time to the next 06:00. Its key is the calendar date on which it started. A minute before 06:00 belongs to the previous Work Day. Work Minutes, the Work target, the Cycle count and the state file's `dayKey` all use the Work Day key. The reset stays lazy: the first tick after 06:00 starts the new Work Day, even when nothing accrues, and it rewrites the snapshot and the state file with the new key and zero minutes. A restored total from an earlier Work Day reads zero at once.

When Auto-start fires, the operator's meeting pause ends, so the Desk Clock runs with the new Work Block. A manual start keeps the pause. Auto-start still never changes the Desk Clock setting, and it never clears a due switch prompt.

## User Stories

1. As a user, I want the Work Day to run from 06:00 to 06:00, so that work done at 01:00 counts toward the day before.
2. As a user, I want Work Minutes and the Work target to reset at 06:00, not at midnight, so that the new day starts when I wake.
3. As a user, I want the Cycle to restart at 06:00, so that my first Break of the morning is Break 1 and never Large.
4. As a user who wakes late, I want yesterday's total to read zero as soon as the widget runs after 06:00, so that the popup never shows yesterday's eight hours for the new day.
5. As a user, I want the state file to carry the new Work Day's key with zero minutes at 06:00, even while I am idle, locked or in Disabled, so that the browser side sees the new day at once.
6. As a user, I want Auto-start to fire at 06:05 after a day whose target I reached, so that the new day's first Work Block starts.
7. As a user, I want Auto-start to start the Desk Clock after a meeting pause, so that the posture reminders resume with the new Work Block.
8. As a user, I want a Work Block I start by hand to keep my meeting pause, since I chose it.

## Scenarios

See "Work Day starts at 06:00 (SPEC-008)" in `features/pomodoro.feature`, and the amended "The Cycle restarts each Work Day at 06:00" and "The Work Minutes start from zero each Work Day" scenarios.

## Implementation Decisions

- **Work Day (pure).** `plasmoid/contents/ui/pomodoro-machine.js` adds `workDayBoundary(y, m, d)` (local 06:00 built with the `Date` constructor, so DST days hold), `workDayStart(ms)` (the latest local 06:00 at or before `ms`), `workDayKey(ms)` (`dayKey(workDayStart(ms))`) and `workDayChanged(prevKey, ms)`. The 06:00 comes from `WORKING_HOURS_START_MIN` (360), the one constant the Working hours already use.
- **`dayKey` is only a formatter.** It is kept as the calendar-date formatter and is called only by `workDayKey`. No rule compares calendar dates. `localMidnight` is removed.
- **Uses.** `accrueWork` compares and resets the total on `workDayChanged`, and its accrual floor is `workDayStart(t)`, so a block that runs across 06:00 credits its later part to the new Work Day. `workTargetReached` and `workInfo` compare with `workDayKey(now)`. `cycleInfo` and `enterBreak` use the Work Day key for `cycleDay`. The state file's `dayKey` is `Machine.workDayKey(now)` (`main.qml`).
- **Day change in `main.qml`.** The snapshot and state-file write on a day change uses `Machine.workDayChanged(before.workDay, now)`. It fires on the first tick after 06:00, because the tick accrues in every phase (Idle, Break, wait, locked, Disabled). That tick rewrites both the snapshot and the file with the new key and zero minutes, whether or not anything accrues.
- **Catch-up.** The reset is lazy and happens on the first tick after the boundary, including after sleep, a late wake-up or a plasmashell restart. A restored snapshot from an earlier Work Day reads zero in `workInfo` and `workTargetReached` is false before any accrual, because both compare the stored key with `workDayKey(now)`.
- **Working hours.** Unchanged: Auto-start may fire from 06:00 until the current Work Day's target is reached. Before 06:00 it never fires. From 06:00 on, the target is judged against the new Work Day's key, so yesterday's total never blocks it.
- **Cycle.** A Break before 06:00 counts in the previous Work Day's Cycle, so the fourth Break before six is Large. The first Break after six is Break 1 of the new Cycle.
- **Auto-start and the Desk Clock (Part B).** `presenceTick` clears `deskUserPaused` on the machine it returns, after `enterWork`. `deskSync` then starts the Desk Clock with the frozen remainder, or a full sit period. `deskEnabled` is untouched, and so is `deskDue` (a due prompt stays due and holds the countdown). `startPreset` keeps the pause.
- **Transition.** Snapshots from before this change carry calendar-date keys. A snapshot whose key already equals the current Work Day key keeps its total. Minutes that an older build credited between 00:00 and 06:00 may therefore count toward the new Work Day once. Nothing is corrected.
- **Snapshot and state-file contract.** The snapshot fields are unchanged. `workDay` and `cycleDay` now hold Work Day keys. The state file's `dayKey` is the Work Day key (SPEC-007 amended, see its State-file contract). No bridge change.

## Testing Decisions

- **Machine.** `tests/tst_machine.qml`, the `test_workDay_*` cases and the Auto-start Desk Clock cases: the 05:59 and 06:00 keys, month and year edges, `workDayStart` before and after 06:00, DST days, the split of an accrual at 06:00, a block that starts at 01:00 and counts for the previous Work Day, the target of yesterday not blocking Auto-start at 06:05, a late-wake restore that reads zero before any accrual, the state-file key, the Cycle restarting at 06:00, the write decision (`workDayChanged`) and the first tick after 06:00 on Idle, locked and Disabled states, and the Desk Clock rules (cleared pause, Desk Clock off, a due prompt kept, a manual start keeps the pause).
- **Midnight-era tests.** Tests that assumed a midnight boundary were moved to 06:00 (`test_work_countsOnlySince0600_notSinceMidnight`, the `workInfo` test, the target-day test). The `workDayOn(y, m, d)` helper builds the Work Day key of a calendar date from its noon.
- **Timezone independence.** All instants are built with `localOn` or `atLocal` (local constructors, no 24 h arithmetic). The suite passes under several zones with half-hour, 45-minute and southern DST offsets.
- **Adapters.** `main.qml`'s write is covered through `workDayChanged` and the pure `accrueWork` result. `WorkStateWriter` is not in the gate, as in SPEC-007.

## Out of Scope

- The extension side (ScreenTimeManager ADR-0010) and the bridge, which needs no change.
- A configurable day boundary (the constant stays 06:00).
- A history of Work Days. Only the current Work Day's total is kept.
- Re-keying old snapshots beyond the one-time transition above.
- Not decided: a Work Block that reaches the Work target before 06:00 and runs past it. The target resets at 06:00, so that block ends with an ordinary Break, not the End-of-day stop. Whether it should stop is left open (see the End-of-day stop in `CONTEXT.md`).
