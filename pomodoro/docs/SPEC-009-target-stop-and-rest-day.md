# SPEC 009: The Work target stops the block at once, and Sunday is a rest day

Glossary: `CONTEXT.md` ("End-of-day stop", "Work target", "Auto-start", "Working hours", "Rest day"). Related: `docs/SPEC-005-end-of-day-stop.md`, `docs/SPEC-007-work-minutes-bridge.md`, `docs/SPEC-004-working-hours-auto-start.md`, and the Work Day in `docs/SPEC-008-day-starts-0600.md`.

## Problem Statement

The timer must stop as soon as the Work target is reached. It must not run on to the end of the Work Block.

Sunday is a day off. The timer must not start by itself on Sunday, and a block that is still running when Sunday begins must stop.

## Solution

The Work Block in which the Work target is reached stops on the first tick after the target instant, within one second. It does not run to its end. No Break starts, and the timer goes idle (SPEC-005, SPEC-007).

The rest day is the Work Day that starts on a Sunday at 06:00 local time and ends at the next Monday 06:00 (SPEC-008). On its first tick, any running Work Block, Break or finished-break wait stops, and the timer goes idle with a notification ("Sunday — Pomodoro off."). Auto-start never fires on the rest day. Its Presence window stays open, so it fires at Monday 06:00 if the session is still unlocked. A block the user starts by hand on Sunday runs normally. The Desk Clock behaves the same as on other days.

## User Stories

1. As a user, I want a Work Block to stop as soon as my target is reached, so that no Break or extra block follows a finished day.
2. As a user, I want a block that I start by hand after the target to run normally, so that working late is never obstructed.
3. As a user, I want Sunday to be a rest day, so that the timer does not start on its own.
4. As a user, I want a notification when Sunday begins, so that I know why the timer stopped.
5. As a user, I want a block that I start by hand on Sunday to run normally, so that the rest day never blocks my own choice.
6. As a user, I want Auto-start to work again from Monday 06:00 without any action, so that the week starts as usual.
7. As a user, I want the Desk Clock to behave the same on Sunday, so that the rest day turns off only the Pomodoro.

## Scenarios

The immediate-stop and rest-day scenarios are in `features/pomodoro.feature`.

## Implementation Decisions

- **Machine (pure, the test seam).** `plasmoid/contents/ui/pomodoro-machine.js` holds both rules. The host adds only the effect routing and the persistence.
- **Immediate stop.** On each tick, an unpaused Work Block whose Work target instant falls inside the block ends the day at `min(now, deadline)`. That is the earlier of the tick and the block's own end. The test is `crossedEndOfDay` (SPEC-005). The end-of-day check runs before the expiry check, so a block that expired during a sleep still stops at its deadline. The accrual step records the target instant before the tick, so the next tick stops the block.
- **Breaks.** A Break that contains the target instant ends the day at its end (SPEC-005). `startBreakNow` and `delayBreak` keep their rules. A delayed block keeps its start, so its first tick ends the day.
- **Pause.** A paused Work Block does not stop while it is paused. A target reached before a lock stops the block on the first tick after the resume. The resumed block keeps its start (SPEC-007).
- **Manual block after the stop.** A block started by hand after the target has a later start, so the rule does not apply to it (SPEC-005). It runs with its Break and its wait.
- **Rest day (pure).** `isRestDay(ms)` is `new Date(workDayStart(ms)).getDay() === REST_DAY_WEEKDAY`, where `REST_DAY_WEEKDAY` is 0 (Sunday). The rest day is the Work Day (SPEC-008) that started on a Sunday.
- **Working hours.** `inWorkingHours` also requires `!isRestDay(now)` (SPEC-004). A refused tick leaves the Presence window open, so Monday 06:00 fires when the window has elapsed.
- **Once per rest day.** The state field `restDayStopKey` (String, empty in `initialState`) holds the Work Day key of the rest day that was already handled. At the start of `tick`, when `isRestDay(now)` is true and the key differs from `workDayKey(now)`, the rest-day rule runs and sets the key. The normal sequence does not run in that case.
  - A Work Block (paused or not), a Break or the finished-break wait lands on Idle through `endOfDay`, the same landing as the end-of-day stop. The effects are `hideOverlay` (for a Break or a wait only) and then `notifyRestDay`.
  - Idle and Disabled only record the key. Their phase is unchanged, and the rule adds no effects.
  - In both cases, the Desk Clock syncs to `now`, as it does for every intent. The rule itself writes no Desk Clock fields.
- **Manual starts.** `startPreset`, `enable` and the other manual intents stay allowed on the rest day. The key is set once, so a manual block runs normally after the first tick of the rest day.
- **Persistence.** The snapshot holds `restDayStopKey`. On restore, a string that matches `YYYY-MM-DD` is kept and any other value becomes empty. A change of the key counts as a change, so the tick that sets it persists the key. A restart on the rest day keeps the key, so a block started by hand that day is not stopped again.
- **Notification.** `Notifier.notifyRestDay()` sends "Sunday — Pomodoro off." with the body "Sunday is a rest day. Auto-start stays off until Monday 06:00." The `notifyRestDay` effect goes to it, next to `notifyEndOfDay`.
- **Work Minutes.** SPEC-007 and SPEC-008 apply unchanged. A block that runs into Sunday 06:00 credits its Work Minutes up to its stop, as at any day change.
- **Known edge.** The first tick of the rest day sets the key. A manual start that is made after 06:00 but before that tick is stopped by it. The heartbeat is one second, so this window lasts at most one second.

## Testing Decisions

- **Machine.** `tests/tst_machine.qml` covers:
  - the immediate stop: a target reached inside a block stops on the next tick; a paused block that reached the target before the lock ends the day on resume; a restored snapshot and a Delay follow the same rule; a paused block with the target reached does not stop while paused; a manual block after the stop runs its full length; the Desk prompt case;
  - the rest day: `isRestDay`; Auto-start refused on Sunday and at Monday 05:59; Auto-start allowed on Saturday; a Saturday block stopped at Sunday 06:00 with the notice; the 05:59:59 boundary; a Break and a wait that land on Idle with the overlay hidden; a paused block stopped with its pause cleared; the key set once on Idle; Disabled staying Disabled; a manual start after the key is set; and the Desk Clock left running.
- **Time zones.** All instants come from `localOn` or `atLocal` on explicit dates. The suite passes in zones with southern DST and half-hour offsets.
- **Host.** The persistence in `main.qml` and the `notifyRestDay` route follow the existing adapters. They are not in the gate.

## Out of Scope

- A configurable rest day, or a set of rest days.
- A rest-day total, or a history of rest days.
- A change to the Work target or to the 06:00 Work Day boundary.
- Closing the one-second window in which a manual start before the first tick of the rest day is stopped (see the known edge).
