# SPEC 007: Work Minutes and the work-state file

Glossary: `CONTEXT.md` ("Work Minute", "Work Apps", "Work target", "End-of-day stop", "Working hours"). Work Day: `docs/SPEC-008-day-starts-0600.md`. Immediate stop: `docs/SPEC-009-target-stop-and-rest-day.md`. Browser side: `bridge/` (`pomodoro_work_bridge.py`, `install.sh`, `test_bridge.py`).

## Problem Statement

A browser extension unlocks my feeds only after eight hours of real work. The widget knows when a Work Block runs, but not how much of the Work Day was spent working. I want the widget to count the Work Minutes of the Work Day, to publish today's total in a file that the browser side reads, and to end the day when the eight hours are done.

## Solution

A Work Minute is a minute of a Work Block that runs unpaused while the focused window is a Work App. The widget accrues Work Minutes on its one-second tick and writes the total of the Work Day to `~/.local/state/pomodoro/work-today.json`. The Work target is 8 hours of Work Minutes per Work Day. The Work Block in which the target is reached stops at once (SPEC-009). Auto-start runs from 06:00 until the target is reached, with no end hour. A native-messaging bridge in `bridge/` reads the file for the browser extension.

## User Stories

1. As a user, I want only the minutes I spend in my Work Apps during a Work Block to count, so that browsing or chatting does not unlock my feeds.
2. As a user, I want Breaks, the finished-break wait, idle time, Disabled and locked time to count for nothing, so that rest never counts as work.
3. As a user, I want today's total in a file, so that the browser extension can unlock feeds once I reach eight hours.
4. As a user, I want the day to stop when my eight hours are done, not at a clock time, so that a long morning is not cut short and a short day is not padded.
5. As a user, I want a block that I start by hand after the target to run normally, so that working late is never obstructed.
6. As a user, I want Auto-start to start from 06:00 and to stay quiet once the target is reached, so that the timer neither starts too early nor runs past my day.
7. As a user, I want to edit the Work Apps list on the settings page, so that I can name the apps I work in.
8. As a user, I want to see when focus detection is unavailable, so that I know why no Work Minutes are counted.
9. As a user, I want the total to start from zero each Work Day and never to back-fill the time the widget was off, so that restarts do not invent work.

## Scenarios

The Work Minutes, state file and target scenarios are in `features/pomodoro.feature`.

## Implementation Decisions

- **Machine (pure, the test seam).** `plasmoid/contents/ui/pomodoro-machine.js` owns the rules: `parseWorkApps`, `isWorkApp`, `accrueWork`, `workInfo`, `formatHm`, `workStateJson`, the Working hours predicate `inWorkingHours` (SPEC-004) and the end-of-day predicate `crossedEndOfDay` (SPEC-005).
- **Constants.** `WORK_TARGET_MS` is 8 hours. `WORK_ACCRUE_MAX_STEP_MS` is 120 000. `DEFAULT_WORK_APPS` holds the 23 seed app ids, in the order the settings field shows them. `WORKING_HOURS_START_MIN` is 360.
- **Accrual.** `accrueWork` runs on every one-second tick, before the phase machine. A target reached inside a block is therefore recorded before the block's expiry is judged. It credits only the interval inside a Work Block that is unpaused and focused on a Work App. The interval starts at the latest of the last accrual, the block's start and the Work Day's 06:00 start (SPEC-008). It ends at the earlier of now and the block's own deadline, so a Break never counts. One call credits at most 120 seconds, so a resume after sleep never back-fills. A non-finite `now` changes nothing. Non-finite stored values read as zero.
- **Target instant.** `workTargetReachedAt` is the crossing instant inside the accrual step, not the tick's `now`. A target reached in the last second of a block is therefore judged inside that block, not in the Break after it.
- **End-of-day rule.** The phase is the day's last when `phaseStartedAt <= workTargetReachedAt <= expiry` (SPEC-005). The rule has no time limit, so a block paused over a weekend still ends the day after its resume. A missing or non-positive instant is unknown, and the rule is off.
- **Resume keeps the start.** A resumed Paused Work Block keeps its original `phaseStartedAt`. The target is judged on the block that reached it, paused or not.
- **Focused app.** `ActiveAppMonitor.qml` reads `org.kde.taskmanager` `TasksModel` (`groupMode: GroupDisabled`; `filterByScreen`, `filterByVirtualDesktop` and `filterByActivity` are false). It reads `activeTask`, then the `AppId` role, with `AppName` as the fallback, and lowercases the result. It refreshes on `activeTaskChanged`, `dataChanged` and `modelReset`, and once a second. The module sits behind a Loader. When the module is missing, the app id is empty and no Work Minutes count.
- **Persistence.** The snapshot holds `workDay`, `workedMs` and `workTargetReachedAt`. `lastAccrueAt` is never persisted. After a restart, the first tick only records the instant. The snapshot and the state file are written together: at startup, on a Work Day change (06:00, SPEC-008), when the target is reached, at most every 30 seconds while accruing, and once more when accrual stops.
- **State-file writer.** `WorkStateWriter.qml` runs `printf` into a temporary file and then `mv` onto the target, through `P5Support.DataSource { engine: "executable" }`. One command runs at a time, and the newest value waits behind it. A source is disconnected when it finishes. A 15-second watchdog frees the slot when the engine does not answer. The machine builds the JSON and refuses any text outside its strict pattern, so only digits, `.`, `-`, letters and JSON punctuation reach the shell.
- **Settings.** `workApps` (String, default `DEFAULT_WORK_APPS`) is edited on the settings page. The field commits on Enter or on focus loss. Its hint reads "Comma-separated app ids. Only time in these apps during a Work Block counts." When focus detection is unavailable, the hint reads "Focused-app detection unavailable: no Work Minutes are counted."
- **Popup.** The line "Worked today h:mm / 8:00" sits under the Cycle caption (SPEC-006).
- **Notification.** The end-of-day notice reads "8 hours done — Pomodoro stopped."
- **Lock-source outage.** An outage treats the session as away but does not pause a running Work Block (SPEC-003). Such a block counts while its focused app is a Work App. A real lock always pauses the block, so the locked-screen rule still holds.

