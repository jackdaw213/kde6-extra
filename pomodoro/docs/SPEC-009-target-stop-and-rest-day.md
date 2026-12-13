# SPEC 009: The Work target stops the block at once, and Sunday is a rest day

Status: ready-for-agent
Glossary: `CONTEXT.md` ("End-of-day stop", "Work target", "Auto-start", "Working hours", "Rest day") · Amends: `docs/SPEC-005-end-of-day-stop.md` and `docs/SPEC-007-work-minutes-bridge.md` (the stop is immediate), `docs/SPEC-004-working-hours-auto-start.md` as amended by SPEC-008 (the Working hours gate excludes the rest day) · Builds on: `docs/SPEC-008-day-starts-0600.md` (the Work Day that is the rest day)

## Problem Statement

When the Work target is reached during a Work Block, the block runs to its normal end before the day stops. I want the timer to stop as soon as the target is reached.

I also want Sunday to be a day off. The timer must not start by itself on Sunday, and a block that is still running when Sunday begins must stop.

## Solution

The Work Block in which the Work target is reached stops on the first tick after the target instant, within one second. It does not run to its end. No Break starts, and the timer goes Idle, as SPEC-005 and SPEC-007 describe.

The rest day is the Work Day that starts on a Sunday at 06:00 local time and ends at the next Monday 06:00 (SPEC-008). On its first tick, any running Work Block, Break or finished-break wait stops, and the timer goes Idle with a notification ("Sunday — Pomodoro off."). Auto-start never fires on the rest day. Its Presence window stays open, so it fires at Monday 06:00 if the session is still unlocked. A block the user starts by hand on Sunday runs normally. The Desk Clock keeps its behavior.

## User Stories

1. As a user, I want a Work Block to stop as soon as my eight hours are done, so that no Break or extra block follows a finished day.
2. As a user, I want a block I start by hand after the target to run normally, so that working late is never obstructed.
3. As a user, I want Sunday to be a rest day, so that the timer does not start on its own.
4. As a user, I want a notification when Sunday begins, so that I know why the timer stopped.
5. As a user, I want a block I start by hand on Sunday to run normally, so that the rest day never blocks my own choice.
6. As a user, I want Auto-start to work again from Monday 06:00 without any action, so that the week starts as usual.
7. As a user, I want the Desk Clock to behave the same on Sunday, so that the rest day turns off only the Pomodoro.

## Scenarios

See "End-of-day stop (SPEC-005, judged by the Work target under SPEC-007)" and "Sunday is a rest day (SPEC-009)" in `features/pomodoro.feature`.

## Implementation Decisions

- **Machine (pure, the test seam).** `plasmoid/contents/ui/pomodoro-machine.js` holds both rules. The host adds only the effect routing and the persistence.
- **Immediate stop.** At each tick, an unpaused Work Block whose Work target instant falls inside the phase ends the day at `min(now, deadline)`: the earlier of the tick and the block's own end. It is judged by the existing `crossedEndOfDay`. The end-of-day check runs before the expiry check, so a block that expired during a sleep still stops at its deadline. The accrual step records the target instant before the tick, so the next tick stops the block.
- **Breaks and holds.** The Break guard stays. A Break that contains the target instant ends the day at its end. `startBreakNow` and `delayBreak` keep their rules. A delayed block keeps its start, so its first tick ends the day.
- **Pause.** A paused Work Block never stops while it is paused. A target reached before a lock stops the block on the first tick after the resume (the resumed block keeps its start, SPEC-007).
- **Manual block after the stop.** A block started by hand after the target has a later start, so the rule is off for it (SPEC-005). It runs with its Break and its wait.
- **Rest day (pure).** `isRestDay(ms)` is `new Date(workDayStart(ms)).getDay() === REST_DAY_WEEKDAY`, where `REST_DAY_WEEKDAY` is 0 (Sunday). The rest day is the Work Day of SPEC-008 that started on a Sunday.
- **Working hours.** `inWorkingHours` also requires `!isRestDay(now)`. A refused tick leaves the Presence window open, so Monday 06:00 fires when the window has elapsed.
- **Once per rest day.** The state field `restDayStopKey` (String, `""` in `initialState`) holds the Work Day key of the rest day already handled. At the very start of `tick`, when `isRestDay(now)` and the key differs from `workDayKey(now)`, the rest-day rule runs and sets the key. The old cascade does not run for it.
  - A Work Block (paused or not), Break or finished-break wait lands on Idle through `endOfDay`, the same landing as the end-of-day stop. Effects are `[hideOverlay]` (Break or wait only), then `notifyRestDay`.
  - Idle and Disabled only record the key. Their phase is unchanged, and the rule adds no effects.
  - In both cases the Desk Clock is synced to `now`, as every intent is. The rule writes no Desk Clock fields.
- **Manual starts.** `startPreset`, `enable` and the other manual intents stay allowed on the rest day. The key is set once, so a manual block runs normally after the first tick of the rest day.
- **Persistence.** The snapshot gains `restDayStopKey`. Restore accepts a string matching `YYYY-MM-DD` and reads anything else as `""`. A change of the key counts as a change, so the tick that sets it persists it. A restart on the rest day keeps the key, so a block started by hand that day is not stopped again.
- **Notification.** `Notifier.notifyRestDay()` sends "Sunday — Pomodoro off." with the body "Sunday is a rest day. Auto-start stays off until Monday 06:00." Main routes the `notifyRestDay` effect to it beside `notifyEndOfDay`.
- **Work Minutes.** SPEC-007 and SPEC-008 apply unchanged. A block that runs into Sunday 06:00 credits Work Minutes up to its stop, as at any day change.
- **Known edge.** The first tick of the rest day sets the key. A manual start made after 06:00 but before that tick is stopped by it. The heartbeat is one second, so this window lasts at most one second.

## Testing Decisions

- **Machine.** `tests/tst_machine.qml`:
  - the `test_target_*` cases, converted to the immediate stop (`test_target_reachedInsideBlock_stopsOnTheNextTick`, `test_target_pausedBlockReachedBeforeTheLock_endsTheDayOnResume`, the restored-snapshot and delay cases, the desk prompt case), plus `test_target_pausedBlockWithTheTargetReached_doesNotStopWhilePaused` and `test_target_manualBlockAfterTheStop_runsItsFullLength`;
  - the `test_restDay_*` cases: `isRestDay`, Auto-start refused on Sunday and at Monday 05:59, Auto-start on Saturday, a Saturday block stopped at Sunday 06:00 with the notice, the 05:59:59 boundary, Break and wait landing on Idle with the overlay hidden, a paused block stopped with its pause cleared, the key set once on Idle, Disabled staying Disabled, a manual start after the key, and the Desk Clock left running.
- **Timezone independence.** All instants are built with `localOn` or `atLocal` on explicit dates, so the suite passes under zones with southern DST and half-hour offsets.
- **Host.** `main.qml` persistence and the `notifyRestDay` route follow the existing adapters and are not in the gate.

## Out of Scope

- A configurable rest day, or a set of rest days.
- A rest-day total or any history of rest days.
- A change to the Work target or to the 06:00 Work Day boundary.
- Closing the one-second window in which a manual start before the first tick of the rest day is stopped (see Known edge).
