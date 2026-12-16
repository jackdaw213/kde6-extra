# SPEC 003: Presence auto-start and lock-paused Work Blocks

Glossary: `CONTEXT.md`. ADR: `docs/adr/0003-pause-work-block-on-lock.md`. Base spec: `docs/SPEC.md`.

## Problem Statement

The timer starts only when I click a preset. When I sit down to work I often forget, so the day runs without breaks. The timer also charges me for time at a locked screen. A 55-minute Work Block keeps counting while I am away from the desk in a meeting.

## Solution

The widget treats an unlocked session as Presence. After a Presence window (default 5 minutes) with no timing phase, it starts a Work Block with the Default Preset and sends one notification. A manual Disable stays in force until the screen locks once. After the next unlock, Presence can start the timer again. A screen lock pauses a running Work Block. The block resumes from its frozen remaining time on unlock. A Break keeps its wall-clock deadline, so real rest time away counts as rest. If the lock state cannot be read, auto-start and the pause are off, and the manual timer works as before.

## User Stories

1. As a user, I want a Work Block to start by itself after I have been at an unlocked computer for a few minutes, so that I do not forget to start the timer.
2. As a user, I want the auto-start delay to be five minutes by default, so that a brief login or a quick check does not start a block.
3. As a user, I want to set the auto-start delay from 1 to 60 minutes, so that the trigger fits my routine.
4. As a user, I want an on/off switch for auto-start, so that I can stop all automatic starts.
5. As a user, I want auto-start to use my starred Default Preset, so that the automatic block matches my chosen rhythm.
6. As a user, I want a missing or invalid star to fall back to 55/5, so that auto-start always has a valid preset.
7. As a user, I want auto-start to fire only after the session stays unlocked for the whole delay, so that a screen lock resets the count.
8. As a user, I want one desktop notification on auto-start, so that I know a block started and which preset it uses.
9. As a user, I want no chime on auto-start, so that the chime keeps its meaning for rest and posture prompts.
10. As a user, I want auto-start never to interrupt a running Work Block or Break, so that the machine state is never overridden.
11. As a user, I want auto-start never to resume the finished-break overlay, so that Continue stays my explicit choice.
12. As a user, I want a manual Disable to protect a meeting even while I stay at the computer, so that the timer does not return mid-meeting.
13. As a user, I want a manual Disable to re-arm after I lock the screen and come back, so that the timer returns when my meeting ends.
14. As a user, I want a running Work Block to pause while the screen is locked, so that away time does not count as work.
15. As a user, I want the Work Block to resume with its exact remaining time on unlock, so that I still get the full block.
16. As a user, I want the Desk Clock to restart at sitting when I lock the screen, so that a posture prompt is not due right after I return.
17. As a user, I want a pending Delay Break to survive a lock, so that the delayed break is not lost.
18. As a user, I want a Break to keep counting while the screen is locked, so that real rest time away counts as rest.
19. As a user, I want a Paused Work Block to survive a plasmashell restart, logout and reboot, so that a crash does not lose my remaining work time.
20. As a user, I want the Presence window to restart after a plasmashell restart, so that a stale timestamp cannot start a block after I was away.
21. As a user, I want the machine to work normally when the lock-state source is missing, so that a platform change degrades only the new features.
22. As a user, I want the auto-start and pause rules documented in the glossary and an ADR, so that future changes keep the time contract.

## Scenarios

The executable scenarios are in `features/pomodoro.feature`.

