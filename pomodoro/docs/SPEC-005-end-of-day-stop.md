# SPEC 005: End-of-day stop

Glossary: `CONTEXT.md` ("End-of-day stop", "Work target", "Work Day", "Working hours"). Related: `docs/SPEC-007-work-minutes-bridge.md` (the Work target and its total), `docs/SPEC-009-target-stop-and-rest-day.md` (the immediate stop).

## Problem Statement

When I reach my Work target, the timer must stop. It must not start another Break or Work Block for the day.

## Solution

The Work Block in which the Work target is reached stops on the first tick after the target instant, within one second. No Break follows, and the timer goes idle. A Break that contains the target instant ends the day at its end. The timer then goes idle, with no finished-break wait, and the overlay is hidden. A notification says "8 hours done — Pomodoro stopped." A block that the user starts by hand after the target runs normally, with its Breaks and waits. The stop holds across sleep, lock and restart.

## User Stories

1. As a user, I want the Work Block that reaches my target to stop at once, so that no extra block follows a finished day.
2. As a user, I want no Break after that block, so that I can leave.
3. As a user, I want a Break that contains the target instant to end the day, so that no overlay stays on screen.
4. As a user, I want a block that I start by hand after the target to run normally, so that working late is never obstructed.
5. As a user, I want a notification when the timer stops, so that I know it was deliberate.
6. As a user, I want the stop to hold across sleep, lock and restart, so that it does not depend on the widget being awake at the target.
7. As a user, I want the Cycle to restart after the stop, so that the next Work Day begins a fresh Cycle.

## Scenarios

The end-of-day scenarios are in `features/pomodoro.feature`.

## Implementation Decisions

- **Target instant.** The Work accrual records the instant the Work target is reached (`workTargetReachedAt`). It is the crossing instant inside the accrual step, not the tick time (SPEC-007).
- **Phase start.** The machine stores `phaseStartedAt` for each Work Block and Break: the instant the phase began. A Break's start is its anchor. The value is 0 when unknown. A resumed Paused Work Block keeps its original start (SPEC-007).
- **Judgement.** A phase is the day's last when `phaseStartedAt <= workTargetReachedAt <= expiry`. A missing or non-positive start instant turns the rule off for that phase.
- **Work Block.** On each tick, an unpaused Work Block whose target instant falls inside the block ends the day at `min(now, deadline)`. The check runs before the expiry check, so a block that expired during a sleep still stops at its deadline (SPEC-009).
- **Break.** A Break that contains the target instant ends the day at its end. The overlay is hidden.
- **Landing.** Ending the day clears the deadline, the pending Break, the Continue state, the Large Break flag, the Desk Clock countdown, a due Desk prompt and the pause fields. It sets `completedBlocks` to 0, so the next Work Day starts a fresh Cycle. A stopping Work Block does not advance the Cycle.
- **Effects.** A Work Block stop emits `hideOverlay` (only when a Desk prompt was due), `chime` and `notifyEndOfDay`. A Break stop emits `hideOverlay` and `notifyEndOfDay`.
- **Delay.** A Delay keeps the start of the block. The block's first tick after the target still ends the day.
- **Notification.** The `notifyEndOfDay` effect goes to `Notifier.qml`. It is informational and has no sound.
- **Auto-start.** After the stop, Auto-start stays blocked until 06:00 of the next Work Day, or until the Work target is reached again (SPEC-004, SPEC-008). The timer stays idle until a manual start.

## Testing Decisions

- The machine tests in `tests/tst_machine.qml` cover the end-of-day rule. They cover a target reached inside a Work Block, inside a Break, inside a paused block, across a sleep, after a restore, and with a Delay. They use local-time instants.
- There is no UI or host test. The effect routing follows the existing notifications.

## Out of Scope

- A configurable end time.
- A stop at a clock time. The rule uses the Work target only.
