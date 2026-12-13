# SPEC 007: Work Minutes and the work-state file

> **Amended by SPEC-008** (`docs/SPEC-008-day-starts-0600.md`): the day this spec counts is the **Work Day**, which starts at 06:00 local time, not at local midnight. Where the text below says "local day" or "midnight", read "Work Day" or "06:00". `dayKey` is the Work Day key (the date on which the Work Day started), and the state-file contract below carries that wording.
>
> **Amended by SPEC-009** (`docs/SPEC-009-target-stop-and-rest-day.md`): the phase in which the Work target is reached
> stops on the first tick after the target instant. It does not finish first. Where the text below says the phase
> "finishes, then the timer goes idle", read "stops at once". The rest day (Sunday) is also excluded from Auto-start.

Status: ready-for-agent
Glossary: `CONTEXT.md` ("Work Minute", "Work Apps", "Work target", "End-of-day stop", "Working hours") · Amends: `docs/SPEC-004-working-hours-auto-start.md` (the hours) and `docs/SPEC-005-end-of-day-stop.md` (the stop's trigger) · Browser side: `pomodoro/bridge/` (`pomodoro_work_bridge.py`, `install.sh`, `test_bridge.py`, written by a separate agent)

## Problem Statement

A browser extension unlocks my feeds only after eight hours of real work. The widget knows when a Work Block runs, but not how much of the day was spent working, and its Auto-start stops at a clock time (17:00) rather than when the day's work is done. I want the widget to count the day's Work Minutes, publish today's total in a file the browser side can read, and end the day when the eight hours are done.

## Solution

A Work Minute is a minute of a Work Block that runs unpaused while the focused window is a Work App. The widget accrues Work Minutes on its one-second tick and writes today's total to `~/.local/state/pomodoro/work-today.json`. The Work target is 8 h of Work Minutes per Work Day. The phase running when the target is reached is the day's last: it finishes, then the timer goes idle, as SPEC-005 describes for 17:00. Auto-start runs from 06:00 until the target is reached, with no end hour. A native-messaging bridge in `pomodoro/bridge/` reads the file for the browser extension.

## User Stories

1. As a user, I want only the minutes I spend in my work apps during a Work Block to count, so that browsing or chatting does not unlock my feeds.
2. As a user, I want Breaks, the finished-break wait, idle time, Disabled and locked time to count for nothing, so that rest never counts as work.
3. As a user, I want today's total in a file, so that the browser extension can unlock feeds once I reach eight hours.
4. As a user, I want the day to stop once my eight hours are done, not at a clock time, so that a long morning is not cut short and a short day is not padded.
5. As a user, I want a block I start by hand after the target to run normally, so that working late is never obstructed.
6. As a user, I want Auto-start to start from 06:00 and to stay quiet once the target is reached, so that the timer neither starts too early nor keeps going after my day is done.
7. As a user, I want the Work apps list editable on the settings page, so that I can name the apps I work in.
8. As a user, I want to be told when focused-app detection is unavailable, so that I know why no Work Minutes are counted.
9. As a user, I want the total to start from zero each local day and never back-fill the time the widget was off, so that restarts do not invent work.

## Scenarios

See "Work Minutes (SPEC-007)" and the amended "End-of-day stop" and "Working-hours gate" sections in `features/pomodoro.feature`.

## Implementation Decisions

- **Machine (pure, the test seam).** `plasmoid/contents/ui/pomodoro-machine.js` owns the rules: `parseWorkApps`, `isWorkApp`, `accrueWork`, `workInfo`, `formatHm`, `workStateJson`, the Working-hours predicate `inWorkingHours(state, now)` (06:00 onward, and the day's Work target not yet reached), and the end-of-day predicate `crossedEndOfDay`.
- **Constants.** `WORK_TARGET_MS = 8 h`, `WORK_ACCRUE_MAX_STEP_MS = 120 000`, `DEFAULT_WORK_APPS` (the fifteen seeds, in the order the settings field shows them), `WORKING_HOURS_START_MIN = 360`.
- **Accrual.** `accrueWork` runs on every 1 s tick, before the phase machine, so a target reached inside a block is recorded before that block's expiry is judged. It credits only the interval inside a Work Block that is unpaused and focused on a Work App. The interval starts at the latest of the last accrual, the block's start and the Work Day's 06:00 start (SPEC-008). It ends at the earlier of now and the block's own deadline, so a Break never counts. One call credits at most 120 s, so a resume after sleep never back-fills. A non-finite `now` changes nothing; non-finite stored values read as zero.
- **Target instant.** `workTargetReachedAt` is the crossing instant inside the accrual step, not the tick's `now`. A target reached in the last second of a block would otherwise be judged as falling in the following Break.
- **End-of-day rule.** The phase is the day's last when `phaseStartedAt <= workTargetReachedAt <= expiry`. The 48-hour plausibility guard of SPEC-005 is dropped, because a block paused over a weekend must still end the day after its resume. A missing or non-positive instant is unknown, and the rule is off.
- **Resume keeps the start.** A resumed Paused Work Block keeps its original `phaseStartedAt`. The target is judged on the block that reached it, paused or not. This replaces SPEC-005's "fresh phase on resume", which only made sense for the 17:00 rule.
- **Focused app.** `ActiveAppMonitor.qml` reads `org.kde.taskmanager`'s `TasksModel` (`groupMode: GroupDisabled`, `filterByScreen`, `filterByVirtualDesktop` and `filterByActivity` all false). It reads `activeTask`, then `data(index, TaskManager.AbstractTasksModel.AppId)`, falling back to `AppName`, lowercased. It refreshes on `activeTaskChanged`, `dataChanged` and `modelReset`, and once a second. The module is Loader-wrapped; when it is missing the app id is `""`, so no Work Minutes count (strict).
- **Persistence.** The snapshot gains `workDay`, `workedMs` and `workTargetReachedAt`. `lastAccrueAt` is never persisted, so a restart only records the instant on its first tick. Writes (snapshot and state file together) happen at startup, on a Work Day change (06:00, SPEC-008), on reaching the target, at most every 30 s while accruing, and once more when accrual stops.
- **State-file writer.** `WorkStateWriter.qml` runs `printf` into a temporary file and then `mv` onto the target, through `P5Support.DataSource { engine: "executable" }`. One command runs at a time, and the newest value waits behind it. A source is disconnected when it finishes, and a 15 s watchdog frees the slot if the engine never answers. The machine builds the JSON and refuses anything outside its strict pattern, so only digits, `.`, `-`, letters and JSON punctuation can reach the shell.
- **Settings.** `workApps` (String, default `DEFAULT_WORK_APPS`) is edited on the settings page. The field commits on Enter or focus loss, and its hint reads "Comma-separated app ids. Only time in these apps during a Work Block counts." When focus detection is unavailable the hint reads "Focused-app detection unavailable: no Work Minutes are counted."
- **Popup.** A "Worked today h:mm / 8:00" line sits under the Cycle caption.
- **Notification.** The end-of-day notice reads "8 hours done — Pomodoro stopped."
- **Lock-source outage.** An outage marks the session locked but does not pause a running Work Block (SPEC-003). Such a block therefore counts while its focused app is a Work App. A real lock always pauses the block, so the locked-screen rule still holds.

## State-file contract

The browser bridge reads one file.

- **Path:** `~/.local/state/pomodoro/work-today.json`, replaced atomically (written to `work-today.json.tmp`, then renamed).
- **Body:** a single JSON object on one line, with no trailing newline:
  `{"dayKey":"2026-12-07","workedMinutes":312.5,"updatedAt":1765100000000}`
  - `dayKey`: the Work Day key of the total (SPEC-008), `YYYY-MM-DD`: the local calendar date on which the Work Day started. A Work Day runs from 06:00 local time to the next 06:00, so 05:59 on 12 December is still the Work Day of 11 December.
  - `workedMinutes`: the day's Work Minutes, rounded to two decimals.
  - `updatedAt`: the epoch milliseconds of the write.
- **Trust rule for readers:** the total is the current Work Day's only when `dayKey` equals the reader's current Work Day key, the date of the latest local 06:00 at or before now. Any other `dayKey` means zero. A file that is missing or malformed means zero.
- **Freshness:** a file may trail the widget by up to 30 s while Work Minutes accrue. `updatedAt` says when it was written.

## Testing Decisions

- **Machine.** `tests/tst_machine.qml`: the `test_work_*` cases (parsing, app matching, accrual gates, the 120 s cap, the deadline cap, midnight, the target instant, purity), the `test_target_*` cases (the end of the day in blocks, breaks, pauses, sleeps, restores, and the legacy and garbage guards), the `test_auto_*` and rebased `test_presenceTick_*` cases (the 06:00 gate and the target gate), and `test_workStateJson_*`.
- **Popup.** `tests/tst_full.qml`: the Worked-today line renders and follows the controller, the Work apps field commits its trimmed text, and the hint switches when focus detection is unavailable.
- **Timezone independence.** All instants are built from the local-time helpers (`localAt`, `atLocal`) on a fixed day anchor.
- **Adapters.** `ActiveAppMonitor` and `WorkStateWriter` are not in the gate. They were checked once by a scratch harness outside the repository: the monitor instantiates headlessly and reports an empty app id; the writer writes the file through the real executable engine into a throwaway `HOME`, and the queued second value lands last.
- **Not verified headlessly.** The TaskManager's focused-window answers on a live Plasma session, and the browser side (the bridge is tested by `bridge/test_bridge.py`).

## Out of Scope

- The browser extension and the native-messaging bridge (`pomodoro/bridge/`).
- A configurable Work target or day boundary.
- A history of past days. Only today's total is kept.
- Counting focused time outside a Work Block, or pausing the count when a Break is taken early.
- Window focus on compositors that TaskManager does not report.
