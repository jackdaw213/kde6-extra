# SPEC 006: Daily cycle reset, sit/stand Desk Clock, three presets, compact popup

Status: ready-for-agent
Supersedes: the Desk Reminder parts of SPEC-002, the six-slot preset model of SPEC-002, and the "one constant card frame" rule of the popup rounds.
Amended by: `docs/SPEC-008-day-starts-0600.md`. The Cycle's day is the Work Day (it starts at 06:00 local time), not the calendar date: `cycleDay` holds the Work Day key and the Cycle count restarts at 06:00.

## Operator requests (verbatim intent)

1. The Large Break cycle does not reset after a day, so a Large Break can come after the first Work Block of the morning. Reset it every calendar day.
2. The sit/stand desk prompt must be a separate clock that runs whenever the computer is in use: 40 min sitting, then 20 min standing, repeat.
3. The desk clock needs its own pause button (meeting), separate from Pomodoro "Disable for now".
4. The panel shows the WORK clock, never the sit/stand clock.
5. Only three work-block presets, all editable. Seeds: 55/5 (default ★), 25/5, 45/15. 55/5 replaces 50/10.
6. Redesign the popup: the normal view must be compact and have its own height (today it is as tall as the settings page).

## Part A — Daily cycle reset (machine)

- New state field `cycleDay`: local calendar date key of the last counted Break, string `"YYYY-MM-DD"` built from `new Date(ms)` local getters. `""` = unknown.
- `enterBreak(state, atInstant)`: if `dayKey(atInstant) !== state.cycleDay`, the count starts from 0 before adding this break (`breakNo = 1`). Set `cycleDay = dayKey(atInstant)`.
- `delayWork` from a break still decrements `completedBlocks` (unchanged); `cycleDay` is left alone.
- A legacy snapshot without `cycleDay` therefore resets on its next Break. This fixes the operator's current stuck count.
- Export a pure helper `cycleInfo(state, now)` → `{ blockNo, cycleLength, largeNext }`: `blockNo` = the number of the Work Block that is running or will run next today (today's effective completed count + 1, where the count is 0 if `cycleDay !== dayKey(now)`); `largeNext` = the Break after that block is Large. During a break, `blockNo` = the block that just finished (= today's `completedBlocks`). The popup shows it.
- Persist `cycleDay` in the snapshot; restore it (string, else `""`).

## Part B — Desk Clock (machine + host)

Glossary: **Desk Clock** — an independent posture clock. Postures: `"sit"` (default 40 min) and `"stand"` (default 20 min). Replaces the Desk Reminder.

State fields (replace `deskDeadline`/`deskPausedRemainingMs`/`deskMinutes` semantics):
- `deskEnabled` (config, settings switch, default **true**).
- `deskSitMinutes` (config, default 40), `deskStandMinutes` (config, default 20); hostile values fall back to defaults via `saneMinutes`.
- `deskPosture`: `"sit" | "stand"`.
- `deskDeadline`: epoch ms end of the current posture period while the clock RUNS; 0 while frozen.
- `deskRemainingMs`: frozen remaining time while NOT running; 0 = "full period of the current posture".
- `deskDue`: the switch prompt is up. The prompt asks for the posture opposite to `deskPosture`.
- `deskUserPaused`: the operator's meeting pause (persisted).

Run condition (`deskRunning(state)`): `deskEnabled && !deskUserPaused && !locked && phase` is `idle`, `work` or `disabled` (NOT `break`, NOT `wait`). Pomodoro Disable does NOT stop it. A Paused Work Block does not matter (the lock already stops it).

Rules — implement as ONE function `deskSync(state, now)` that every `handle()` result and every `tick()` result passes through (after phase logic), so no intent needs its own desk code:
1. Not enabled → `deskDeadline=0, deskRemainingMs=0, deskDue=false, deskPosture="sit"`.
2. `deskDue` true → nothing counts (deadline 0) until acknowledged.
3. Should run and `deskDeadline===0` → `deskDeadline = now + (deskRemainingMs>0 ? deskRemainingMs : period(deskPosture))`, `deskRemainingMs=0`.
4. Should not run and `deskDeadline>0` → `deskRemainingMs = max(1, deskDeadline-now)`, `deskDeadline=0`.
5. Running and `now >= deskDeadline` → `deskDue=true`, `deskDeadline=0`, effect `chime` (overlay visibility is host-derived, see below).
- `deskAck` (prompt button "Done"): only when `deskDue`; flips `deskPosture`, `deskDue=false`, `deskRemainingMs=0`, `deskDeadline=0`, then `deskSync` starts the new period if running.
- `screenLocked`: the Desk Clock resets: `deskPosture="sit"`, `deskDue=false`, `deskDeadline=0`, `deskRemainingMs=0` (operator choice "restart at sitting"). On unlock `deskSync` starts a full sit period.
- New intents `deskPause` / `deskResume` set `deskUserPaused` true/false (freeze keeps the remaining time; resume continues it). `deskPause` while `deskDue` also clears `deskDue` (meeting: no prompt) and keeps the posture.
- Breaks: the clock freezes at break start and continues after the break/wait ends. A prompt that was due when a Break began stays due; it shows again after the Break.
- `disable` no longer touches desk fields. `endOfDay` no longer touches desk fields.
- Old Work-Block-only desk logic (`deskStep`, desk arming in `enterWork`, desk freeze in `screenLocked`/`screenUnlocked`, desk fields in `enterBreak`/`disable`/`endOfDay`) is removed in favor of `deskSync`.
- Effects `showDeskOverlay` / desk `hideOverlay` are no longer needed: the host derives overlay visibility.
- Export `deskInfo(state, now)` → `{ enabled, posture, running, userPaused, due, remainingMs }` for the UI (`remainingMs` = live time while running, frozen time otherwise, full period when 0).
- Restore after a plasmashell restart/reboot: start a fresh sit period (posture `"sit"`, deadline 0, remaining 0, due false), but keep `deskUserPaused` from the snapshot.