```gherkin
Feature: Presence-driven auto-start and lock-paused Work Blocks

  Scenario: Auto-start after the Presence window
    Given the widget is idle and auto-start is on for 5 minutes
    When the session stays unlocked for 5 minutes
    Then a Work Block of the Default Preset starts
    And one notification names the started preset
    And no chime plays

  Scenario: Presence below the threshold
    Given the widget is idle and auto-start is on for 5 minutes
    When the session locks after 3 unlocked minutes
    Then no Work Block starts
    And the Presence window is reset

  Scenario: Auto-start from Disabled after a lock
    Given the user chose Disable for now
    And the session stays unlocked for 30 minutes
    Then no Work Block starts
    When the session locks once and unlocks again
    And the session stays unlocked for 5 minutes
    Then a Work Block of the Default Preset starts

  Scenario: Auto-start never interrupts timing
    Given a Work Block, a Break or the finished-break wait is active
    When the session stays unlocked for 5 minutes
    Then no auto-start occurs

  Scenario: A locked screen pauses the Work Block
    Given a Work Block with 20 minutes remaining
    When the session locks
    Then the Work Block remaining time freezes at 20 minutes
    When the session unlocks 30 minutes later
    Then the Work Block has 20 minutes remaining
    And the Desk Clock starts a full sitting period

  Scenario: A Break keeps its wall-clock deadline
    Given a Break with 8 minutes remaining
    When the session locks for 10 minutes
    Then the Break deadline is unchanged
    And after unlock the overlay waits with Continue enabled

  Scenario: A Paused Work Block survives a restart
    Given a Paused Work Block with 12 minutes remaining
    When plasmashell restarts
    Then the Work Block is still paused with 12 minutes remaining
    When the session unlocks
    Then the Work Block resumes with 12 minutes remaining

  Scenario: Auto-start is off
    Given auto-start is off
    When the session stays unlocked for 60 minutes
    Then no Work Block starts

  Scenario: Missing Default Preset falls back
    Given auto-start is on and the star is missing or invalid
    When the Presence window elapses
    Then a 55/5 Work Block starts

  Scenario: The lock source is unavailable
    Given the lock state cannot be read
    Then auto-start and Work Block pause are off
    And manual start, Continue, Skip, Delay, Disable and Enable still work

  Scenario: Auto-start minutes stay in range
    Given the user edits the auto-start delay
    When the value is outside 1 to 60
    Then the stored value stays within 1 to 60
```

## Implementation Decisions

### Domain state

- Host-supplied config: `autoStartEnabled` (bool), `autoStartMinutes` (integer 1 to 60), and the Default Preset (resolved by the host from `defaultWorkPreset`).
- `presenceSince` (epoch ms, 0 = no window) is set only by the lock and unlock intents. It is not persisted.
- `autoStartArmed` is true when Auto-start may leave Disabled. A manual Disable sets it to false. A screen lock while Disabled sets it to true. It is persisted.
- `locked`, `paused` and `pausedRemainingMs` are owned by the machine. `pausedRemainingMs` is persisted.
- A Paused Work Block has no active work deadline. Its remaining time is held in `pausedRemainingMs`.

### Lock and unlock

- `screenLocked` sets `locked` to true and clears `presenceSince`. While Disabled, it sets `autoStartArmed` to true. While a Work Block runs unpaused, it sets `paused` to true, stores the remaining work time, and clears the work deadline. It resets the Desk Clock to sitting and drops a due Desk prompt (SPEC-006). It emits no effect.
- `screenUnlocked` sets `locked` to false and opens a fresh `presenceSince` at the current instant. If a Paused Work Block exists, it clears `paused` and sets the work deadline to the current instant plus the stored remaining time. The Desk Clock starts a full sitting period. It emits no effect.
- A repeated lock or unlock observation with no change does nothing.
- Lock and unlock never change a Break, the finished-break wait, the idle phase or Disabled, except for the arm flag.

### Presence tick and auto-start

- The intent `presenceTick` is the only path to an automatic start. The host sends it once per second while the machine is idle or Disabled.
- A start needs all of these: `autoStartEnabled` is true; `locked` is false; the phase is idle or Disabled; in Disabled, `autoStartArmed` is true; `presenceSince` is valid; the elapsed time is at least `autoStartMinutes` × 60 000 ms; and the instant is in Working hours (SPEC-004).
- A valid tick starts a Work Block of the Default Preset through the normal work transition. It clears the Presence window and emits one `notifyAutoStart` effect with the preset's derived label. It does not chime and does not open the overlay. An automatic start also ends the Desk Clock's meeting pause (SPEC-008).
- `presenceTick` never starts a block from a Work Block, a Break or the finished-break wait. It never resumes a delayed Break or the wait.
- Invalid values are rejected. A non-finite, zero or future `presenceSince` cannot start a block. Minutes round to an integer and clamp to 1 to 60. A non-numeric value falls back to 5.
- The normal `tick` skips the Work expiry and the Desk Clock steps while `paused` is true. A paused block cannot expire behind the lock screen.

### Pause and resume

- Only a Work Block pauses. A Break, the finished-break wait, the idle phase and Disabled keep their normal behavior.
- Pause freezes the remaining work time. Resume sets the deadline to the resume instant plus the frozen time. The user gets the full remaining block.
- A lock at or after the work deadline does not pause the block. The next tick starts the Break anchored at the original expiry, so locked time counts as Break time.
- An outage treats the session as away but does not pause a running block. When the source recovers while the session is still locked, the first real lock observation pauses the block.
- A pending Delay Break survives the pause. A Delay on a paused block (the card disables the control) adds five minutes to the frozen time and keeps the block paused.
- Start break now is disabled while a block is paused.
- Starting a fresh Work Block, entering a Break, entering the wait, and Disable all clear the pause fields.
- While paused, the panel shows `pausedRemainingMs`, so a frozen timer looks frozen.

