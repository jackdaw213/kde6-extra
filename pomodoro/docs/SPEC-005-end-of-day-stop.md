# SPEC 005: End-of-day stop at 17:00

> **Amended by SPEC-007** (`docs/SPEC-007-work-minutes-bridge.md`): the stop no longer triggers at 17:00.
> The phase in which the day's **Work target** (8 h of Work Minutes) is reached is the day's last. Everything
> else stands: a Work Block ends with no Break, a Break ends to Idle with no finished-break wait, a block
> started by hand after the target runs normally, and the stop holds across sleep, lock and restart.
> The 17:00 mechanics below (`WORKING_HOURS_END_MIN`, `crossedEndOfDay` on 17:00, the 48 h guard, the
> resume-as-fresh-phase rule) are superseded. The notification now reads "8 hours done — Pomodoro stopped."
>
> **Amended by SPEC-009** (`docs/SPEC-009-target-stop-and-rest-day.md`): the block in which the Work target is reached
> stops on the first tick after the target instant. It no longer runs to its normal end. Where the text below says
> "runs to its normal end", read "stops at once".

Status: ready-for-agent
Glossary: `CONTEXT.md` ("End-of-day stop", "Working hours") · Related: `docs/SPEC-004-working-hours-auto-start.md`

## Problem Statement

The timer keeps cycling through Breaks and waits into the evening. I want it to stop on its own at 17:00 without cutting off what I am doing.

## Solution

The phase that is running when the local clock crosses 17:00 is the day's last phase. It runs to its normal end, then the timer goes idle: after a Work Block no Break starts; after a Break there is no finished-break wait and the overlay is hidden. A notification ("Workday over — Pomodoro stopped.") says the timer stopped. The rule is only about a phase that crosses 17:00: a block started by hand after 17:00 (e.g. 18:00) runs normally, with Breaks and waits, until a phase crosses the next 17:00. This reverses SPEC-004's "clipping" exclusion only for the *end of the phase* — nothing is ever clipped.

## User Stories

1. As a user, I want a Work Block running at 17:00 to finish, so that I am never cut off mid-task.
2. As a user, I want no Break to follow that block, so that I can leave.
3. As a user, I want a Break running at 17:00 to finish and then drop to idle instead of waiting on Continue, so that no overlay is left on my screen.
4. As a user, I want a block I start by hand after 17:00 to behave normally, so that working late is never obstructed.
5. As a user, I want a notification when the timer stops, so that I know it was deliberate.
6. As a user, I want the stop to hold across sleep, lock and restart, so that it does not depend on the widget being awake at 17:00.

## Scenarios

See "End-of-day stop (SPEC-005)" in `features/pomodoro.feature`.

## Implementation Decisions

- Pure state-machine rule in `pomodoro-machine.js`, the one test seam. New state field `phaseStartedAt` (epoch ms): set by `enterWork` (now), `enterBreak` (its anchor instant); cleared to 0 by idle, wait, disabled and the end-of-day stop. `0` = unknown (legacy snapshot) → the rule is off for that phase and behavior is the old one. Persisted in the main.qml snapshot like the other fields.
- A resumed Paused Work Block (`screenUnlocked`) is a fresh phase: `phaseStartedAt` becomes the resume instant, so only the time from resume can cross 17:00. A block paused at 16:40 and resumed at 16:50 that ends past 17:00 stops; one resumed at 18:00 (or next morning) runs normally.
- Crossing test: `crossedEndOfDay(state, at)` — E is the first local 17:00 (`WORKING_HOURS_END_MIN`) strictly after `phaseStartedAt`; the phase crossed when `E <= at`, where `at` is its expiry instant. 17:00 is exclusive, so a phase ending exactly at 17:00 stops; one ending at 16:59:59.999 starts the next phase (which then itself crosses). Handles midnight and manual evening starts. A `phaseStartedAt` that is not a finite positive number, lies after the expiry, or is more than 48 h before it is treated as unknown (rule off).
- Legacy: a restored snapshot without `phaseStartedAt` (0) ignores the rule for the phase in progress; the next phase started by the machine records its start and is subject to it.
- A phase that starts after 17:00 runs normally — including the finished-break wait: a wait reached before 17:00 stays up (no deadline, never "crosses"), and the Work Block the user starts from it later is judged from its own start.
- `tick` evaluates the test when a Work Block or Break expires; sleep cascades keep original expiry anchors, so e.g. work expired 16:50 + Break to 17:00 lands on idle.
- Landing on idle clears deadline, pendingBreak, continueEnabled, largeBreak, desk countdown and due prompt, and pause fields. Work end emits `[hideOverlay if a desk prompt was due, chime, notifyEndOfDay]`; Break end emits `[hideOverlay, notifyEndOfDay]`.
- Ending the day resets `completedBlocks` to 0 (both stops), so the next day starts a fresh Cycle; the stopping Work Block never advances it since no Break starts.
- `delayBreak` keeps the phase's start when it already crossed 17:00 (so a delayed phase stays the day's last), otherwise starts from now. `startBreakNow` on a block already past 17:00 ends the day exactly as expiry would; before 17:00 it starts an ordinary Break.
- A Paused Work Block never expires while paused; see the resume rule above.
- `notifyEndOfDay` is a host effect; `main.qml` routes it to `Notifier.qml` (informational, no sound), following `notifyAutoStart`.
- Auto-start remains gated to Working hours (SPEC-004), so the timer stays idle until 9:00 or a manual start.

## Testing Decisions

- Machine tests in `tests/tst_machine.qml` (`test_eod_*`): work/break crossing, exactly 17:00, just before 17:00, manual 18:00 start, across midnight, sleep cascades, delay, start-break-now, pause, desk prompt, legacy `phaseStartedAt: 0`, effects. Instants are built with local-time helpers; the suite is timezone-independent (the legacy `t0` anchor moved to 06:00 local so no old test crosses 17:00).
- No UI/host tests (effect plumbing mirrors `notifyAutoStart`).

## Out of Scope

- Configurable end time; weekday logic.
- Stopping at 17:00 without finishing the running phase.