Host (main.qml):
- Overlay visibility is DERIVED: after every state change call `syncOverlay()`: open when `phase==="break" || phase==="wait" || deskDue`, else close. Keep the effects `chime`, `pauseMedia`, notify*; `showOverlay`/`hideOverlay` may remain as no-ops or be removed.
- The 1 s heartbeat runs whenever loaded (including Disabled), because the Desk Clock runs in Disabled.
- New config (main.xml): `deskReminderEnabled` default true (keep the key name), `deskSitMinutes` 40, `deskStandMinutes` 20. Remove `deskReminderMinutes`.
- Controller exposes: `deskInfo` (refreshed each tick), `deskText` (e.g. "Sitting · stand in 22:41", "Standing · sit in 04:05" (live mm:ss), "Desk clock paused", "Desk clock waits for the break to end"), `cycleText` (e.g. "Block 2 of 4" + " · large break next" when `largeNext`), functions `deskPause()`, `deskResume()`, `deskAck()`.
- The compact panel representation shows the WORK clock only (check that it never shows desk time).

Overlay (Overlay.qml): desk mode title "Time to stand up" when `deskPosture==="sit"`, "Time to sit down" when `"stand"`; body "Change your desk height."; button "Done — I switched" → `deskAck`. Break content still wins the window.

## Part C — Three editable presets

- Storage: NEW config key `workPresets` (JSON array of exactly 3 entries `{workMin, breakMin, largeBreakMin?}`), default `[{"workMin":55,"breakMin":5},{"workMin":25,"breakMin":5},{"workMin":45,"breakMin":15}]`. NEW key `defaultWorkPreset` (Int 0-2, default 0). The old `presets` and `defaultPreset` keys are removed from main.xml and ignored.
- Machine: replace the Built-in/six-slot model with `normalizePresets(raw)` → always 3 sane presets; a missing/garbage entry is replaced by the seed at that index. Labels are derived (`derivedLabel`). Remove `BUILTIN_SLOTS`, `builtinIndex`, `normalizePresetSlots`, `isSanePreset` if unused. `DEFAULT_PRESET` = 55/5.
- No add/delete: all three slots are always occupied and editable (Work, Break, Large; Large 0 = automatic rule). Duplicates are allowed.

## Part D — Compact popup (FullRepresentation.qml)

- Each page has its OWN height: `implicitHeight` and the Layout min/preferred/max hints (which plasmashell uses to size the popup) follow the visible page (main page compact; settings page taller). Use `visible` swapping (or a StackLayout/Loader) — the "constant frame" invariant is dropped. Keep the vertical scroll fallback for a short host.
- Main page, top to bottom:
  1. Header row: status heading ("Work 42:13", "Break 04:10", "Idle", "Break finished", "Disabled") + gear button (top right).
  2. Small caption: `ctrl.cycleText`.
  3. Presets: ONE row of three buttons (label "55/5", ★ on the default), click starts it; disabled while timing.
  4. Actions: "Start break now" + "Delay 5 min" (only while working; Delay only while `pendingBreak`), then "Disable for now"/"Enable". Hidden buttons may collapse (no reserved space needed).
  5. Desk row (only when the Desk Clock is enabled): `ctrl.deskText` + a button "Pause desk clock" / "Resume desk clock".
- Settings page: default-preset picker (3 buttons), three editor rows (Work, Break, Large spin boxes, no delete), Desk Clock section (switch, Sit minutes spin 1-240, Stand minutes spin 1-240, short hint), Auto-start section (unchanged).
- Props from main.qml: `presetsJson` (workPresets), `defaultPreset` (0-2), `deskEnabled`, `deskSitMinutes`, `deskStandMinutes`, `autoStartEnabled`, `autoStartMinutes`, `lockSourceAvailable`; signals `presetsWritten(json)`, `defaultPresetWritten(i)`, `deskEnabledWritten(b)`, `deskSitMinutesWritten(n)`, `deskStandMinutesWritten(n)`, `autoStartEnabledWritten(b)`, `autoStartMinutesWritten(n)`.
- ctrl members the card uses: `phase, remainingText, pendingBreak, paused, cycleText, deskText, deskInfo, closePopup(), startPreset(p), startBreakNow(), delayBreak(), disable(), enable(), deskPause(), deskResume()`.

## Testing

- `tests/tst_machine.qml`: update/replace desk and preset tests; new tests for: daily reset (break on a new day is break 1, never Large; same day keeps counting; legacy no-`cycleDay` resets), `cycleInfo`, desk runs in idle/work/disabled, freezes in break/wait and resumes with the remaining time, freezes on `deskPause` and resumes, sit 40 → prompt → ack → stand 20 → prompt → ack → sit, lock resets to sit, disabled-setting clears, hostile minutes, prompt due at break start shows after the break, `normalizePresets`.
- `tests/tst_full.qml`: rewrite for the new layout (3-cell row, own page heights, desk row + pause button, settings sections, config writes). Keep the window-hosted geometry approach (nothing paints outside the frame).
- `./scripts/check.sh` must pass (the chime stage may fail inside the sandbox for an unrelated reason; report it, do not change it).
- Update README.md, CONTEXT.md (glossary: Desk Clock, Cycle daily reset, presets), features/pomodoro.feature.
