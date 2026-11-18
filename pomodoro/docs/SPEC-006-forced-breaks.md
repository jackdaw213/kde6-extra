# SPEC 006: Forced breaks — no Skip, capped Large Break delays

Status: ready-for-agent
Glossary: `CONTEXT.md` ("Delay Break", "Forced break", "Large Break") · Related: `docs/SPEC.md` (stories 16, 18), `docs/SPEC-003-presence-auto-start.md`, `docs/SPEC-005-end-of-day-stop.md`

## Problem Statement

A Break that can be skipped with two clicks, or delayed forever, is not enforced rest. Large Breaks in particular get postponed until they never happen. I want breaks I cannot argue my way out of, while still being able to finish a small urgent task.

## Solution

1. **Skip is removed entirely.** No Skip button on any Break overlay and no two-click arming state. The `skipBreakConfirmed` intent is refused by the machine (state returned unchanged) in every phase.
2. **Normal breaks** keep "Delay break 5 minutes", unlimited, as before.
3. **Large Breaks** may be delayed at most **3 times per Large Break** (`LARGE_BREAK_DELAY_LIMIT`). The 4th delay is refused by the machine. The Delay control is disabled and grayed on the overlay and in the popup (the popup's *Delay 5 min*, shown while working through a delayed break). The remaining count shows where useful ("Delay break 5 minutes (2 left)"); once spent, a short hint says the large break can no longer be delayed.

## User Stories

1. As a user, I want no way to skip a Break, so that rest is really enforced.
2. As a user, I want to delay a normal Break as often as I need, so that a small urgent task never gets cut off.
3. As a user, I want a Large Break delayable only 3 times, so that the deep rest cannot be postponed forever.
4. As a user, I want to see how many delays I have left, so that I can decide whether to spend one.
5. As a user, I want the Delay control visibly disabled — with a reason — once the allowance is spent, so that it never looks clickable but dead.
6. As a user, I want the allowance to survive the delayed work period, Start Break Now, a lock pause and a plasmashell restart, so that none of those reset my count.
7. As a user, I want each new Large Break to start with a full allowance, so that the cap is per Large Break, not per day.

## Scenarios

See "Forced breaks (SPEC-006)" in `features/pomodoro.feature`.

## Implementation Decisions

- Pure state-machine rule in `pomodoro-machine.js`, the one test seam. Named constant `LARGE_BREAK_DELAY_LIMIT = 3`.
- New state field `largeDelaysUsed` (integer 0..3): delays spent on the current Large Break. `initialState` sets 0.
- **What counts.** `delayWork` increments it when the break being delayed is large. Both paths count one use each: `delayBreak` from phase `break`, and `delayBreak` while `work && pendingBreak` (extending an active delay; also while paused).
- **Which break is large.** `breakIsLarge(state)`: in `break`, `state.largeBreak`; in `work && pendingBreak`, `(completedBlocks + 1) % cycleLength === 0` — `delayWork` un-counts the aborted break (`completedBlocks - 1`), so the next break due is the same Large Break. A plain Work Block (not pending) is not delayable.
- **Survival.** The counter is not touched by `delayWork`'s work period, `enterBreak` (expiry, `startBreakNow`, or a tick cascade), a lock pause or unlock. A delayed Large Break therefore re-enters as large with the same count.
- **Reset ("per Large Break").** To 0 in `enterWork` (every fresh Work Block: `startPreset`, `continue`, `enable`, Auto-start), `enterWait` (the break really completed), `disable`, and the end-of-day stop (`endOfDay`). `enterWork` is only ever called for a fresh block, so it is the single cleanest reset point; `enterWait` keeps the wait phase tidy.
- **Enforcement.** `handle` refuses `delayBreak` when `delayRule(state).can` is false and returns the *same* state object (no effects, so the overlay is not hidden). The rule is computed from the raw fields, so an undecorated state is judged correctly. `skipBreakConfirmed` is a documented no-op returning the state.
- **Derived flags** (added by `decorate()`; the UI binds to them and never duplicates the rule): `canDelay` (a `delayBreak` would be accepted — the UI additionally disables it while a Work Block is paused, as before), `delayLimited` (the break being delayed is large), `delaysLeft` (`LIMIT - used` when limited, otherwise `null`). `main.qml` exposes `canDelay`, `delayLimited` and `delaysLeft` (`-1` = uncapped) on the controller.
- **Persistence.** `largeDelaysUsed` joins the `main.qml` snapshot (`persist()`), and `restore()` reads it through `Machine.saneLargeDelaysUsed`: anything that is not a non-negative integer number (missing in an old snapshot, NaN, string, negative, fractional) is 0; a value above the limit clamps to the limit, so a corrupt snapshot can never grant extra delays.
- **UI.** `Overlay.qml`: Skip button, arm state and their timer deleted; the Delay button is `enabled: ctrl.canDelay`, opacity 0.45 when disabled, label shows `(N left)` for a Large Break, and a hint label ("This large break can no longer be delayed.") appears when the limit is spent. `FullRepresentation.qml`: `delayBreakButton` adds `canDelay` to its `enabled`, shows `Delay 5 min (N left)` on a Large Break, and a tooltip explains the cap.
- **Cycle.** Unchanged except there is no Skip path; `completedBlocks` keeps its semantics (a delayed break is un-counted and re-counted when it starts).
- SPEC-003 (a Paused Work Block still accepts a Delay extension, which counts) and SPEC-005 (a delay keeps a phase's 17:00 crossing; the stop resets the counter) keep working unchanged.
- Restore drops a stale count: `restore()` keeps `largeDelaysUsed` only when the snapshot phase is `break` or `pendingBreak` is true, otherwise 0. A change of `cycleLength` re-decorates the state so the derived delay flags refresh.
- Housekeeping: `main.qml` reads config through `readonly property var kcfg: Plasmoid.configuration` because Qt 6.12's qmllint cannot see kcfg keys on `KConfigPropertyMap` (this had been failing `scripts/check.sh` independent of this feature).

## Testing Decisions

- Machine tests in `tests/tst_machine.qml`, written first (red→green): skip refused in every phase; normal-break delays unlimited (7 in a row); Large Break 3 accepted / 4th refused from `break`; same from `work && pendingBreak`; mixed paths share one counter; survives `startBreakNow` and expiry back into the Large Break; paused extension counts; reset on break completion, fresh start, disable/enable and both end-of-day stops; next Large Break gets a fresh allowance; snapshot round trip, `saneLargeDelaysUsed` table, old-snapshot default, garbage counter in a raw state. The old Skip tests became "refused" and the cadence helper now runs breaks to completion and continues.
- Restore-while-away: a delayed Large Break whose work deadline passed re-enters the Large Break with its count (2 used, 1 left); if the break also passed, it lands in wait with 0 used.
- `tests/tst_overlay.qml` (via `tests/OverlayHarness.qml`, which only supplies `i18n`): no Skip control (exactly Continue, Delay, desk-ack buttons), Delay count label, Delay disabled + grayed + hint at the limit, hidden in wait. Verified red against the pre-change Overlay.
- `tests/tst_full.qml`: popup Delay count label, disabled-but-visible when `canDelay` is false, tooltip text, and the labeled button still fitting the action strip.
- `main.qml` persist/restore wiring is not unit-testable headless (no Plasmoid); it is covered by lint plus the operator live-check in `docs/HANDOFF.md`.

## Out of Scope

- A configurable delay limit or delay length.
- Limiting delays of normal breaks.
- Any replacement for Skip (e.g. an emergency override).
- Closing the loophole of *Disable for now* (meeting mode): disabling during a Large Break ends it and resets the allowance, by design — meeting mode is an explicit, existing suspension of all timing, not a Skip.