### Host integration

- A Presence monitor observes the lock state over the session bus. The primary signal is `org.freedesktop.ScreenSaver` (`GetActive` and `ActiveChanged`). When the screen saver service is absent, the fallback is `org.freedesktop.login1` `LockedHint` on the system bus, polled once per second.
- The monitor sends `screenLocked` and `screenUnlocked` only when the state changes. A one-second poll of the current state catches a missed signal.
- When the source is unavailable, the monitor sends `presenceUnavailable` once. That closes the Presence window and treats the session as away. The monitor forgets its last observation, so the first successful poll after recovery applies the current state again.
- A one-second Presence timer sends `presenceTick` while the machine is loaded and idle or Disabled.
- `notifyAutoStart` sends one desktop notification titled "Pomodoro started". The body names the preset label, for example "Work block 55/5 started automatically". The notification has no actions and no sound. A send failure is logged and never delays the start.
- The monitor runs behind a Loader with a logging fallback.

### Configuration and card

- Config keys: `autoStartEnabled` (bool, default true) and `autoStartMinutes` (int, default 5).
- The settings page has an Auto-start section below the Desk Clock controls. It holds an "Auto-start" label, an on/off switch, a 1 to 60 minute spin box, and a wrapped hint. The hint explains the Presence rule and the re-arm rule. When the lock source is unavailable, the hint says so and the switch is inert.
- The card writes config through its signals. The host echoes the stored values. The machine gets the values on load and on each change.
- Enabling Auto-start takes effect at the next tick. It does not reset an open Presence window.
- The end-work controls (Delay and Start break now) are disabled while a Work Block is paused.

### Persistence and restore

- The state snapshot holds `paused`, `pausedRemainingMs` and `autoStartArmed`. It does not hold the Presence window or the raw lock state.
- A restored Paused Work Block keeps its frozen remaining time. It does not tick toward a Break, and it resumes at the next unlock observation.
- The snapshot validator accepts a work phase with no deadline only while `paused` is true. Pause fields are dropped when the restored phase is not a Work Block.
- When `autoStartArmed` is missing or invalid on restore, it is false. A hand-edited snapshot cannot auto-start out of a manual Disable. The Presence window starts empty, and the first unlocked observation opens it.
- A change of the paused flag, the frozen time or the arm flag made by a tick is persisted.

## Testing Decisions

- The machine tests cover: a lock pauses a Work Block; an unlock resumes it from the frozen time; a Break ignores lock and unlock; `presenceTick` starts the Default Preset from idle at exactly N minutes and not before; a lock resets the window; Disabled needs a prior lock; auto-start never fires from a Work Block, a Break or the wait; the notification carries the label and no chime; the missing-star fallback; hostile minutes and timestamps; a Paused Work Block survives a restore; a Delay survives the pause; and the boundary cases (a lock at the Work deadline keeps the Break anchor; an outage followed by a lock still arms Auto-start from Disabled; a lock after an outage pauses a running block).
- The card test covers the Auto-start row, the 1 to 60 spin box limits, the config writes, the inert switch, and the Delay and Start break now guards while paused.
- The Presence monitor test (`tests/tst_presence.qml`) covers the retry of an observation that was not applied, the dedup of repeated observations, a null controller, and the re-apply after an outage.
- The D-Bus path and the notification are checked by hand (`TODOs.md`).

## Out of Scope

- Keyboard or mouse idle time. Presence is the unlocked session.
- Pausing a Break, including while locked.
- Auto-continue from the finished-break wait.
- Notification actions, sounds and history.
- Multiple monitors and per-screen presence.
- Lock sources other than the screen saver and logind.
- A screen that only blanks through DPMS without locking. Presence continues in that case.

## Further Notes

- The Presence rule is a design decision: an unlocked desktop means that the user is at the computer. It is not an input-idle measurement.
- The pause rule changes the wall-clock rule for Work Blocks only (ADR-0003).
- Auto-start is on by default, so the timer starts without a click.
- The notification is the only effect of an auto-start. The chime is reserved for Break start and the Desk prompt.
