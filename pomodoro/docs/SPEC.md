# SPEC: Pomodoro panel widget for Plasma 6

Glossary: `CONTEXT.md`. Decision records: `docs/adr/`. Feature specs: `docs/SPEC-002` to `docs/SPEC-009`.

## Problem Statement

When I work long sessions I lose track of breaks. Either I never rest, or I rest so long that I lose momentum. Pomodoro widgets that only send notifications are easy to ignore. They do not enforce rest, do not pause my music, and do not help me finish a task that needs two more minutes.

## Solution

A Plasma 6 panel widget runs Work Blocks and Breaks on three editable presets. The Default Preset is 55/5. When a Work Block expires, a fullscreen overlay above all windows announces rest time and pauses all media. Continue stays disabled for the whole Break. After the Break, the overlay waits for as long as you rest. You can skip a Break after a confirmation click, delay it by five minutes, or disable the timer for a meeting. Wall-clock deadlines keep a running timer correct across reboots, logouts and plasmashell restarts. Every fourth Work Block ends with a Large Break.

Extensions, each with its own spec: the preset card, the Desk prompt and the chime (SPEC-002); Presence auto-start and lock-paused Work Blocks (SPEC-003); the Working hours gate (SPEC-004); the end-of-day stop (SPEC-005); the Cycle per Work Day, the Desk Clock and the compact popup (SPEC-006); Work Minutes and the state file (SPEC-007); the Work Day that starts at 06:00 (SPEC-008); the immediate stop at the Work target and the rest day (SPEC-009).

## User Stories

1. As a user, I want a small Pomodoro icon in the Plasma panel, so that my focus timer is always one glance away.
2. As a user, I want the panel icon to show the remaining time while a timer runs, so that I know how long is left without opening anything.
3. As a user, I want a left click on the icon to open a popup with the presets, so that starting a Work Block is one click.
4. As a user, I want three presets (55/5, 25/5 and 45/15) with the Default Preset starred, so that my preferred rhythm is the easiest path.
5. As a user, I want to edit the Work, Break and Large minutes of each preset, so that the rhythms fit my day.
6. As a user, I want a Work Block to expire into a Break automatically, so that rest is guaranteed, not remembered.
7. As a user, I want the Break to cover the whole screen with a fullscreen overlay, so that I cannot miss that it is rest time.
8. As a user, I want the overlay to appear above fullscreen applications, so that a game or video cannot hide my Break.
9. As a user, I want the Break timer to start at once when the Work Block expires, so that no time is lost between work and rest.
10. As a user, I want a chime at Break start, so that I am alerted even when I do not look at the screen.
11. As a user, I want my playing music and videos to pause when a Break starts, so that rest means rest. Paused media never resumes by itself.
12. As a user, I want Continue to stay disabled and grayed out for the whole Break, so that I am not tempted to cut rest short.
13. As a user, I want Continue to enable exactly when the Break timer ends and to stay enabled, so that a longer rest costs me nothing.
14. As a user, I want Continue to start a fresh full Work Block, so that returning to work always means a complete block.
15. As a user, I want a Skip control during the Break, guarded by a confirmation click, so that I can return to work on purpose.
16. As a user, I want the overlay to show the remaining Break time, so that I know how long I have.
17. As a user, I want a "Delay break 5 minutes" button when a Work Block expires, so that I can finish a short task first. Each click adds 5 more minutes.
18. As a user, I want "Start break now" in the popup while work runs, so that I can end a delayed Work Block early.
19. As a user, I want every fourth Work Block to end with a Large Break, so that I get a deeper rest on a steady cadence.
20. As a user, I want the Large Break length derived from the Break length unless the preset sets it, so that large rests scale without my input.
21. As a user, I want the Cycle to advance on every completed Work Block, even when I skipped its Break, so that a Large Break always comes on schedule.
22. As a user, I want "Disable for now" in the popup, so that a meeting does not fight my timer. Enable starts a fresh Work Block of the Default Preset.
23. As a user, I want running phases tracked by wall-clock deadlines, so that logout, reboot or a plasmashell crash never loses or stretches a timer.

## Scenarios

The executable scenarios are in `features/pomodoro.feature`. The core scenarios:

