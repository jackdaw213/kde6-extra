# SPEC 004: Working hours gate for Auto-start

Glossary: `CONTEXT.md` ("Working hours", "Auto-start"). Base spec: `docs/SPEC-003-presence-auto-start.md`. The Work Day and the rest day are in `docs/SPEC-008-day-starts-0600.md` and `docs/SPEC-009-target-stop-and-rest-day.md`.

## Problem Statement

Auto-start must not start the timer at odd hours. A session that is unlocked overnight must not start a Work Block at night.

## Solution

Auto-start fires only in Working hours. Working hours start at 06:00 local time on each Work Day. They end when the Work target of the Work Day is reached. They do not apply on the rest day (Sunday, SPEC-009). The gate applies at the instant of the automatic start. Presence accrued before 06:00 still counts. The gate never cuts a running block short. Manual starts are never gated.

## User Stories

1. As a user, I want Auto-start to fire only from 06:00, so that the timer never starts itself in the night.
2. As a user, I want Presence accrued before 06:00 to count, so that a session unlocked at 05:56 starts its block at 06:00.
3. As a user, I want the 06:00 edge to be inclusive, so that a window that elapses at 06:00 starts the block.
4. As a user, I want a window that elapses before 06:00 to start the block at the first in-hours instant, so that an overnight unlock starts at 06:00.
5. As a user, I want a block that starts in Working hours to run its full length, so that the gate governs starts only.
6. As a user, I want the gate on every day except Sunday, so that Saturday morning behaves like Monday morning.
7. As a user, I want Auto-start to stay quiet after the Work target is reached, so that a finished day does not start again.
8. As a user, I want the re-armed Disabled path (after a lock) to follow the same gate, so that a re-armed Disable cannot start a block in the evening.
9. As a user, I want manual starts to work at any hour, so that the gate never blocks a choice I make myself.

## Scenarios

```gherkin
Feature extension: Working hours for Auto-start

  Scenario: Auto-start fires in Working hours
    Given the widget is idle and auto-start is on with a 5 minute window
    When the Presence window elapses at 10:00 local time on a Tuesday
    Then a Work Block of the Default Preset starts

  Scenario: Auto-start does not fire before 06:00
    Given the widget is idle and auto-start is on with a 5 minute window
    When the Presence window elapses at 05:30 local time
    Then no Work Block starts
    And the Presence window stays open

  Scenario: Presence accrued before 06:00 counts
    Given the session unlocks at 05:56 local time
    When the Presence window has elapsed by 06:00 local time
    Then a Work Block of the Default Preset starts at 06:00

  Scenario: A block started in Working hours is not cut short
    Given the Presence window elapses at 16:59 local time
    Then the Work Block starts with its full Work length

  Scenario: Auto-start stays quiet after the Work target
    Given the Work target of the Work Day is reached
    When the Presence window elapses later that day
    Then no Work Block starts
    And the next automatic start happens at 06:00 on the next Work Day

  Scenario: The re-armed Disabled path respects Working hours
    Given I chose "Disable for now" and the session has since locked once
    When the Presence window elapses at 20:00 local time
    Then no Work Block starts
    When the window is still elapsed at 06:00 the next morning
    Then a Work Block of the Default Preset starts

  Scenario: The gate applies on every day except the rest day
    Given the widget is idle and auto-start is on
    When the Presence window elapses on a Saturday at 10:00 local time
    Then a Work Block of the Default Preset starts

  Scenario: Manual starts ignore the gate
    Given the widget is idle at 22:00 local time
    When I click a preset, Enable, Continue, Skip or Delay
    Then the action works as it does in Working hours
```

## Implementation Decisions

- **Definition.** `inWorkingHours(state, now)` is true when all three hold: the local time is at or after 06:00 (`WORKING_HOURS_START_MIN` = 360); the instant is not on the rest day (`isRestDay`); and the Work target of the current Work Day is not reached (`workTargetReached`). There is no end hour.
- **Where it applies.** `presenceTick` checks the gate after its own guards (enabled, unlocked, phase, arm, window) and before the start. A rejected tick returns the state unchanged. The Presence window stays open, so time before 06:00 counts, and the first admissible tick starts the block.
- **Both paths.** The gate sits inside `presenceTick`. The idle path and the Disabled path (after a lock re-arms it) both follow it.
- **Local time.** The gate converts the epoch-ms `now` to local minutes of the day with the standard Date API. The machine has no host dependency and no config key for the hours.
- **Manual starts.** `startPreset`, `enable`, `continue`, `skipBreakConfirmed` and `delayBreak` never check the gate.

## Testing Decisions

- The machine tests build instants with local-time helpers from a fixed day, so the suite does not depend on the time zone.
- The boundary tests cover: no start before 06:00; a start at exactly 06:00 with the window opened earlier; a full-length block that starts late in the day; the re-armed Disabled path; a Saturday start; and a manual start at night.

## Out of Scope

- Configurable Working hours and weekday gating. Only Sunday is a rest day (SPEC-009).
- Gating manual starts.
- Clipping a running block. The gate never cuts a block short. The end-of-day stop is a separate rule (SPEC-005).
- Resetting the Presence window at the edges of the hours.