## State-file contract

The browser bridge reads one file.

- **Path:** `~/.local/state/pomodoro/work-today.json`. The writer replaces it atomically: it writes `work-today.json.tmp`, then renames it.
- **Body:** one JSON object on one line, with no trailing newline:
  `{"dayKey":"2026-12-07","workedMinutes":312.5,"updatedAt":1765100000000}`
  - `dayKey`: the Work Day key of the total (SPEC-008), `YYYY-MM-DD`. It is the local calendar date on which the Work Day started. A Work Day runs from 06:00 local time to the next 06:00. For example, 05:59 on 12 December belongs to the Work Day of 11 December.
  - `workedMinutes`: the Work Minutes of the Work Day, rounded to two decimals.
  - `updatedAt`: the write time, in epoch milliseconds.
- **Trust rule for readers:** the total counts only when `dayKey` equals the reader's current Work Day key, which is the date of the latest local 06:00 at or before now. Any other `dayKey` means zero. A missing or malformed file means zero.
- **Freshness:** the file may trail the widget by up to 30 seconds while Work Minutes accrue. `updatedAt` gives the write time.

## Testing Decisions

- **Machine.** `tests/tst_machine.qml` covers: parsing, app matching, the accrual gates, the 120-second cap, the deadline cap, the Work Day boundary, the target instant, and the purity of the functions. It also covers the end of the day in Work Blocks, Breaks, pauses, sleeps, restores and the guards for missing or invalid values; the Auto-start gates at 06:00 and at the target; and the state-file JSON.
- **Popup.** `tests/tst_full.qml` covers the "Worked today" line, the Work Apps field commit, and the hint that changes when focus detection is unavailable.
- **Time zones.** All instants come from the local-time helpers on a fixed day. The suite does not depend on the time zone.
- **Adapters.** `ActiveAppMonitor` and `WorkStateWriter` are not in the gate. They were checked once with a harness outside the repository: the monitor loads without a display and reports an empty app id, and the writer writes the file through the executable engine into a test home, and the queued second value lands last.
- **Not checked headlessly.** The focused-window answers of TaskManager on a live Plasma session (`TODOs.md`), and the browser side (`bridge/test_bridge.py`).

## Out of Scope

- The browser extension and the native-messaging bridge (`bridge/`).
- A configurable Work target or day boundary.
- A history of past days. Only the current Work Day's total is kept.
- Counting focused time outside a Work Block, and pausing the count when a Break is taken early.
- Window focus on compositors that TaskManager does not report.