```gherkin
Feature: Pomodoro panel widget

  Scenario: Starting a preset
    Given the widget is idle
    When I click a preset in the popup
    Then a Work Block of that preset's Work length starts
    And the panel icon shows the remaining time

  Scenario: Work Block expiry covers the screen
    Given a Work Block is running
    When the wall-clock deadline passes
    Then the Break overlay covers the entire screen
    And the Break deadline is the expiry instant plus the preset's Break length
    And all MPRIS media is paused
    And a chime plays

  Scenario: Continue is locked until the Break ends
    Given the Break overlay is up
    Then the Continue button is disabled and grayed out
    When the Break deadline passes
    Then the Continue button becomes enabled and stays enabled

  Scenario: A longer Break
    Given the Break timer has finished and the overlay waits
    When I press Continue at any later moment
    Then a fresh Work Block of the current preset starts at once

  Scenario: Skipping a Break
    Given the Break overlay is up
    When I press Skip and confirm
    Then the overlay closes and a fresh Work Block starts at once
    And the Cycle advances as if the Break had run fully

  Scenario: Delaying a Break
    Given the Break overlay is up
    When I press "Delay break 5 minutes"
    Then the overlay closes, the Break is not counted, and work resumes with the deadline extended by 5 minutes
    And pressing it again extends by 5 more minutes

  Scenario: Cutting a delayed period short
    Given a delayed Work Block is running
    When I choose "Start break now" in the popup
    Then the pending Break starts at once

  Scenario: Large Break on cadence
    Given the Cycle counts every completed Work Block
    When the 4th Work Block expires
    Then the Break is a Large Break
    And its length is the preset's Large value if it is set
    And otherwise it is derived: 20 minutes for a Break of up to 6 minutes, 30 for 7 to 12, 40 for 13 or more

  Scenario: A skipped Break keeps the cadence
    Given a Work Block whose Break was skipped
    When the next Work Block completes
    Then the Cycle has advanced by two

  Scenario: Disable for a meeting
    Given any state
    When I choose "Disable for now"
    Then all timing, overlay and media-pause behavior is suspended
    And enabling again starts a fresh Work Block of the Default Preset

  Scenario: Reboot mid-phase
    Given a Work Block or Break with a wall-clock deadline is running
    When the session restarts before that deadline
    Then the phase resumes with its original deadline

  Scenario: Three presets only
    Given the presets are shown in the card
    Then exactly three presets exist
    And no preset can be added or deleted
```

## Implementation Decisions

- **Shape.** A single Plasma 6 plasmoid (QML 6). The Break overlay belongs to the widget. It is a Wayland layer-shell surface at the Overlay layer, made with LayerShellQt (ADR-0001 as amended by ADR-0002). Its buttons call the state machine in the same process.
- **State machine.** All domain behavior lives in `plasmoid/contents/ui/pomodoro-machine.js`. The module is pure: it has no Qt or Plasma imports. The host sends intents: `startPreset`, `tick`, `presenceTick`, `continue`, `skipBreakConfirmed`, `delayBreak`, `startBreakNow`, `disable`, `enable`, `screenLocked`, `screenUnlocked`, `presenceUnavailable`, `deskPause`, `deskResume` and `deskAck`. Each intent returns the new state and a list of effects.
- **Time.** Each timing phase stores an absolute wall-clock deadline in epoch milliseconds. The remaining time is the deadline minus now. A deadline that has passed at restore time transitions at once. A Paused Work Block is the one exception (SPEC-003, ADR-0003).
- **Overlay contract.** The overlay shows the rest message, the remaining `mm:ss` from the wall-clock deadline, Continue (disabled until the Break deadline, grayed out), Skip (two clicks), and Delay 5 minutes. Each button dispatches a machine intent. The overlay also shows the Desk prompt (SPEC-002, SPEC-006). Its visibility comes from the state.
- **Media pause.** At Break start, the host lists the MPRIS2 players and calls Pause on each playing one. No code path resumes media.
- **Chime.** A bundled soft arpeggio plays at Break start and when a Desk prompt appears (SPEC-002).
- **Cycle.** A counter of Work Blocks in the current Work Day (SPEC-006, SPEC-008). Each completed Work Block advances it, whether its Break ran or was skipped. The Break after the fourth block of a Cycle is Large. `cycleLength` defaults to 4 and is set in the config file only. A Large value on a preset overrides the derived length (SPEC-002).
- **Presets.** Three presets, each with Work, Break and Large minutes. Duplicates are allowed. None can be added or deleted (SPEC-002).
- **Panel UI.** The panel icon shows the Work or Break clock while a timer runs. It never shows Desk Clock time. The popup has a compact main page and a settings page with its own height (SPEC-006).
- **Packaging.** A standard plasmoid package (`metadata.json`, `contents/`), installed with `kpackagetool6 -t Plasma/Applet`.

## Testing Decisions

- **The one seam.** `pomodoro-machine.js` is tested with `tests/tst_machine.qml` through `qmltestrunner`. The tests use a fake clock and assert on the state and the effects.
- **Behavior only.** Tests send intent sequences with times and check the state and effects. They do not check private helpers.
- **Thin adapters.** Overlay rendering, D-Bus plumbing and sound playback are checked by hand (`TODOs.md`). The headless suites cover the card (`tests/tst_full.qml`), the compact representation (`tests/tst_compact.qml`) and the presence monitor (`tests/tst_presence.qml`).
- **Gate.** `scripts/check.sh` runs qmllint, the QML tests and the chime check.

## Out of Scope

- Spreading the overlay over several monitors. The overlay covers one screen.
- Lock sources other than the screen saver and logind.
- Kiosk-grade tamper proofing.
- A history of past Work Blocks and Work Days. Only the current Work Day's total is kept.
- Auto-resuming media. Media never resumes.
- Non-KDE desktops.

## Further Notes

- The glossary terms are defined in `CONTEXT.md`. Each spec uses them with the same meaning.
- The wall-clock rule applies to every phase except a Paused Work Block (ADR-0003).
