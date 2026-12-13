// Tests for the Pomodoro state machine (the one test seam).
// Pure behavior: intents + wall-clock time in, state + effects out.
import QtTest 1.0
import "../plasmoid/contents/ui/pomodoro-machine.js" as Machine

TestCase {
    name: "PomodoroMachine"

    // Fixed wall-clock anchor: Thu Jan 1 2026 06:00 LOCAL time, in epoch ms.
    // Local (not UTC) so the legacy tests read as a plausible local morning
    // (06:00 local, inside the SPEC-007 Auto-start hours), whatever the host
    // timezone: they span at most a few hours.
    readonly property real t0: new Date(2026, 0, 1, 6, 0, 0, 0).getTime()
    readonly property int min: 60000

    // Local wall-clock anchors (SPEC-004): instants are built with atLocal()
    // from a fixed day anchor, so tests pin "9:00 local time" itself and stay
    // timezone-independent. dayAnchor is the t0 day; satAnchor must be a
    // Saturday (asserted in the test, not trusted).
    readonly property date dayAnchor: new Date(2026, 0, 1)
    readonly property date satAnchor: new Date(2026, 0, 3)

    // Epoch ms of hour:minute local wall-clock time on the anchor's day.
    function atLocal(anchor, hour, minute) {
        var d = new Date(anchor);
        d.setHours(hour, minute, 0, 0);
        return d.getTime();
    }

    // Epoch ms of a local wall-clock instant on an explicit calendar date. Unlike
    // atLocal with +24 h arithmetic, it cannot land on the wrong date across a DST change.
    function localOn(year, month, day, hour, minute, sec) {
        return new Date(year, month, day, hour, minute, sec || 0, 0).getTime();
    }

    // The Work Day key of a calendar date: its noon falls inside that Work Day (SPEC-008).
    function workDayOn(year, month, day) {
        return Machine.workDayKey(localOn(year, month, day, 12, 0));
    }

    // The presence tests' unlock instant: 10:00 local on the t0 day — inside
    // Working hours (SPEC-004), so their presenceTicks exercise the Presence
    // window, not the hours gate. (They previously unlocked at the raw UTC t0,
    // whose local wall-clock meaning varies by host timezone.)
    readonly property real tUnlock: atLocal(dayAnchor, 10, 0)

    // A plain custom 50/10 payload for the tests (not a Built-in: there are none).
    function defaultPreset() {
        return { label: "50/10", workMin: 50, breakMin: 10 };
    }

    function freshState() {
        return Machine.initialState();
    }

    // --- Slice 1: start a preset from idle ---

    function test_startPreset_entersWorkPhaseWithDeadline() {
        var st = Machine.handle(freshState(),
                                { type: "startPreset", preset: defaultPreset() }, t0);
        compare(st.phase, "work");
        compare(st.deadline, t0 + 50 * 60000);
        compare(st.remainingMs(t0 + 60000), 49 * 60000);
        compare(st.preset.label, "50/10");
    }

    // --- Slice 2: work expiry starts the break ---

    function start50x10() {
        return Machine.handle(freshState(), { type: "startPreset", preset: defaultPreset() }, t0);
    }

    function test_workExpiry_startsBreakWithEffects() {
        var st = Machine.handle(start50x10(), { type: "tick" }, t0 + 50 * min + 1);
        compare(st.phase, "break");
        compare(st.deadline, t0 + 60 * min);      // anchored at the expiry instant
        compare(st.completedBlocks, 1);
        // The leading chime is the Desk Clock: its 40-min period ended during the block.
        compare(st.effects.map(function (e) { return e.type; }),
                ["chime", "showOverlay", "pauseMedia", "chime"]);
    }

    function test_breakNotCounted_beforeExpiry() {
        var st = Machine.handle(start50x10(), { type: "tick" }, t0 + 49 * min);
        compare(st.phase, "work");
        compare(st.completedBlocks, 0);
        // Only the Desk Clock's chime: its 40-min sit period ended during the block.
        compare(st.effects.map(function (e) { return e.type; }), ["chime"]);
    }

    // --- Slice 3: break expiry enables Continue ---

    function startBreak() {
        return Machine.handle(start50x10(), { type: "tick" }, t0 + 50 * min + 1);
    }

    function test_continueDisabled_duringBreak() {
        compare(startBreak().continueEnabled, false);
    }

    function test_breakExpiry_enablesContinueAndWaitIndefinitely() {
        var st = Machine.handle(startBreak(), { type: "tick" }, t0 + 60 * min + 12345);
        compare(st.phase, "wait");
        compare(st.continueEnabled, true);
        compare(st.deadline, 0);           // no deadline: overlay waits indefinitely
        compare(st.effects.length, 0);     // overlay stays up, nothing new fires
    }

    function test_continueEnabledSurvivesTicks() {
        var st = Machine.handle(startBreak(), { type: "tick" }, t0 + 60 * min + 1);
        st = Machine.handle(st, { type: "tick" }, t0 + 75 * min);
        compare(st.continueEnabled, true);
    }

    // --- Slice 4: returning to work (Continue / Skip) ---

    function test_continueInWait_startsFreshWorkOfSamePreset() {
        var wait = Machine.handle(startBreak(), { type: "tick" }, t0 + 60 * min + 1);
        var st = Machine.handle(wait, { type: "continue" }, t0 + 75 * min);
        compare(st.phase, "work");
        compare(st.deadline, t0 + 125 * min);   // fresh 50 minutes from NOW
        compare(st.preset.label, "50/10");
        compare(st.effects.map(function (e) { return e.type; }), ["hideOverlay"]);
    }

    function test_skipConfirmedDuringBreak_startsFreshWorkImmediately() {
        var st = Machine.handle(startBreak(), { type: "skipBreakConfirmed" }, t0 + 52 * min);
        compare(st.phase, "work");
        compare(st.deadline, t0 + 102 * min);
        compare(st.completedBlocks, 1);         // counted at break start; skip changes nothing
        compare(st.effects.map(function (e) { return e.type; }), ["hideOverlay"]);
    }

    function test_continueIgnored_whileButtonDisabled() {
        var st = Machine.handle(startBreak(), { type: "continue" }, t0 + 52 * min);
        compare(st.phase, "break");             // the button is grayed out; nothing happens
    }

    // --- Slice 5: delaying the break / cutting a delay short ---

    function test_delayBreak_resumesWorkAndDoesNotCountBreak() {
        var st = Machine.handle(startBreak(), { type: "delayBreak" }, t0 + 51 * min);
        compare(st.phase, "work");
        compare(st.deadline, t0 + 56 * min);    // now + 5 minutes
        compare(st.pendingBreak, true);
        compare(st.completedBlocks, 0);         // the aborted break is not counted
        compare(st.effects.map(function (e) { return e.type; }), ["hideOverlay"]);
    }

    function test_delayBreak_repeatedClicksAddFiveMinutes() {
        var st = Machine.handle(startBreak(), { type: "delayBreak" }, t0 + 51 * min);
        st = Machine.handle(st, { type: "tick" }, t0 + 52 * min);
        st = Machine.handle(st, { type: "delayBreak" }, t0 + 53 * min);
        compare(st.deadline, t0 + 58 * min);
        compare(st.pendingBreak, true);
        compare(st.completedBlocks, 0);
    }

    function test_startBreakNow_duringWork_startsDueBreakImmediately() {
        var st = Machine.handle(start50x10(), { type: "startBreakNow" }, t0 + 20 * min);
        compare(st.phase, "break");
        compare(st.deadline, t0 + 30 * min);
        compare(st.completedBlocks, 1);
        compare(st.effects.map(function (e) { return e.type; }),
                ["showOverlay", "pauseMedia", "chime"]);
    }

    // --- Slice 6: large break cadence ---

    // Drive one full work→break→skip cycle; returns the state with the next work block running.
    function workBreakSkip(st, workDeadlineMs) {
        st = Machine.handle(st, { type: "tick" }, workDeadlineMs + 1);
        if (st.phase !== "break")
            return st;
        return Machine.handle(st, { type: "skipBreakConfirmed" }, workDeadlineMs + 2 * min);
    }

    function test_fourthBreak_isLarge_derivedFromRule() {
        var st = start50x10();
        // Three normal (50-min work) blocks, each break skipped.
        st = workBreakSkip(st, t0 + 50 * min);
        st = workBreakSkip(st, t0 + 102 * min);
        st = workBreakSkip(st, t0 + 154 * min);
        // 4th block expires at t0+206m → LARGE break: breakMin 10 → 30 by rule.
        st = Machine.handle(st, { type: "tick" }, t0 + 206 * min);
        compare(st.phase, "break");
        compare(st.largeBreak, true);
        compare(st.deadline, t0 + 236 * min);   // expiry + 30 min
        compare(st.completedBlocks, 4);
    }

    function test_fourthBreak_largeOverriddenByPresetValue() {
        var preset = { label: "25/5+12", workMin: 25, breakMin: 5, largeBreakMin: 12 };
        var st = Machine.handle(freshState(), { type: "startPreset", preset: preset }, t0);
        st = workBreakSkip(st, t0 + 25 * min);
        st = workBreakSkip(st, t0 + 52 * min);
        st = workBreakSkip(st, t0 + 79 * min);
        st = Machine.handle(st, { type: "tick" }, t0 + 106 * min);
        compare(st.phase, "break");
        compare(st.largeBreak, true);
        compare(st.deadline, t0 + 118 * min);   // expiry + explicit 12 min
    }

    function test_skippedBreaksKeepCadenceHonest() {
        var st = start50x10();
        st = workBreakSkip(st, t0 + 50 * min);          // block 1, break skipped
        st = workBreakSkip(st, t0 + 102 * min);         // block 2
        st = workBreakSkip(st, t0 + 154 * min);         // block 3
        compare(st.completedBlocks, 3);
        st = Machine.handle(st, { type: "tick" }, t0 + 206 * min);  // block 4 → large
        compare(st.largeBreak, true);
    }

    // --- Slice 7: disable for a meeting, arbitrary preset payloads ---

    function test_disable_stopsEverything() {
        var st = Machine.handle(start50x10(), { type: "disable" }, t0 + 10 * min);
        compare(st.phase, "disabled");
        compare(st.deadline, 0);
        compare(st.effects.length, 0);          // no overlay was up
    }

    function test_disable_duringBreak_hidesOverlay() {
        var st = Machine.handle(startBreak(), { type: "disable" }, t0 + 55 * min);
        compare(st.phase, "disabled");
        compare(st.effects.map(function (e) { return e.type; }), ["hideOverlay"]);
    }

    function test_enable_startsFreshDefaultWorkBlock() {
        var dis = Machine.handle(start50x10(), { type: "disable" }, t0 + 10 * min);
        var st = Machine.handle(dis, { type: "enable" }, t0 + 40 * min);
        compare(st.phase, "work");
        compare(st.preset.workMin, 55);         // fresh default 55/5, not the old block
        compare(st.preset.breakMin, 5);
        compare(st.deadline, t0 + 95 * min);
        compare(st.completedBlocks, 0);
    }

    // --- Slice 14: Enable starts the Default Preset chosen in the card ---

    function test_enable_usesHostSuppliedDefaultPreset() {
        var dis = Machine.handle(start50x10(), { type: "disable" }, t0 + 10 * min);
        dis.defaultPreset = { label: "25/5", workMin: 25, breakMin: 5 };
        var st = Machine.handle(dis, { type: "enable" }, t0 + 40 * min);
        compare(st.preset.label, "25/5");        // the starred slot, not list position
        compare(st.deadline, t0 + 65 * min);
    }


    function test_enable_withoutHostDefault_usesTheDefault55x5() {
        var dis = Machine.handle(start50x10(), { type: "disable" }, t0 + 10 * min);
        dis.defaultPreset = null;
        var st = Machine.handle(dis, { type: "enable" }, t0 + 40 * min);
        compare(st.preset.label, "55/5");
    }

    function test_enable_withGarbageHostDefault_degradesToDefault55x5() {
        var dis = Machine.handle(start50x10(), { type: "disable" }, t0 + 10 * min);
        dis.defaultPreset = { label: "x", workMin: NaN, breakMin: -3 };
        var st = Machine.handle(dis, { type: "enable" }, t0 + 40 * min);
        compare(st.preset.workMin, 55);
        compare(st.preset.breakMin, 5);
    }

    function test_tickIgnored_whileDisabled() {
        var dis = Machine.handle(start50x10(), { type: "disable" }, t0 + 10 * min);
        var st = Machine.handle(dis, { type: "tick" }, t0 + 500 * min);
        compare(st.phase, "disabled");
    }

    // --- Slice 9: startPreset is a from-idle action ---

    function test_startPreset_refusedWhileTiming() {
        var brk = startBreak();
        var st = Machine.handle(brk, { type: "startPreset", preset: defaultPreset() }, t0 + 52 * min);
        compare(st.phase, "break");          // use Continue/Skip during a break, not presets

        var work = start50x10();
        st = Machine.handle(work, { type: "startPreset", preset: defaultPreset() }, t0 + 10 * min);
        compare(st.phase, "work");           // presets must not restart a running block
        compare(st.deadline, t0 + 50 * min); // state unchanged
    }

    function test_startPreset_fromWait_startsChosenPreset_andHidesOverlay() {
        // Break finished; overlay waits indefinitely. Picking a different preset
        // must start that block (not silently do nothing or force the default).
        var wait = Machine.handle(startBreak(), { type: "tick" }, t0 + 61 * min);
        var st = Machine.handle(wait, { type: "startPreset",
            preset: { label: "25/5", workMin: 25, breakMin: 5 } }, t0 + 75 * min);
        compare(st.phase, "work");
        compare(st.preset.label, "25/5");
        compare(st.deadline, t0 + 75 * min + 25 * min);
        var hid = st.effects.some(function (e) { return e.type === "hideOverlay"; });
        compare(hid, true); // the waiting overlay must go away
    }

    function test_startPreset_fromDisabled_startsChosenPreset() {
        // Meeting mode: every preset button must work, not only Enable's default.
        var dis = Machine.handle(start50x10(), { type: "disable" }, t0 + 10 * min);
        var st = Machine.handle(dis, { type: "startPreset",
            preset: { label: "45/15", workMin: 45, breakMin: 15 } }, t0 + 12 * min);
        compare(st.phase, "work");
        compare(st.preset.label, "45/15");
        compare(st.deadline, t0 + 12 * min + 45 * min);
    }

    function test_customValues_governBlockLikePreset() {
        // The machine starts ANY {workMin,breakMin} preset payload — this
        // powers user presets and restored snapshots. There is no separate
        // Custom one-off UI row anymore (removed with the card overhaul).
        var st = Machine.handle(freshState(),
                                { type: "startPreset", preset: { label: "custom", workMin: 37, breakMin: 9 } }, t0);
        compare(st.deadline, t0 + 37 * min);
        st = Machine.handle(st, { type: "tick" }, t0 + 37 * min + 1);
        compare(st.phase, "break");
        compare(st.largeBreak, false);
        compare(st.deadline, t0 + 46 * min);    // 9-minute break
    }

    function test_largeBreakDerivation_tiers() {
        compare(Machine.largeBreakMinutes(5), 20);
        compare(Machine.largeBreakMinutes(6), 20);
        compare(Machine.largeBreakMinutes(7), 30);
        compare(Machine.largeBreakMinutes(12), 30);
        compare(Machine.largeBreakMinutes(13), 40);
        compare(Machine.largeBreakMinutes(20), 40);
    }

    // --- SPEC-006 Part B: the Desk Clock (independent sit/stand posture clock) ---

    // Copies a state with some fields overridden (raw config / restore shapes).
    function withFields(st, fields) {
        return Machine.decorate(Object.assign({}, st, fields));
    }

    // A work block of 30 min, so a 40-min sit period has 10 min left at a break.
    function thirtyMin() {
        return { label: "30/5", workMin: 30, breakMin: 5 };
    }

    function test_desk_defaults_areOnSittingWith40And20() {
        var st = freshState();
        compare(st.deskEnabled, true);
        compare(st.deskSitMinutes, 40);
        compare(st.deskStandMinutes, 20);
        compare(st.deskPosture, "sit");
        compare(st.deskDeadline, 0);
        compare(st.deskRemainingMs, 0);
        compare(st.deskDue, false);
        compare(st.deskUserPaused, false);
        verify(st.deskMinutes === undefined, "deskMinutes is removed");
        verify(st.deskPausedRemainingMs === undefined, "deskPausedRemainingMs is removed");
    }

    function test_desk_runsFromTheFirstSync_inIdle() {
        var st = Machine.tick(freshState(), t0);
        compare(st.phase, "idle");
        compare(st.deskDeadline, t0 + 40 * min);
        compare(st.effects.length, 0);
    }

    function test_desk_runsInWork_andInDisabled_andDisableDoesNotTouchIt() {
        var w = Machine.handle(freshState(), { type: "startPreset", preset: defaultPreset() }, t0);
        compare(w.deskDeadline, t0 + 40 * min);
        var d = Machine.handle(w, { type: "disable" }, t0 + 10 * min);
        compare(d.phase, "disabled");
        compare(d.deskDeadline, t0 + 40 * min);     // the Pomodoro pause does not stop the Desk Clock
        var due = Machine.tick(d, t0 + 40 * min);
        compare(due.deskDue, true);
    }

    function test_desk_startingWorkDoesNotRestartThePosturePeriod() {
        var st = Machine.tick(freshState(), t0);
        var w = Machine.handle(st, { type: "startPreset", preset: defaultPreset() }, t0 + 10 * min);
        compare(w.deskDeadline, t0 + 40 * min);
    }

    function test_desk_breakFreezesAtBreakStart_andResumesAfterWait() {
        var st = Machine.handle(freshState(), { type: "startPreset", preset: thirtyMin() }, t0);
        st = Machine.tick(st, t0 + 30 * min + 1);     // break anchored at the expiry
        compare(st.phase, "break");
        compare(st.deskDeadline, 0);
        compare(st.deskRemainingMs, 10 * min);        // 40 - 30, frozen at the break start
        st = Machine.tick(st, t0 + 34 * min);
        compare(st.deskRemainingMs, 10 * min);        // still frozen mid-break
        st = Machine.tick(st, t0 + 35 * min + 1);     // break over: wait
        compare(st.phase, "wait");
        compare(st.deskRemainingMs, 10 * min);
        st = Machine.handle(st, { type: "continue" }, t0 + 100 * min);
        compare(st.phase, "work");
        compare(st.deskDeadline, t0 + 110 * min);     // the 10 min left, from now
        compare(st.deskRemainingMs, 0);
    }

    function test_desk_breakFreezesAtTheBreakAnchor_notAtALateTick() {
        var st = Machine.handle(freshState(), { type: "startPreset", preset: thirtyMin() }, t0);
        st = Machine.tick(st, t0 + 33 * min);         // tick 3 min late, still in the break
        compare(st.phase, "break");
        compare(st.deskRemainingMs, 10 * min);        // frozen at 30 min, not at 33
    }

    function test_desk_lateTickPastDeskDeadline_promptIsDueNotLost() {
        var st = Machine.handle(withFields(freshState(), { deskSitMinutes: 10 }),
                                { type: "startPreset", preset: thirtyMin() }, t0);
        st = Machine.tick(st, t0 + 60 * min);         // the 10-min period and the block both expired
        compare(st.phase, "wait");
        compare(st.deskDue, true);
        compare(st.deskDeadline, 0);
        compare(st.effects.map(function (e) { return e.type; }),
                ["chime", "showOverlay", "pauseMedia", "chime"]);
    }

    function test_desk_sitPeriod_firesOnceAndPromptStaysDue() {
        var st = Machine.tick(freshState(), t0);
        var due = Machine.tick(st, t0 + 40 * min);
        compare(due.deskDue, true);
        compare(due.deskDeadline, 0);
        compare(due.effects.map(function (e) { return e.type; }), ["chime"]);
        var later = Machine.tick(due, t0 + 45 * min);
        compare(later.deskDue, true);
        compare(later.effects.length, 0);            // no second chime
    }

    function test_desk_sitThenStand_cycle() {
        var st = Machine.tick(freshState(), t0);
        var due = Machine.tick(st, t0 + 40 * min);
        compare(due.deskPosture, "sit");
        var stand = Machine.handle(due, { type: "deskAck" }, t0 + 41 * min);
        compare(stand.deskPosture, "stand");
        compare(stand.deskDue, false);
        compare(stand.deskDeadline, t0 + 61 * min);  // a 20-min stand period from the ack
        var standDue = Machine.tick(stand, t0 + 61 * min);
        compare(standDue.deskDue, true);
        compare(standDue.deskPosture, "stand");
        var sit = Machine.handle(standDue, { type: "deskAck" }, t0 + 62 * min);
        compare(sit.deskPosture, "sit");
        compare(sit.deskDeadline, t0 + 102 * min);   // a 40-min sit period again
    }

    function test_desk_ackWithoutDuePromptIsIdentityNoop() {
        var st = Machine.tick(freshState(), t0);
        var after = Machine.handle(st, { type: "deskAck" }, t0 + min);
        verify(after === st, "no prompt: the same state object");
    }

    function test_desk_pauseFreezesKeepingRemaining_resumeContinues() {
        var st = Machine.tick(freshState(), t0);
        var p = Machine.handle(st, { type: "deskPause" }, t0 + 15 * min);
        compare(p.deskUserPaused, true);
        compare(p.deskDeadline, 0);
        compare(p.deskRemainingMs, 25 * min);
        var still = Machine.tick(p, t0 + 90 * min);
        compare(still.deskDue, false);                // paused: no prompt however long
        compare(still.deskRemainingMs, 25 * min);
        var r = Machine.handle(still, { type: "deskResume" }, t0 + 100 * min);
        compare(r.deskUserPaused, false);
        compare(r.deskDeadline, t0 + 125 * min);
    }

    function test_desk_pauseWhileDue_clearsPrompt_keepsPosture() {
        var due = Machine.tick(Machine.tick(freshState(), t0), t0 + 40 * min);
        compare(due.deskDue, true);
        var p = Machine.handle(due, { type: "deskPause" }, t0 + 41 * min);
        compare(p.deskDue, false);
        compare(p.deskPosture, "sit");
        compare(p.deskUserPaused, true);
        compare(p.deskRemainingMs, 0);
        var r = Machine.handle(p, { type: "deskResume" }, t0 + 50 * min);
        compare(r.deskDeadline, t0 + 90 * min);      // a fresh full sit period
    }

    function test_desk_lockResetsToSitting_evenWhenNoWorkBlockRuns() {
        var due = Machine.tick(Machine.tick(freshState(), t0), t0 + 40 * min);
        var stand = Machine.handle(due, { type: "deskAck" }, t0 + 41 * min);
        compare(stand.deskPosture, "stand");
        var locked = Machine.handle(stand, { type: "screenLocked" }, t0 + 45 * min);
        compare(locked.deskPosture, "sit");
        compare(locked.deskDeadline, 0);
        compare(locked.deskRemainingMs, 0);
        compare(locked.deskDue, false);
        var unlocked = Machine.handle(locked, { type: "screenUnlocked" }, t0 + 60 * min);
        compare(unlocked.deskDeadline, t0 + 100 * min); // a full sit period from the unlock
    }

    function test_desk_lockClearsADuePrompt() {
        var due = Machine.tick(Machine.tick(freshState(), t0), t0 + 40 * min);
        var locked = Machine.handle(due, { type: "screenLocked" }, t0 + 41 * min);
        compare(locked.deskDue, false);
        compare(locked.deskPosture, "sit");
    }

    function test_desk_settingOff_clearsEverything_andOnStartsSitting() {
        var due = Machine.tick(Machine.tick(freshState(), t0), t0 + 40 * min);
        var off = Machine.tick(withFields(due, { deskEnabled: false }), t0 + 41 * min);
        compare(off.deskDeadline, 0);
        compare(off.deskRemainingMs, 0);
        compare(off.deskDue, false);
        compare(off.deskPosture, "sit");
        var on = Machine.tick(withFields(off, { deskEnabled: true }), t0 + 42 * min);
        compare(on.deskDeadline, t0 + 82 * min);
    }

    function test_desk_hostileMinutes_fallBackToDefaults() {
        var st = Machine.tick(withFields(freshState(),
            { deskSitMinutes: NaN, deskStandMinutes: -5 }), t0);
        compare(st.deskDeadline, t0 + 40 * min);
        var stand = Machine.tick(withFields(freshState(),
            { deskPosture: "stand", deskStandMinutes: "junk", deskSitMinutes: Infinity }), t0);
        compare(stand.deskDeadline, t0 + 20 * min);
    }

    function test_desk_configuredMinutes_governThePeriods() {
        var st = Machine.tick(withFields(freshState(),
            { deskSitMinutes: 10, deskStandMinutes: 5 }), t0);
        compare(st.deskDeadline, t0 + 10 * min);
        var stand = Machine.handle(Machine.tick(st, t0 + 10 * min), { type: "deskAck" }, t0 + 11 * min);
        compare(stand.deskDeadline, t0 + 16 * min);
    }

    function test_desk_promptDueAtBreakStart_staysDue_andShowsAfterTheBreak() {
        var st = Machine.handle(withFields(freshState(), { deskSitMinutes: 10 }),
                                { type: "startPreset", preset: thirtyMin() }, t0);
        st = Machine.tick(st, t0 + 10 * min);
        compare(st.deskDue, true);
        st = Machine.tick(st, t0 + 30 * min + 1);     // the break starts while the prompt is up
        compare(st.phase, "break");
        compare(st.deskDue, true);
        compare(st.deskDeadline, 0);
        st = Machine.tick(st, t0 + 35 * min + 1);
        compare(st.phase, "wait");
        compare(st.deskDue, true);
        st = Machine.handle(st, { type: "continue" }, t0 + 40 * min);
        compare(st.deskDue, true);                    // still asking after the break
        var acked = Machine.handle(st, { type: "deskAck" }, t0 + 41 * min);
        compare(acked.deskPosture, "stand");
        compare(acked.deskDeadline, t0 + 61 * min);
    }

    function test_desk_pomodoroDisable_keepsPromptUp() {
        var due = Machine.tick(Machine.tick(freshState(), t0), t0 + 40 * min);
        var d = Machine.handle(due, { type: "disable" }, t0 + 41 * min);
        compare(d.deskDue, true);
        compare(d.effects.length, 0);                 // no break/wait overlay to hide
    }

    function test_desk_deskInfo_reportsRunningFrozenAndFullPeriod() {
        var st = Machine.tick(freshState(), t0);
        var info = Machine.deskInfo(st, t0 + 10 * min);
        compare(info.enabled, true);
        compare(info.posture, "sit");
        compare(info.running, true);
        compare(info.userPaused, false);
        compare(info.due, false);
        compare(info.remainingMs, 30 * min);
        var p = Machine.handle(st, { type: "deskPause" }, t0 + 10 * min);
        info = Machine.deskInfo(p, t0 + 20 * min);
        compare(info.running, false);
        compare(info.userPaused, true);
        compare(info.remainingMs, 30 * min);          // frozen, not live
        var fresh = Machine.deskInfo(freshState(), t0);
        compare(fresh.remainingMs, 40 * min);         // nothing recorded: a full period
        var br = Machine.deskInfo(startBreak(), t0 + 55 * min);
        compare(br.running, false);
        var off = Machine.deskInfo(withFields(freshState(), { deskEnabled: false }), t0);
        compare(off.enabled, false);
        compare(off.running, false);
    }

    function test_desk_deskRunning_truthTable() {
        verify(Machine.deskRunning(freshState()), "idle");
        verify(Machine.deskRunning(start50x10()), "work");
        verify(Machine.deskRunning(Machine.handle(start50x10(), { type: "disable" }, t0 + min)),
               "disabled");
        verify(!Machine.deskRunning(startBreak()), "break");
        verify(!Machine.deskRunning(Machine.handle(startBreak(), { type: "tick" }, t0 + 61 * min)),
               "wait");
        verify(!Machine.deskRunning(withFields(freshState(), { locked: true })), "locked");
        verify(!Machine.deskRunning(withFields(freshState(), { deskUserPaused: true })), "paused");
        verify(!Machine.deskRunning(withFields(freshState(), { deskEnabled: false })), "off");
    }

    function test_desk_deskSync_isIdentityWhenNothingChanges() {
        var st = Machine.tick(freshState(), t0);
        verify(Machine.deskSync(st, t0 + min) === st, "running, counting: same object");
        var off = Machine.deskSync(withFields(st, { deskEnabled: false }), t0);
        verify(Machine.deskSync(off, t0) === off, "off and reset: same object");
        var noop = Machine.handle(st, { type: "deskResume" }, t0 + min);
        verify(noop === st, "a no-op intent keeps its identity");
    }


    // --- Slice 8: wall-clock restore across restarts ---

    function test_restartBeforeDeadline_resumesIntact() {
        var st = Machine.handle(start50x10(), { type: "tick" }, t0 + 30 * min);
        compare(st.phase, "work");
        compare(st.deadline, t0 + 50 * min);    // original deadline untouched
        compare(st.effects.length, 0);
    }

    function test_deadlineLongPastAtRestore_breakAnchoredAtOriginalExpiry() {
        // Session was away past the work deadline; back mid-break.
        var st = Machine.handle(start50x10(), { type: "tick" }, t0 + 55 * min);
        compare(st.phase, "break");
        compare(st.deadline, t0 + 60 * min);    // anchored at expiry instant, not restart
        compare(st.completedBlocks, 1);
    }

    function test_everythingExpiredAtRestore_landsInWaitInOneTick() {
        var st = Machine.handle(start50x10(), { type: "tick" }, t0 + 80 * min);
        compare(st.phase, "wait");
        compare(st.continueEnabled, true);
        compare(st.completedBlocks, 1);
    }

    // --- Slice 9: hostile minute values must degrade safely, never hang ---
    // NOTE: keep the loops inline in every test below. This qmllint 6.12 build
    // crashes (silent exit 255) when certain test functions call locally-defined
    // helpers, so the Slice 9 tests deliberately contain no helper calls.

    function test_nanWorkMin_doesNotHangTheTimer() {
        // workMin: NaN used to yield deadline NaN — the timer hung in "work" forever.
        var st = Machine.handle(freshState(), { type: "startPreset",
            preset: { label: "g", workMin: NaN, breakMin: 10 } }, t0);
        st = Machine.handle(st, { type: "tick" }, t0 + 365 * 24 * 60 * min);
        verify(st.phase !== "work", "timer must not hang; got " + st.phase);
        verify(isFinite(st.deadline));
    }

    function test_nonpositiveWorkMin_fallsBackToDefault() {
        var st = Machine.handle(freshState(), { type: "startPreset",
            preset: { label: "g", workMin: 0, breakMin: 10 } }, t0);
        compare(st.deadline, t0 + 55 * min);
        st = Machine.handle(freshState(), { type: "startPreset",
            preset: { label: "g", workMin: -20, breakMin: 10 } }, t0);
        compare(st.deadline, t0 + 55 * min);
    }

    function test_negativeBreakMin_isStillEnforced() {
        // breakMin: -5 used to skip the rest entirely (instant wait).
        var st = Machine.handle(freshState(), { type: "startPreset",
            preset: { label: "g", workMin: 50, breakMin: -5 } }, t0);
        st = Machine.handle(st, { type: "tick" }, t0 + 50 * min);
        compare(st.phase, "break");
        compare(st.deadline, t0 + 55 * min); // default 5-minute break enforced
        compare(Machine.handle(st, { type: "tick" }, t0 + 54 * min).phase, "break");
    }

    function test_zeroOrNegativeLargeBreakMin_meansDerived() {
        // Editor contract: large break of 0 means derived automatically.
        // 0/-3/NaN used to win outright, producing an instant-over large break.
        // NOTE: no for/while loops with array subscripts here — this qmllint
        // 6.12 build crashes (silent exit 255) on subscript access inside any
        // for/while loop. forEach is the safe iteration idiom in this file.
        // Drives 3 full work→break→continue cycles inline, then lets the 4th
        // Work Block expire.
        [0, -3, NaN].forEach(function (jv) {
            var st = Machine.handle(freshState(), { type: "startPreset",
                preset: { label: "g", workMin: 50, breakMin: 10, largeBreakMin: jv } }, t0);
            var when = t0;
            for (let i = 0; i < 3; i++) {
                st = Machine.handle(st, { type: "tick" }, when + 50 * min); // work expires → break
                st = Machine.handle(st, { type: "tick" }, when + 61 * min); // break over → wait
                st = Machine.handle(st, { type: "continue" }, when + 61 * min); // fresh work
                when = when + 61 * min;
            }
            st = Machine.handle(st, { type: "tick" }, when + 50 * min); // 4th expires
            compare(st.phase, "break", "junk=" + jv);
            compare(st.largeBreak, true, "junk=" + jv);
            compare(st.deadline, when + 50 * min + 30 * min, // derived: break 10 → 30
                    "junk=" + jv);
        });
    }

    function test_validLargeBreakMin_stillWins() {
        var st = Machine.handle(freshState(), { type: "startPreset",
            preset: { label: "g", workMin: 50, breakMin: 10, largeBreakMin: 25 } }, t0);
        var when = t0;
        for (let i = 0; i < 3; i++) {
            st = Machine.handle(st, { type: "tick" }, when + 50 * min);
            st = Machine.handle(st, { type: "tick" }, when + 61 * min);
            st = Machine.handle(st, { type: "continue" }, when + 61 * min);
            when = when + 61 * min;
        }
        st = Machine.handle(st, { type: "tick" }, when + 50 * min);
        compare(st.deadline, when + 50 * min + 25 * min);
    }

    function test_rawSnapshotPreset_garbageBreaksDegradeSafely() {
        // Restore path: hand-edited config reaches enterBreak unfiltered, so the
        // machine itself must sanitize (build the state raw, as restore() does).
        var raw = Machine.decorate({
            phase: "work", deadline: t0 + 50 * min,
            preset: { label: "g", workMin: NaN, breakMin: -5, largeBreakMin: 0 },
            completedBlocks: 3, cycleLength: 4, cycleDay: Machine.workDayKey(t0),
            pendingBreak: false, continueEnabled: false, largeBreak: false, effects: []
        });
        var st = Machine.tick(raw, t0 + 50 * min);
        compare(st.phase, "break");
        compare(st.deadline, t0 + 50 * min + 20 * min); // fallback break 5, derived large 20
    }

    function test_zeroOrJunkCycleLength_fallsBackToDefault() {
        var mk = function (cycleLength) {
            return Machine.decorate({
                phase: "work", deadline: t0 + 50 * min,
                preset: { label: "g", workMin: 50, breakMin: 10 },
                completedBlocks: 3, cycleLength: cycleLength, cycleDay: Machine.workDayKey(t0),
                pendingBreak: false, continueEnabled: false, largeBreak: false, effects: []
            });
        };
        var st0 = Machine.tick(mk(0), t0 + 50 * min);
        compare(st0.largeBreak, true, "cycleLength 0 must fall back to 4 (4th block large)");
        var st1 = Machine.tick(mk(NaN), t0 + 50 * min);
        compare(st1.largeBreak, true, "cycleLength NaN must fall back to 4");
    }

    // --- SPEC-006 Part C: exactly three editable work presets ---
    // NOTE: no for/while loops with array subscripts in these tests — this lint
    // build crashes on that pattern (see the Slice 9 note above).

    function test_presets_garbageYieldsTheThreeSeeds() {
        [null, "not json", "{}", 42, "", "[]"].forEach(function (junk) {
            var r = Machine.normalizePresets(junk);
            compare(r.length, 3, "junk=" + junk);
            compare(r[0].label, "55/5", "junk=" + junk);
            compare(r[1].label, "25/5", "junk=" + junk);
            compare(r[2].label, "45/15", "junk=" + junk);
            compare(r[0].workMin, 55, "junk=" + junk);
            compare(r[0].breakMin, 5, "junk=" + junk);
        });
    }

    function test_presets_defaultsAreTheSeedsWithFiftyFiveFiveDefault() {
        compare(Machine.DEFAULT_PRESETS.length, 3);
        compare(Machine.DEFAULT_PRESET.label, "55/5");
        compare(Machine.DEFAULT_PRESET.workMin, 55);
        compare(Machine.DEFAULT_PRESET.breakMin, 5);
        compare(Machine.DEFAULT_PRESETS[2].label, "45/15");
        verify(Machine.DEFAULT_PRESET === Machine.DEFAULT_PRESETS[0]);
    }

    function test_presets_validJsonArray_isKeptAndRelabelled() {
        var r = Machine.normalizePresets(
            '[{"workMin":30,"breakMin":6},{"label":"Deep Work","workMin":90,"breakMin":12},' +
            '{"workMin":25,"breakMin":5,"largeBreakMin":15}]');
        compare(r[0].label, "30/6");
        compare(r[0].workMin, 30);
        compare(r[0].breakMin, 6);
        verify(r[0].largeBreakMin === undefined, "no explicit large: derived");
        compare(r[1].label, "90/12");                 // legacy names migrate to the derived label
        compare(r[2].largeBreakMin, 15);
    }

    function test_presets_garbageEntry_isReplacedBySeedAtItsIndex() {
        var r = Machine.normalizePresets(
            '[{"workMin":0,"breakMin":5},"nope",{"workMin":45,"breakMin":"x"}]');
        compare(r[0].label, "55/5");                  // zero work minutes
        compare(r[1].label, "25/5");                  // not an object
        compare(r[2].label, "45/15");                 // broken break minutes
    }

    function test_presets_nonArray_andMissingEntries_yieldSeeds() {
        var r = Machine.normalizePresets('[{"workMin":30,"breakMin":6}]');
        compare(r.length, 3);
        compare(r[0].label, "30/6");
        compare(r[1].label, "25/5");
        compare(r[2].label, "45/15");
        var extra = Machine.normalizePresets([
            { workMin: 40, breakMin: 4 }, { workMin: 41, breakMin: 4 },
            { workMin: 42, breakMin: 4 }, { workMin: 43, breakMin: 4 }]);
        compare(extra.length, 3);                     // never grows
        compare(extra[2].label, "42/4");
    }

    function test_presets_largeBreakMin_keptOnlyWhenPositive() {
        var r = Machine.normalizePresets([
            { workMin: 30, breakMin: 5, largeBreakMin: 0 },
            { workMin: 31, breakMin: 5, largeBreakMin: -4 },
            { workMin: 32, breakMin: 5, largeBreakMin: 22 }]);
        verify(r[0].largeBreakMin === undefined, "zero means derive");
        verify(r[1].largeBreakMin === undefined, "negative means derive");
        compare(r[2].largeBreakMin, 22);
    }

    function test_presets_duplicatesAreAllowed() {
        var r = Machine.normalizePresets([
            { workMin: 25, breakMin: 5 }, { workMin: 25, breakMin: 5 }, { workMin: 25, breakMin: 5 }]);
        compare(r[0].label, "25/5");
        compare(r[1].label, "25/5");
        compare(r[2].label, "25/5");
    }

    function test_derivedLabel_returnsWorkOverBreak() {
        compare(Machine.derivedLabel(25, 5), "25/5");
        compare(Machine.derivedLabel(55, 5), "55/5");
        compare(Machine.derivedLabel(45, 15), "45/15");
        compare(Machine.derivedLabel(90, 12), "90/12");
    }

    // --- Slice 17: normalized presets keep the explicit-large contract ---
    // The card editor writes {workMin, breakMin} plus largeBreakMin only when
    // >0. Regression: that exact shape must honor the auto rule vs the explicit
    // override at the 4th (Large) break.

    function test_normalizedPreset_omittedLargeBreak_usesAutoRule() {
        var presets = Machine.normalizePresets(
            '[{"workMin":55,"breakMin":5},{"workMin":25,"breakMin":5},{"workMin":40,"breakMin":4}]');
        var st = Machine.handle(freshState(), { type: "startPreset", preset: presets[2] }, t0);
        compare(st.preset.label, "40/4");
        var when = t0;
        for (let i = 0; i < 3; i++) {
            st = Machine.handle(st, { type: "tick" }, when + 40 * min); // work expires
            st = Machine.handle(st, { type: "tick" }, when + 45 * min); // break over
            st = Machine.handle(st, { type: "continue" }, when + 45 * min);
            when = when + 45 * min;
        }
        st = Machine.handle(st, { type: "tick" }, when + 40 * min);     // 4th expires
        compare(st.phase, "break");
        compare(st.largeBreak, true);
        compare(st.deadline, when + 40 * min + 20 * min);  // rule: break 4 → 20
    }

    function test_normalizedPreset_explicitLargeBreak_wins() {
        var presets = Machine.normalizePresets(
            '[{"workMin":55,"breakMin":5},{"workMin":25,"breakMin":5},' +
            '{"workMin":40,"breakMin":4,"largeBreakMin":45}]');
        var st = Machine.handle(freshState(), { type: "startPreset", preset: presets[2] }, t0);
        var when = t0;
        for (let i = 0; i < 3; i++) {
            st = Machine.handle(st, { type: "tick" }, when + 40 * min);
            st = Machine.handle(st, { type: "tick" }, when + 45 * min);
            st = Machine.handle(st, { type: "continue" }, when + 45 * min);
            when = when + 45 * min;
        }
        st = Machine.handle(st, { type: "tick" }, when + 40 * min);
        compare(st.phase, "break");
        compare(st.largeBreak, true);
        compare(st.deadline, when + 40 * min + 45 * min);  // explicit 45 wins
    }


    // --- Slice 18: Presence, lock pause and auto-start (SPEC-003) ---

    function autoState(enabled, minutes) {
        var st = Machine.initialState();
        st.autoStartEnabled = enabled === true;
        st.autoStartMinutes = minutes === undefined ? 5 : minutes;
        return st;
    }

    function test_initialState_presenceFields() {
        var st = Machine.initialState();
        compare(st.locked, false);
        compare(st.presenceSince, 0);
        compare(st.autoStartEnabled, false);
        compare(st.autoStartMinutes, 5);
        compare(st.autoStartArmed, false);
        compare(st.paused, false);
        compare(st.pausedRemainingMs, 0);
    }


    function test_screenLocked_pausesRunningWork_andResetsTheDesk() {
        var st = Machine.handle(start50x10(), { type: "screenLocked" }, t0 + 10 * min);
        compare(st.phase, "work");
        compare(st.locked, true);
        compare(st.presenceSince, 0);
        compare(st.paused, true);
        compare(st.pausedRemainingMs, 40 * min);
        compare(st.deadline, 0);
        compare(st.deskDeadline, 0);
        compare(st.deskRemainingMs, 0);
        compare(st.deskPosture, "sit");
        compare(st.effects.length, 0);
    }

    function test_screenLocked_whenAlreadyLocked_isIdentityNoop() {
        var locked = Machine.handle(start50x10(), { type: "screenLocked" }, t0 + 10 * min);
        var again = Machine.handle(locked, { type: "screenLocked" }, t0 + 11 * min);
        verify(again === locked, "a repeated lock observation must not clone state");
    }


    function test_screenUnlocked_resumesWork_andDeskStartsAFullSittingPeriod() {
        var locked = Machine.handle(start50x10(), { type: "screenLocked" }, t0 + 10 * min);
        var st = Machine.handle(locked, { type: "screenUnlocked" }, t0 + 40 * min);
        compare(st.locked, false);
        compare(st.presenceSince, t0 + 40 * min);
        compare(st.paused, false);
        compare(st.pausedRemainingMs, 0);
        compare(st.deadline, t0 + 40 * min + 40 * min);
        compare(st.deskDeadline, t0 + 40 * min + 40 * min);  // a full sit period from the unlock
        compare(st.effects.length, 0);
    }

    function test_screenUnlocked_whenAlreadyUnlocked_isIdentityNoop() {
        var opened = Machine.handle(autoState(true, 5), { type: "screenUnlocked" }, t0);
        compare(opened.presenceSince, t0);
        var again = Machine.handle(opened, { type: "screenUnlocked" }, t0 + 2 * min);
        verify(again === opened, "a repeated unlock observation must not reset the window");
    }

    function test_screenLocked_duringBreak_keepsWallClockDeadline() {
        var brk = startBreak();
        var st = Machine.handle(brk, { type: "screenLocked" }, t0 + 52 * min);
        compare(st.phase, "break");
        compare(st.locked, true);
        compare(st.paused, false);
        compare(st.deadline, t0 + 60 * min);
        compare(st.effects.length, 0);
    }

    function test_screenLocked_duringWait_keepsWait() {
        var wait = Machine.handle(startBreak(), { type: "tick" }, t0 + 61 * min);
        var st = Machine.handle(wait, { type: "screenLocked" }, t0 + 62 * min);
        compare(st.phase, "wait");
        compare(st.continueEnabled, true);
        compare(st.paused, false);
        compare(st.deadline, 0);
    }

    function test_screenLocked_preservesPendingBreak() {
        var delayed = Machine.handle(startBreak(), { type: "delayBreak" }, t0 + 51 * min);
        compare(delayed.pendingBreak, true);
        var locked = Machine.handle(delayed, { type: "screenLocked" }, t0 + 51 * min);
        compare(locked.pendingBreak, true);
        var st = Machine.handle(locked, { type: "screenUnlocked" }, t0 + 55 * min);
        compare(st.phase, "work");
        compare(st.pendingBreak, true);
        compare(st.deadline, t0 + 55 * min + 5 * min);
    }

    function test_screenLocked_whileDisabled_armsAutoStart() {
        var dis = Machine.handle(start50x10(), { type: "disable" }, t0 + 10 * min);
        compare(dis.autoStartArmed, false);
        var st = Machine.handle(dis, { type: "screenLocked" }, t0 + 12 * min);
        compare(st.phase, "disabled");
        compare(st.locked, true);
        compare(st.autoStartArmed, true);
    }

    function test_screenLocked_whileIdle_doesNotPause() {
        var st = Machine.handle(autoState(true, 5), { type: "screenLocked" }, t0 + 3 * min);
        compare(st.phase, "idle");
        compare(st.paused, false);
        compare(st.locked, true);
    }


    function test_screenLocked_whileDeskDue_clearsThePrompt_andFreezesWork() {
        var due = Machine.handle(start50x10(), { type: "tick" }, t0 + 40 * min);
        compare(due.deskDue, true);
        var locked = Machine.handle(due, { type: "screenLocked" }, t0 + 41 * min);
        compare(locked.paused, true);
        compare(locked.pausedRemainingMs, 9 * min);
        compare(locked.deskDue, false);
        compare(locked.deskPosture, "sit");
        var st = Machine.handle(locked, { type: "screenUnlocked" }, t0 + 42 * min);
        compare(st.deskDue, false);
        compare(st.deskDeadline, t0 + 42 * min + 40 * min);  // a fresh sit period
        compare(st.deadline, t0 + 42 * min + 9 * min);
    }

    function presenceOpened(enabled, minutes) {
        return Machine.handle(autoState(enabled, minutes), { type: "screenUnlocked" }, tUnlock);
    }

    function test_presenceTick_atWindow_startsDefault_andNotifiesOnce() {
        var st = Machine.handle(presenceOpened(true, 5), { type: "presenceTick" }, tUnlock + 5 * min);
        compare(st.phase, "work");
        compare(st.preset.label, "55/5");
        compare(st.deadline, tUnlock + 5 * min + 55 * min);
        compare(st.presenceSince, 0);
        compare(st.paused, false);
        compare(st.effects.length, 1);
        compare(st.effects[0].type, "notifyAutoStart");
        compare(st.effects[0].preset, "55/5");
        var chime = st.effects.some(function (e) { return e.type === "chime"; });
        compare(chime, false, "auto-start must never chime");
    }

    function test_presenceTick_belowWindow_doesNothing() {
        var st = Machine.handle(presenceOpened(true, 5), { type: "presenceTick" }, tUnlock + 5 * min - 1);
        compare(st.phase, "idle");
        compare(st.effects.length, 0);
    }

    function test_presenceTick_aboveWindow_starts() {
        var st = Machine.handle(presenceOpened(true, 5), { type: "presenceTick" }, tUnlock + 6 * min);
        compare(st.phase, "work");
        compare(st.preset.label, "55/5");
    }

    function test_presenceTick_usesDefaultPreset_andNotifiesItsLabel() {
        var st = presenceOpened(true, 5);
        st.defaultPreset = { label: "25/5", workMin: 25, breakMin: 5 };
        st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 5 * min);
        compare(st.phase, "work");
        compare(st.preset.label, "25/5");
        compare(st.deadline, tUnlock + 5 * min + 25 * min);
        compare(st.effects[0].preset, "25/5");
    }

    function test_presenceTick_missingStar_fallsBackToDefault55x5() {
        var st = presenceOpened(true, 5);
        st.defaultPreset = null;
        st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 5 * min);
        compare(st.phase, "work");
        compare(st.preset.label, "55/5");
        compare(st.effects[0].preset, "55/5");
    }

    function test_presenceTick_hostileStar_fallsBackToDefault55x5() {
        var st = presenceOpened(true, 5);
        st.defaultPreset = { label: "x", workMin: NaN, breakMin: -3 };
        st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 5 * min);
        compare(st.preset.workMin, 55);
        compare(st.preset.breakMin, 5);
        compare(st.effects[0].preset, "55/5");
    }

    function test_presenceTick_effectCarriesDerivedLabel() {
        // The notification names the preset's derived label, not a stale or
        // hand-edited stored label (SPEC-002 derived naming).
        var st = presenceOpened(true, 5);
        st.defaultPreset = { label: "Deep Work", workMin: 90, breakMin: 12 };
        st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 5 * min);
        compare(st.effects.length, 1);
        compare(st.effects[0].preset, "90/12");
    }

    function test_presenceTick_autoStartOff_neverStarts() {
        var st = Machine.handle(presenceOpened(false, 5), { type: "presenceTick" }, tUnlock + 60 * min);
        compare(st.phase, "idle");
        // Only the Desk Clock chime (its period ended while idle); no auto-start.
        compare(st.effects.map(function (e) { return e.type; }), ["chime"]);
    }

    function test_presenceTick_withoutPresenceWindow_neverStarts() {
        var st = Machine.handle(autoState(true, 5), { type: "presenceTick" }, tUnlock + 60 * min);
        compare(st.phase, "idle");
        compare(st.effects.length, 0);
    }

    function test_screenLock_resetsPresenceWindow() {
        // 3 unlocked minutes, then a lock: the window restarts on the next
        // unlock, so the old elapsed time cannot trigger a start.
        var st = Machine.handle(presenceOpened(true, 5), { type: "screenLocked" }, tUnlock + 3 * min);
        compare(st.presenceSince, 0);
        st = Machine.handle(st, { type: "screenUnlocked" }, tUnlock + 4 * min);
        st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 7 * min);
        compare(st.phase, "idle");
        st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 9 * min);
        compare(st.phase, "work");
    }

    function test_presenceTick_disabled_requiresLockReArm() {
        var st = presenceOpened(true, 5);
        st = Machine.handle(st, { type: "disable" }, tUnlock + 1 * min);
        st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 30 * min);
        compare(st.phase, "disabled");
        compare(st.effects.length, 0);
        // One lock re-arms; the next unlock's window triggers a start.
        st = Machine.handle(st, { type: "screenLocked" }, tUnlock + 31 * min);
        compare(st.autoStartArmed, true);
        st = Machine.handle(st, { type: "screenUnlocked" }, tUnlock + 32 * min);
        st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 37 * min);
        compare(st.phase, "work");
        compare(st.preset.label, "55/5");
    }

    function test_presenceTick_neverFiresFromWorkBreakOrWait() {
        var work = presenceOpened(true, 5);
        work = Machine.handle(work, { type: "startPreset", preset: defaultPreset() }, tUnlock);
        work.presenceSince = tUnlock;
        work = Machine.handle(work, { type: "presenceTick" }, tUnlock + 10 * min);
        compare(work.phase, "work");
        compare(work.effects.length, 0);

        var brk = presenceOpened(true, 5);
        brk = Machine.handle(brk, { type: "startPreset", preset: defaultPreset() }, tUnlock);
        brk = Machine.handle(brk, { type: "tick" }, tUnlock + 50 * min + 1);
        brk = Machine.handle(brk, { type: "tick" }, tUnlock + 50 * min + 2); // settle break effects
        brk.presenceSince = tUnlock;
        brk = Machine.handle(brk, { type: "presenceTick" }, tUnlock + 55 * min);
        compare(brk.phase, "break");
        compare(brk.effects.length, 0);

        var wait = presenceOpened(true, 5);
        wait = Machine.handle(wait, { type: "startPreset", preset: defaultPreset() }, tUnlock);
        wait = Machine.handle(wait, { type: "tick" }, tUnlock + 61 * min);
        wait = Machine.handle(wait, { type: "tick" }, tUnlock + 61 * min + 1); // settle wait effects
        wait.presenceSince = tUnlock;
        wait = Machine.handle(wait, { type: "presenceTick" }, tUnlock + 70 * min);
        compare(wait.phase, "wait");
        compare(wait.effects.length, 0);
    }

    function test_presenceTick_enablingMidWindow_doesNotResetExistingWindow() {
        // Enabling takes effect on the next tick; a window already past the
        // configured duration starts immediately (it is not restarted).
        var st = presenceOpened(false, 5);
        st.autoStartEnabled = true;
        st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 6 * min);
        compare(st.phase, "work");
    }

    function test_presenceTick_hostilePresenceValues_neverStart() {
        [0, -5, NaN, Infinity, tUnlock + 20 * min].forEach(function (since) {
            var st = autoState(true, 5);
            st.presenceSince = since;
            st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 10 * min);
            compare(st.phase, "idle", "presenceSince=" + since);
            compare(st.effects.length, 0, "presenceSince=" + since);
        });
    }

    function test_presenceTick_hostileMinutes_roundAndClamp() {
        // Junk falls back to 5; valid values round to an integer and clamp 1-60.
        [[NaN, 5], [0, 1], [-3, 1], [2.4, 2], [0.6, 1], [100, 60], [Infinity, 5]].forEach(function (pair) {
            var minutes = pair[0];
            var expected = pair[1];
            var below = autoState(true, minutes);
            below.presenceSince = tUnlock;
            below = Machine.handle(below, { type: "presenceTick" }, tUnlock + expected * min - 1);
            compare(below.phase, "idle", "minutes=" + minutes);
            var at = autoState(true, minutes);
            at.presenceSince = tUnlock;
            at = Machine.handle(at, { type: "presenceTick" }, tUnlock + expected * min);
            compare(at.phase, "work", "minutes=" + minutes);
        });
    }


    function test_presenceTick_withDeskDue_keepsThePromptUp() {
        // The Desk Clock is independent of the Pomodoro: a due prompt survives an auto-start.
        var st = autoState(true, 5);
        st.presenceSince = tUnlock;
        st.deskDue = true;
        st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 5 * min);
        compare(st.phase, "work");
        compare(st.deskDue, true);
        var types = st.effects.map(function (e) { return e.type; });
        compare(types.indexOf("hideOverlay"), -1);
        compare(types.indexOf("notifyAutoStart") >= 0, true);
        compare(types.indexOf("showOverlay"), -1);
        compare(types.indexOf("chime"), -1);
    }


    function test_presenceTick_startingWorkLeavesTheDeskClockRunning() {
        var st = Machine.tick(presenceOpened(true, 5), tUnlock + 1 * min);
        compare(st.deskDeadline, tUnlock + 40 * min);   // counting from the unlock
        st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 5 * min);
        compare(st.phase, "work");
        compare(st.deskDeadline, tUnlock + 40 * min);   // not restarted by the work block
    }

    // --- Slice 19: a Paused Work Block ignores ticks and clears on transitions ---


    function test_pausedTick_neitherExpiresWorkNorRunsTheDesk() {
        var locked = Machine.handle(start50x10(), { type: "screenLocked" }, t0 + 10 * min);
        // Far past the original work deadline and the desk period.
        var st = Machine.tick(locked, t0 + 300 * min);
        compare(st.phase, "work");
        compare(st.paused, true);
        compare(st.deadline, 0);
        compare(st.deskDeadline, 0);
        compare(st.deskDue, false);
        compare(st.pausedRemainingMs, 40 * min);
        compare(st.effects.length, 0);
        var types = st.effects.map(function (e) { return e.type; });
        compare(types.indexOf("showOverlay"), -1, "a paused block must not expire into a Break");
    }


    function test_pausedWork_restoredRaw_doesNotExpire_andResumesOnUnlock() {
        // Builds the exact raw state main.qml restores from a paused snapshot.
        var raw = Machine.decorate({
            phase: "work", deadline: 0,
            preset: { label: "50/10", workMin: 50, breakMin: 10 },
            completedBlocks: 0, cycleLength: 4,
            pendingBreak: false, continueEnabled: false, largeBreak: false,
            deskEnabled: true, deskSitMinutes: 40, deskStandMinutes: 20,
            deskPosture: "sit", deskDeadline: 0, deskRemainingMs: 0,
            deskDue: false, deskUserPaused: false,
            defaultPreset: null,
            autoStartEnabled: true, autoStartMinutes: 5, autoStartArmed: false,
            presenceSince: 0, locked: true,
            paused: true, pausedRemainingMs: 12 * min,
            effects: []
        });
        var st = Machine.tick(raw, t0 + 120 * min);
        compare(st.phase, "work");
        compare(st.paused, true);
        compare(st.pausedRemainingMs, 12 * min);
        compare(st.effects.length, 0);
        st = Machine.handle(st, { type: "screenUnlocked" }, t0 + 120 * min);
        compare(st.paused, false);
        compare(st.deadline, t0 + 120 * min + 12 * min);
        compare(st.deskDeadline, t0 + 120 * min + 40 * min);
    }

    function test_disable_clearsPauseFieldsAndDisarms() {
        var locked = Machine.handle(start50x10(), { type: "screenLocked" }, t0 + 10 * min);
        var st = Machine.handle(locked, { type: "disable" }, t0 + 20 * min);
        compare(st.phase, "disabled");
        compare(st.paused, false);
        compare(st.pausedRemainingMs, 0);
        compare(st.autoStartArmed, false);
    }

    function test_enterWork_clearsPauseFieldsAndPresenceWindow() {
        var st = autoState(true, 5);
        st.presenceSince = t0 - 10 * min;
        st.paused = true;
        st.pausedRemainingMs = 5 * min;
        st = Machine.handle(st, { type: "startPreset", preset: defaultPreset() }, t0);
        compare(st.phase, "work");
        compare(st.paused, false);
        compare(st.pausedRemainingMs, 0);
        compare(st.presenceSince, 0);
    }


    function test_screenLocked_withDeskOff_freezesWorkOnly() {
        var off = Machine.tick(withFields(start50x10(), { deskEnabled: false }), t0 + min);
        var st = Machine.handle(off, { type: "screenLocked" }, t0 + 10 * min);
        compare(st.pausedRemainingMs, 40 * min);
        compare(st.deskDeadline, 0);
        st = Machine.handle(st, { type: "screenUnlocked" }, t0 + 30 * min);
        compare(st.deadline, t0 + 30 * min + 40 * min);
        compare(st.deskDeadline, 0);                  // the off Desk Clock stays off
    }

    // --- Slice 20: paused edge cases found in review ---

    function test_delayBreak_whilePaused_extendsFrozenTime() {
        // A delayed break is a work phase with pendingBreak true. Locking it
        // pauses it; pressing Delay again must add five minutes to the frozen
        // remaining time, not write a live deadline that unlock overwrites.
        var delayed = Machine.handle(startBreak(), { type: "delayBreak" }, t0 + 51 * min);
        compare(delayed.phase, "work");
        compare(delayed.pendingBreak, true);
        var locked = Machine.handle(delayed, { type: "screenLocked" }, t0 + 52 * min);
        compare(locked.paused, true);
        compare(locked.pausedRemainingMs, 4 * min);
        var st = Machine.handle(locked, { type: "delayBreak" }, t0 + 53 * min);
        compare(st.phase, "work");
        compare(st.paused, true);
        compare(st.pendingBreak, true);
        compare(st.deadline, 0);
        compare(st.pausedRemainingMs, 9 * min);   // 4 left + the 5-minute extension
        st = Machine.handle(st, { type: "screenUnlocked" }, t0 + 60 * min);
        compare(st.paused, false);
        compare(st.deadline, t0 + 60 * min + 9 * min);
    }

    function test_startBreakNow_whilePaused_isRefused() {
        var locked = Machine.handle(start50x10(), { type: "screenLocked" }, t0 + 10 * min);
        var st = Machine.handle(locked, { type: "startBreakNow" }, t0 + 12 * min);
        verify(st === locked, "a paused block must refuse Start break now");
    }


    function test_screenLocked_atDeskDeadline_resetsTheDeskClock() {
        // Locking exactly at the desk deadline: the lock resets the Desk Clock, so
        // the unlock starts a fresh full sit period (no stale due prompt).
        var locked = Machine.handle(start50x10(), { type: "screenLocked" }, t0 + 40 * min);
        compare(locked.paused, true);
        compare(locked.deskDue, false);
        var resumed = Machine.handle(locked, { type: "screenUnlocked" }, t0 + 41 * min);
        compare(resumed.deskDeadline, t0 + 41 * min + 40 * min);
        var later = Machine.tick(resumed, t0 + 50 * min);
        compare(later.deskDue, false);
    }

    function test_screenLocked_afterAvailabilityLoss_stillArmsDisabled() {
        // A previous outage already marked the session locked. A real lock while
        // Disabled must still re-arm Auto-start despite the locked identity guard.
        var dis = Machine.handle(start50x10(), { type: "disable" }, t0 + 10 * min);
        var away = Machine.handle(dis, { type: "presenceUnavailable" }, t0 + 11 * min);
        compare(away.locked, true);
        compare(away.autoStartArmed, false);
        var locked = Machine.handle(away, { type: "screenLocked" }, t0 + 12 * min);
        compare(locked.autoStartArmed, true);
    }

    function test_screenLocked_afterRecovery_stillPausesRunningWork() {
        // While the lock source was unreadable the outage marked the session
        // locked but left the Work Block running. The first real observation
        // after recovery must still pause it, despite the locked identity guard.
        var away = Machine.handle(start50x10(), { type: "presenceUnavailable" }, t0 + 10 * min);
        compare(away.locked, true);
        compare(away.paused, false);
        var recovered = Machine.handle(away, { type: "screenLocked" }, t0 + 12 * min);
        compare(recovered.locked, true);
        compare(recovered.paused, true);
        compare(recovered.pausedRemainingMs, 38 * min);
    }

    function test_screenLocked_atWorkDeadline_keepsBreakAnchor() {
        // Locking at (or after) the work deadline must not pause a finished
        // block: the Break starts at the original expiry, so locked time is rest.
        var locked = Machine.handle(start50x10(), { type: "screenLocked" }, t0 + 50 * min);
        compare(locked.paused, false);
        compare(locked.deadline, t0 + 50 * min);
        var brk = Machine.tick(locked, t0 + 50 * min + 1);
        compare(brk.phase, "break");
        compare(brk.deadline, t0 + 60 * min);   // anchored at the original expiry
    }

    function test_presenceUnavailable_clearsWindowAndBlocksAutoStart() {
        var st = presenceOpened(true, 5);
        compare(st.presenceSince, tUnlock);
        st = Machine.handle(st, { type: "presenceUnavailable" }, tUnlock + 2 * min);
        compare(st.locked, true);
        compare(st.presenceSince, 0);
        st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 10 * min);
        compare(st.phase, "idle");
        compare(st.effects.length, 0);
    }

    function test_screenUnlocked_duringBreak_leavesDeadlineUntouched() {
        var brk = startBreak();
        brk = Machine.handle(brk, { type: "screenLocked" }, t0 + 52 * min);
        var st = Machine.handle(brk, { type: "screenUnlocked" }, t0 + 62 * min);
        compare(st.phase, "break");
        compare(st.deadline, t0 + 60 * min);
        compare(st.paused, false);
        compare(st.continueEnabled, false);
        st = Machine.handle(st, { type: "tick" }, t0 + 62 * min);
        compare(st.phase, "wait");
        compare(st.continueEnabled, true);
    }

    // --- SPEC-004 (amended by SPEC-007): Working-hours gate for Auto-start ---
    // Auto-start may fire from 06:00 local onward, every day, while today's Work
    // target is unmet (SPEC-007). Instants are built with atLocal() from the day
    // anchor, so the contract pinned is local wall-clock time, not a host timezone.

    function test_presenceTick_before0600_neverFires_andTheWindowStaysOpen() {
        // 05:59 is outside Working hours: the elapsed window starts nothing.
        var opened = atLocal(dayAnchor, 5, 50);
        var st = Machine.handle(autoState(true, 5), { type: "screenUnlocked" }, opened);
        st = Machine.handle(st, { type: "presenceTick" }, atLocal(dayAnchor, 5, 59));
        compare(st.phase, "idle");
        compare(st.presenceSince, opened, "the Presence window stays open");
        compare(st.effects.length, 0);
        st = Machine.handle(st, { type: "presenceTick" }, atLocal(dayAnchor, 6, 0));
        compare(st.phase, "work");
        compare(st.deadline, atLocal(dayAnchor, 6, 0) + 55 * min);
    }

    function test_presenceTick_accruedBeforeSix_countsTowardTheWindow() {
        // Presence opened 05:58 with a 5-minute window elapses at 06:03: the time
        // accrued before 06:00 counts, so the block starts at 06:03, not 06:05.
        var st = Machine.handle(autoState(true, 5), { type: "screenUnlocked" }, atLocal(dayAnchor, 5, 58));
        st = Machine.handle(st, { type: "presenceTick" }, atLocal(dayAnchor, 6, 2));
        compare(st.phase, "idle");
        st = Machine.handle(st, { type: "presenceTick" }, atLocal(dayAnchor, 6, 3));
        compare(st.phase, "work");
        compare(st.deadline, atLocal(dayAnchor, 6, 3) + 55 * min);
    }

    function test_presenceTick_hasNoEndHour_lateAndNightFire() {
        // SPEC-007 removed the 17:00 end: a window elapsing at 17:00 or 22:00 starts.
        var st = Machine.handle(autoState(true, 5), { type: "screenUnlocked" }, atLocal(dayAnchor, 16, 50));
        st = Machine.handle(st, { type: "presenceTick" }, atLocal(dayAnchor, 17, 0));
        compare(st.phase, "work");
        var late = Machine.handle(autoState(true, 5), { type: "screenUnlocked" }, atLocal(dayAnchor, 21, 0));
        late = Machine.handle(late, { type: "presenceTick" }, atLocal(dayAnchor, 22, 0));
        compare(late.phase, "work");
    }

    function test_presenceTick_blockFiredLateInTheDay_runsItsFullLength() {
        // The gate governs starts, not runs: a block fired at 16:59 keeps its full length.
        var fire = atLocal(dayAnchor, 16, 59);
        var st = Machine.handle(autoState(true, 5), { type: "screenUnlocked" }, atLocal(dayAnchor, 16, 50));
        st = Machine.handle(st, { type: "presenceTick" }, fire);
        compare(st.phase, "work");
        compare(st.deadline, fire + 55 * min);
        st = Machine.handle(st, { type: "tick" }, atLocal(dayAnchor, 17, 30));
        compare(st.phase, "work");
        compare(st.deadline, fire + 55 * min);
    }

    function test_presenceTick_reArmedDisabled_waitsForSixOclock() {
        // The Disabled re-arm path is gated too: before 06:00 nothing starts; at 06:00 it does.
        var st = Machine.handle(autoState(true, 5), { type: "disable" }, atLocal(dayAnchor, 4, 0));
        st = Machine.handle(st, { type: "screenLocked" }, atLocal(dayAnchor, 5, 30));
        compare(st.autoStartArmed, true);
        st = Machine.handle(st, { type: "screenUnlocked" }, atLocal(dayAnchor, 5, 31));
        st = Machine.handle(st, { type: "presenceTick" }, atLocal(dayAnchor, 5, 40));
        compare(st.phase, "disabled");
        compare(st.effects.length, 0);
        st = Machine.handle(st, { type: "presenceTick" }, atLocal(dayAnchor, 6, 0));
        compare(st.phase, "work");
        compare(st.deadline, atLocal(dayAnchor, 6, 0) + 55 * min);
    }

    function test_presenceTick_saturdayMorning_fires() {
        // The gate pins hours, not weekdays: Saturday behaves like Monday.
        compare(satAnchor.getDay(), 6, "the chosen anchor must be a Saturday");
        var fire = atLocal(satAnchor, 10, 0);
        var st = Machine.handle(autoState(true, 5),
                                { type: "screenUnlocked" }, atLocal(satAnchor, 9, 55));
        st = Machine.handle(st, { type: "presenceTick" }, fire);
        compare(st.phase, "work");
        compare(st.deadline, fire + 55 * min);
    }

    function test_startPreset_before0600_stillEntersWork() {
        // Manual starts are never gated: a preset clicked at 05:00 works.
        var st = Machine.handle(freshState(),
                                { type: "startPreset", preset: defaultPreset() },
                                atLocal(dayAnchor, 5, 0));
        compare(st.phase, "work");
        compare(st.deadline, atLocal(dayAnchor, 5, 0) + 50 * min);
    }

    // --- SPEC-007 Part D: the Work target gates Auto-start ---

    function test_auto_targetReached_blocksAutoStartForTheDay() {
        var st = dayWork(presenceOpened(true, 5), Machine.WORK_TARGET_MS, 0, 0);
        var later = Machine.handle(st, { type: "presenceTick" }, tUnlock + 5 * min);
        compare(later.phase, "idle", "the day's target blocks the automatic start");
        compare(later.effects.length, 0);
        compare(later.presenceSince, tUnlock, "the Presence window stays open");
    }

    function test_auto_belowTheTarget_stillFires() {
        var st = dayWork(presenceOpened(true, 5), Machine.WORK_TARGET_MS - min, 0, 0);
        st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 5 * min);
        compare(st.phase, "work");
    }

    function test_auto_targetOfAnotherDay_doesNotBlockToday() {
        var yesterday = workDayOn(2025, 11, 31);
        var st = Machine.decorate(Object.assign({}, presenceOpened(true, 5), {
            workDay: yesterday, workedMs: Machine.WORK_TARGET_MS, workTargetReachedAt: t0
        }));
        st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 5 * min);
        compare(st.phase, "work");
    }

    function test_auto_afterATargetDay_firesFromSixTheNextMorning() {
        var nextDay = localOn(2026, 0, 2, 0, 0);
        var st = dayWork(presenceOpened(true, 5), Machine.WORK_TARGET_MS, tUnlock + min, 0);
        st = Machine.handle(st, { type: "presenceTick" }, atLocal(nextDay, 5, 59));
        compare(st.phase, "idle", "still before 06:00");
        st = Machine.handle(st, { type: "presenceTick" }, atLocal(nextDay, 6, 0));
        compare(st.phase, "work");
        compare(st.deadline, atLocal(nextDay, 6, 0) + 55 * min);
    }

    function test_auto_targetReached_manualStartStillWorks() {
        var st = dayWork(presenceOpened(true, 5), Machine.WORK_TARGET_MS, tUnlock + min, 0);
        st = Machine.handle(st, { type: "startPreset", preset: defaultPreset() }, tUnlock + 10 * min);
        compare(st.phase, "work", "manual starts are never gated");
    }

    // --- SPEC-007 Part D: the end of the day is the Work target (SPEC-005 rule) ---

    // Epoch ms of local hour:minute(:second) on the day anchor.
    function localAt(h, m, sec) {
        var d = new Date(dayAnchor);
        d.setHours(h, m, sec || 0, 0);
        return d.getTime();
    }

    // A Work Block started by hand at h:m. The Desk Clock is off, so only the
    // Pomodoro's own effects show.
    function quietBlock(h, m, preset, sec) {
        var st = Machine.decorate(Object.assign({}, freshState(), { deskEnabled: false }));
        return Machine.handle(st, { type: "startPreset", preset: preset || defaultPreset() },
                              localAt(h, m, sec));
    }

    // The day's Work Minutes already counted (the day anchor's day): the total, the
    // Work target instant (0 = not reached) and the last accrual instant (0 = none).
    function dayWork(st, workedMs, reachedAt, lastAt) {
        return Machine.decorate(Object.assign({}, st, {
            workDay: workDayOn(2026, 0, 1),
            workedMs: workedMs,
            workTargetReachedAt: reachedAt || 0,
            lastAccrueAt: lastAt || 0
        }));
    }

    // One accrual call: the state's last accrual was at `from`, the host calls at `to`.
    function accrueStep(st, from, to, focused) {
        return Machine.accrueWork(Object.assign({}, st, { lastAccrueAt: from }), to, focused);
    }

    // A raw Break (restore shape) on the day anchor's day, Desk Clock off.
    function rawBreak(phaseStart, deadline, extra) {
        return Machine.decorate(Object.assign({
            phase: "break", deadline: deadline,
            preset: { label: "50/5", workMin: 50, breakMin: 5 },
            completedBlocks: 1, cycleLength: 4,
            cycleDay: workDayOn(2026, 0, 1),
            pendingBreak: false, continueEnabled: false, largeBreak: false,
            phaseStartedAt: phaseStart, deskEnabled: false, effects: []
        }, extra || {}));
    }

    function effectTypes(st) {
        return st.effects.map(function (e) { return e.type; });
    }

    function assertIdleClean(st) {
        compare(st.phase, "idle");
        compare(st.deadline, 0);
        compare(st.phaseStartedAt, 0);
        compare(st.pendingBreak, false);
        compare(st.continueEnabled, false);
        compare(st.paused, false);
        compare(st.pausedRemainingMs, 0);
    }

    // The 9:00-9:50 block in which the Work target was reached at 9:11: the day
    // stood 1 min short, and the step 9:10-9:12 crossed it inside the step.
    function reachedBlock() {
        return accrueStep(dayWork(quietBlock(9, 0), Machine.WORK_TARGET_MS - min, 0, 0),
                          localAt(9, 10), localAt(9, 12), true);
    }

    function test_target_reachedInsideBlock_stopsOnTheNextTick() {
        // SPEC-009: the block stops on the first tick after the target instant (9:11),
        // not at its own end (9:50). The exact effect list has no Break overlay.
        var reached = reachedBlock();
        compare(reached.workTargetReachedAt, localAt(9, 11), "the crossing instant, inside the step");
        var st = Machine.tick(reached, localAt(9, 12));
        assertIdleClean(st);
        compare(st.completedBlocks, 0, "the day's end restarts the Cycle");
        compare(effectTypes(st), ["chime", "notifyEndOfDay"]);
    }

    function test_target_reachedAtTheBlocksLastInstant_stillEndsTheDay() {
        // 17:00 is no longer a rule; this is the block's own deadline, inclusive.
        var st = accrueStep(dayWork(quietBlock(9, 0), Machine.WORK_TARGET_MS - min, 0, 0),
                            localAt(9, 49), localAt(9, 50, 30), true);
        compare(st.workTargetReachedAt, localAt(9, 50), "reached exactly at the deadline");
        st = Machine.tick(st, localAt(9, 50));
        assertIdleClean(st);
    }

    function test_target_notReachedToday_blockBreaksAsUsual() {
        var st = Machine.tick(dayWork(quietBlock(9, 0), 100 * min, 0, localAt(9, 40)), localAt(9, 50));
        compare(st.phase, "break");
        compare(st.completedBlocks, 1);
        compare(st.workTargetReachedAt, 0);
    }

    function test_target_reachedMidBreak_breakFinishesThenIdle_noWait() {
        // The target instant equals the Break's start: it lies inside the Break.
        var brk = rawBreak(localAt(9, 50), localAt(9, 55), {
            workDay: workDayOn(2026, 0, 1),
            workedMs: Machine.WORK_TARGET_MS,
            workTargetReachedAt: localAt(9, 50)
        });
        var st = Machine.tick(brk, localAt(9, 55));
        assertIdleClean(st);
        compare(effectTypes(st), ["hideOverlay", "notifyEndOfDay"]);
    }

    function test_target_reachedMidBreak_delayKeepsTheDayLast() {
        var brk = rawBreak(localAt(9, 50), localAt(9, 55), {
            workDay: workDayOn(2026, 0, 1),
            workedMs: Machine.WORK_TARGET_MS,
            workTargetReachedAt: localAt(9, 52)
        });
        var st = Machine.handle(brk, { type: "delayBreak" }, localAt(9, 53));
        compare(st.phase, "work");
        compare(st.phaseStartedAt, localAt(9, 50), "the delayed phase keeps its start");
        // The delayed block keeps its start, so its first tick after the delay ends the day.
        st = Machine.tick(st, localAt(9, 53, 1));
        assertIdleClean(st);
        compare(effectTypes(st), ["chime", "notifyEndOfDay"]);
    }

    function test_target_startBreakNowInTheTargetBlock_endsTheDay() {
        var st = Machine.handle(reachedBlock(), { type: "startBreakNow" }, localAt(9, 30));
        assertIdleClean(st);
        compare(effectTypes(st), ["chime", "notifyEndOfDay"]);
    }

    function test_target_startBreakNowBeforeTheTarget_isAnOrdinaryBreak() {
        var st = Machine.handle(dayWork(quietBlock(9, 0), 100 * min, 0, 0),
                                { type: "startBreakNow" }, localAt(9, 30));
        compare(st.phase, "break");
        compare(st.completedBlocks, 1);
    }

    function test_target_manualStartAfterTheDayEnded_runsNormallyWithABreak() {
        var st = Machine.tick(reachedBlock(), localAt(9, 12));
        assertIdleClean(st);
        st = Machine.handle(st, { type: "startPreset", preset: defaultPreset() }, localAt(17, 30));
        compare(st.phase, "work");
        compare(st.phaseStartedAt, localAt(17, 30));
        st = Machine.tick(st, localAt(18, 20));
        compare(st.phase, "break", "a block started by hand is not the day's last");
        compare(st.completedBlocks, 1);
    }

    function test_target_pausedBlockReachedBeforeTheLock_endsTheDayOnResume() {
        var st = Machine.handle(reachedBlock(), { type: "screenLocked" }, localAt(9, 20));
        compare(st.paused, true);
        compare(st.pausedRemainingMs, 30 * min);
        st = Machine.handle(st, { type: "screenUnlocked" }, localAt(10, 0));
        compare(st.phaseStartedAt, localAt(9, 0), "the resumed block keeps its start");
        compare(st.deadline, localAt(10, 30));
        // The first tick after the resume stops the block (its target was reached at 9:11).
        st = Machine.tick(st, localAt(10, 0));
        assertIdleClean(st);
        compare(effectTypes(st), ["chime", "notifyEndOfDay"]);
    }

    function test_target_pausedBlockWithTheTargetReached_doesNotStopWhilePaused() {
        // The lock came at 9:20, before any tick: the frozen block is not stopped.
        var st = Machine.handle(reachedBlock(), { type: "screenLocked" }, localAt(9, 20));
        st = Machine.tick(st, localAt(9, 30));
        compare(st.phase, "work", "a paused block does not stop");
        compare(st.paused, true);
        compare(st.pausedRemainingMs, 30 * min);
        compare(st.effects.length, 0);
    }

    function test_target_manualBlockAfterTheStop_runsItsFullLength() {
        var ended = Machine.tick(reachedBlock(), localAt(9, 12));
        assertIdleClean(ended);
        var st = Machine.handle(ended, { type: "startPreset", preset: defaultPreset() }, localAt(9, 20));
        st = Machine.tick(st, localAt(10, 9));
        compare(st.phase, "work", "a block started by hand runs to its own end");
        compare(st.deadline, localAt(10, 10));
        st = Machine.tick(st, localAt(10, 10));
        compare(st.phase, "break");
        compare(st.completedBlocks, 1);
    }

    function test_target_nextDay_clearsTheTargetAndTheFirstBlockBreaks() {
        var ended = Machine.tick(reachedBlock(), localAt(9, 12));
        var nextDay = localOn(2026, 0, 2, 0, 0);
        var morning = accrueStep(ended, atLocal(nextDay, 8, 59), atLocal(nextDay, 9, 0), false);
        compare(morning.workDay, workDayOn(2026, 0, 2));
        compare(morning.workedMs, 0);
        compare(morning.workTargetReachedAt, 0, "a new day clears the target");
        var st = Machine.handle(morning, { type: "startPreset", preset: defaultPreset() }, atLocal(nextDay, 9, 0));
        st = Machine.tick(st, atLocal(nextDay, 9, 50));
        compare(st.phase, "break", "the next day's first block is not the day's last");
    }

    function test_target_legacyPhaseStartZero_ruleIsOff() {
        var legacy = Machine.decorate(Object.assign({}, dayWork(quietBlock(9, 0), 0, 0, 0), {
            phaseStartedAt: 0, workTargetReachedAt: localAt(9, 11)
        }));
        var st = Machine.tick(legacy, localAt(9, 50));
        compare(st.phase, "break", "an unknown start keeps the old behavior");
    }

    function test_target_garbageInstants_ruleIsOff() {
        var block = dayWork(quietBlock(9, 0), 0, 0, 0);
        [NaN, "abc", -5, localAt(9, 30), Infinity, null].forEach(function (since) {
            var st = Machine.decorate(Object.assign({}, block, {
                phaseStartedAt: since, workTargetReachedAt: localAt(9, 11)
            }));
            compare(Machine.tick(st, localAt(9, 50)).phase, "break", "phaseStartedAt=" + since);
        });
        ["soon", NaN, -1, Infinity].forEach(function (reached) {
            var st = Machine.decorate(Object.assign({}, block, { workTargetReachedAt: reached }));
            compare(Machine.tick(st, localAt(9, 50)).phase, "break", "workTargetReachedAt=" + reached);
        });
    }

    function test_target_restoredSnapshot_endsTheDay() {
        // The restore shape: a raw Work Block with its persisted start and target instant.
        var raw = Machine.decorate({
            phase: "work", deadline: localAt(9, 50),
            preset: { label: "50/5", workMin: 50, breakMin: 5 },
            completedBlocks: 0, cycleLength: 4, cycleDay: "", pendingBreak: false,
            continueEnabled: false, largeBreak: false, deskEnabled: false,
            phaseStartedAt: localAt(9, 0), workDay: workDayOn(2026, 0, 1),
            workedMs: Machine.WORK_TARGET_MS, workTargetReachedAt: localAt(9, 11),
            lastAccrueAt: 0, effects: []
        });
        // The first tick after the restore stops it; the raw deadline (9:50) is not waited for.
        assertIdleClean(Machine.tick(raw, localAt(9, 20)));
    }

    function test_target_sleepCascade_reachedInTheBlock_endsOnWake() {
        var st = Machine.tick(reachedBlock(), localAt(12, 0));
        assertIdleClean(st);
        compare(effectTypes(st), ["chime", "notifyEndOfDay"]);
    }

    function test_target_deskPromptSurvivesTheDayEnd() {
        // The Desk Clock is independent: its sit period ends at 9:40, inside the block.
        // The target is reached at 9:45, so the stop at 9:46 finds the prompt due.
        var block = Machine.handle(freshState(), { type: "startPreset", preset: defaultPreset() }, localAt(9, 0));
        block = accrueStep(dayWork(block, Machine.WORK_TARGET_MS - min, 0, 0),
                           localAt(9, 44), localAt(9, 46), true);
        var st = Machine.tick(block, localAt(9, 46));
        assertIdleClean(st);
        compare(st.deskDue, true);
        compare(effectTypes(st), ["chime", "chime", "notifyEndOfDay"]);
        var acked = Machine.handle(st, { type: "deskAck" }, localAt(9, 51));
        compare(acked.deskPosture, "stand");
        compare(acked.deskDeadline, localAt(9, 51) + 20 * min);
    }

    function test_target_disableClearsThePhaseStart() {
        var st = Machine.handle(quietBlock(16, 30), { type: "disable" }, localAt(16, 40));
        compare(st.phaseStartedAt, 0);
        st = Machine.handle(st, { type: "enable" }, localAt(16, 50));
        compare(st.phaseStartedAt, localAt(16, 50));
    }

    function test_target_instantIsRecordedOnce() {
        var st = accrueStep(reachedBlock(), localAt(9, 12), localAt(9, 14), true);
        compare(st.workTargetReachedAt, localAt(9, 11), "the first crossing stays");
    }

    // --- SPEC-007 Part A: Work Minutes ---

    function test_work_parseWorkApps_trimsLowercasesAndDropsEmptyNames() {
        var list = Machine.parseWorkApps(" Code , ,KONSOLE,zen ,");
        compare(list.length, 3);
        compare(list[0], "code");
        compare(list[1], "konsole");
        compare(list[2], "zen");
        compare(Machine.parseWorkApps(null).length, 0);
        compare(Machine.parseWorkApps(undefined).length, 0);
        compare(Machine.parseWorkApps("  , ,").length, 0);
    }

    function test_work_defaultWorkApps_isTheTwentyThreeSeeds() {
        var list = Machine.parseWorkApps(Machine.DEFAULT_WORK_APPS);
        compare(list.length, 23);
        compare(list[0], "code");
        compare(list[14], "libreoffice");
        compare(list[15], "vscode");
        compare(list[22], "libreoffice-startcenter");
        verify(list.indexOf("zen") >= 0 && list.indexOf("firefox") >= 0);
    }

    function test_work_isWorkApp_matchesTheIdOrItsLastDottedPart() {
        var list = Machine.parseWorkApps(Machine.DEFAULT_WORK_APPS);
        verify(Machine.isWorkApp("konsole", list));
        verify(Machine.isWorkApp("org.kde.konsole", list), "the last dotted part");
        verify(Machine.isWorkApp("app.zen_browser.zen", list), "zen matches its last part");
        verify(Machine.isWorkApp("org.kde.konsole.desktop", list), ".desktop is stripped first");
        verify(Machine.isWorkApp("com.microsoft.VSCode", list), "VS Code matches by vscode");
        verify(Machine.isWorkApp("libreoffice-writer", list), "LibreOffice Writer");
        verify(Machine.isWorkApp("libreoffice-calc", list), "LibreOffice Calc");
        verify(Machine.isWorkApp("Firefox", list), "case-insensitive");
        verify(Machine.isWorkApp("org.mozilla.firefox", list));
        verify(!Machine.isWorkApp("konsole-helper", list), "no prefix match");
        verify(!Machine.isWorkApp("org.kde.discover", list));
    }

    function test_work_isWorkApp_emptyListAndUnknownIdsNeverMatch() {
        var list = Machine.parseWorkApps(Machine.DEFAULT_WORK_APPS);
        verify(!Machine.isWorkApp("code", []), "an empty list matches nothing");
        verify(!Machine.isWorkApp("code", null));
        verify(!Machine.isWorkApp("", list), "an empty id is never a work app");
        verify(!Machine.isWorkApp(undefined, list));
    }

    function test_work_accruesInAWorkBlockInAWorkApp() {
        var st = accrueStep(quietBlock(9, 0), localAt(9, 10), localAt(9, 11), true);
        compare(st.workedMs, min);
        compare(st.lastAccrueAt, localAt(9, 11));
        compare(st.workTargetReachedAt, 0);
    }

    function test_work_doesNotAccrueOutsideAWorkBlock() {
        // Idle, a Break, the finished-break wait and Disabled never count.
        var states = [freshState(), startBreak(),
                      Machine.handle(startBreak(), { type: "tick" }, t0 + 61 * min),
                      Machine.handle(start50x10(), { type: "disable" }, t0 + 10 * min)];
        states.forEach(function (s) {
            var st = accrueStep(s, t0 + 10 * min, t0 + 11 * min, true);
            compare(st.workedMs, 0, "phase " + s.phase);
        });
    }

    function test_work_doesNotAccrueWhilePausedOrInANonWorkApp() {
        var locked = Machine.handle(quietBlock(9, 0), { type: "screenLocked" }, localAt(9, 10));
        compare(accrueStep(locked, localAt(9, 10), localAt(9, 11), true).workedMs, 0,
                "a locked, paused block");
        compare(accrueStep(quietBlock(9, 0), localAt(9, 10), localAt(9, 11), false).workedMs, 0,
                "a non-work app");
    }

    function test_work_firstCallAfterAStartOnlyRecordsTheInstant() {
        var st = Machine.accrueWork(quietBlock(9, 0), localAt(9, 11), true);
        compare(st.workedMs, 0);
        compare(st.lastAccrueAt, localAt(9, 11));
    }

    function test_work_oneCallCreditsAtMostTwoMinutes() {
        var st = accrueStep(quietBlock(9, 0), localAt(9, 0), localAt(9, 10), true);
        compare(st.workedMs, 120000);
    }

    function test_work_breakTimeAfterTheDeadlineNeverCounts() {
        // The block's deadline is 9:50: a tick at 10:05 credits only up to 9:50.
        var st = accrueStep(quietBlock(9, 0), localAt(9, 49, 30), localAt(10, 5), true);
        compare(st.workedMs, 30000);
    }

    function test_work_accrualStartsAtTheBlocksOwnStart() {
        // The block starts at 9:10:30: the idle second before it does not count.
        var st = accrueStep(quietBlock(9, 10, null, 30), localAt(9, 10, 0), localAt(9, 11, 0), true);
        compare(st.workedMs, 30000);
    }

    function test_work_newDayResetsTheTotalAndTheTarget() {
        var yesterday = workDayOn(2025, 11, 31);
        var old = Machine.decorate(Object.assign({}, quietBlock(9, 0), {
            workDay: yesterday, workedMs: Machine.WORK_TARGET_MS,
            workTargetReachedAt: localAt(8, 0), lastAccrueAt: localAt(9, 10)
        }));
        var st = Machine.accrueWork(old, localAt(9, 11), true);
        compare(st.workDay, workDayOn(2026, 0, 1));
        compare(st.workedMs, min, "the new day starts from zero");
        compare(st.workTargetReachedAt, 0);
    }

    function test_work_countsOnlySince0600_notSinceMidnight() {
        // A block that runs through the night: 05:59:30 is still the previous Work Day,
        // so the new Work Day credits only the 30 s from its 06:00 start.
        var block = quietBlock(23, 0, { label: "long", workMin: 1400, breakMin: 5 });
        var st = accrueStep(block, localOn(2026, 0, 2, 5, 59, 30), localOn(2026, 0, 2, 6, 0, 30), true);
        compare(st.workDay, workDayOn(2026, 0, 2));
        compare(st.workedMs, 30000, "only the minutes since 06:00 count");
    }

    function test_work_targetDeadlineClamp_recordsNoLaterThanTheBlockEnd() {
        var block = dayWork(quietBlock(9, 0), Machine.WORK_TARGET_MS - 10 * 1000, 0, 0);
        var st = accrueStep(block, localAt(9, 49, 0), localAt(9, 55), true);
        compare(st.workedMs, Machine.WORK_TARGET_MS + 50000);
        compare(st.workTargetReachedAt, localAt(9, 49, 10));
    }

    function test_work_badInputsAreTreatedAsZero() {
        var poisoned = Machine.decorate(Object.assign({}, quietBlock(9, 0),
                                                      { workedMs: NaN, lastAccrueAt: "soon" }));
        var first = Machine.accrueWork(poisoned, localAt(9, 11), true);
        compare(first.workedMs, 0, "an unreadable instant starts over");
        var st = accrueStep(poisoned, localAt(9, 10), localAt(9, 11), true);
        compare(st.workedMs, min, "a NaN total reads as zero");
        verify(Machine.accrueWork(st, NaN, true) === st, "a non-finite now changes nothing");
    }

    function test_work_accrualAloneEmitsNoEffects() {
        var block = Object.assign({}, quietBlock(9, 0), {
            lastAccrueAt: localAt(9, 10), effects: [{ type: "chime" }]
        });
        compare(Machine.accrueWork(block, localAt(9, 11), true).effects.length, 0);
    }

    function test_work_isPure_theInputIsNotMutated() {
        var before = dayWork(quietBlock(9, 0), 5 * min, 0, localAt(9, 10));
        var after = Machine.accrueWork(before, localAt(9, 11), true);
        compare(after.workedMs, 6 * min);
        compare(before.workedMs, 5 * min, "the input is not mutated");
        compare(before.lastAccrueAt, localAt(9, 10));
    }

    function test_work_workInfo_isTodaysTotalOnly() {
        var st = dayWork(freshState(), 312.5 * min, 0, 0);
        var today = Machine.workInfo(st, localAt(9, 0));
        compare(today.workedMs, 312.5 * min);
        compare(today.targetMs, Machine.WORK_TARGET_MS);
        compare(today.reached, false);
        compare(Machine.workInfo(st, localOn(2026, 0, 2, 0, 30)).workedMs, 312.5 * min,
                "00:30 is still the Work Day of 1 Jan");
        compare(Machine.workInfo(st, localOn(2026, 0, 2, 9, 0)).workedMs, 0,
                "a new Work Day from 06:00 reads as zero");
        compare(Machine.workInfo(dayWork(freshState(), Machine.WORK_TARGET_MS, localAt(9, 11), 0),
                                 localAt(9, 0)).reached, true);
    }

    function test_work_formatHm_isHoursAndWholeMinutes() {
        compare(Machine.formatHm(312.5 * min), "5:12");
        compare(Machine.formatHm(480 * min), "8:00");
        compare(Machine.formatHm(65 * min), "1:05");
        compare(Machine.formatHm(59999), "0:00");
        compare(Machine.formatHm(0), "0:00");
        compare(Machine.formatHm(NaN), "0:00");
        compare(Machine.formatHm(-5 * min), "0:00");
    }

    // --- SPEC-007 Part B: the state file's JSON (pure; the host writes it) ---

    function test_workStateJson_writesTheContractShape() {
        compare(Machine.workStateJson("2026-12-07", 18750000, 1765100000000),
                '{"dayKey":"2026-12-07","workedMinutes":312.5,"updatedAt":1765100000000}');
    }

    function test_workStateJson_roundsMinutesToTwoDecimals() {
        compare(Machine.workStateJson("2026-01-01", 74040, 5),
                '{"dayKey":"2026-01-01","workedMinutes":1.23,"updatedAt":5}');
        compare(Machine.workStateJson("2026-01-01", 1000, 5),
                '{"dayKey":"2026-01-01","workedMinutes":0.02,"updatedAt":5}');
        compare(Machine.workStateJson("2026-01-01", 0, 5),
                '{"dayKey":"2026-01-01","workedMinutes":0,"updatedAt":5}');
    }

    function test_workStateJson_refusesAnInvalidDayKey() {
        ["2026-1-07", "20261207", "", "2026-12-07\"}", "2026-12-07; rm -rf ~",
         "2026-12-07'", "2026-12-07 ", null, undefined].forEach(function (day) {
            compare(Machine.workStateJson(day, min, t0), "", "dayKey=" + day);
        });
    }

    function test_workStateJson_refusesInvalidNumbers() {
        [NaN, -1, Infinity, "abc", undefined].forEach(function (ms) {
            compare(Machine.workStateJson("2026-12-07", ms, t0), "", "workedMs=" + ms);
        });
        compare(Machine.workStateJson("2026-12-07", min, NaN), "", "now is NaN");
        compare(Machine.workStateJson("2026-12-07", min, -1), "", "now is negative");
    }

    function test_workStateJson_emitsOnlyShellSafeCharacters() {
        var s = Machine.workStateJson("2026-12-07", 18750000, 1765100000000);
        verify(s.length > 0);
        // Letters and digits, the date's '-', the value's '.', and JSON punctuation only.
        verify(/^[{}\[\]":,.\-0-9a-zA-Z]*$/.test(s), "unsafe character in " + s);
    }

    // --- SPEC-006 Part A: the Cycle resets every calendar day ---

    function yesterdayKey() {
        return Machine.workDayKey(t0 - 24 * 60 * min);
    }

    function test_cycle_initialStateHasUnknownDay() {
        compare(freshState().cycleDay, "");
    }

    function test_cycle_breakOnANewDay_isBreakOne_neverLarge() {
        // Yesterday ended on the 3rd break; the 4th block of today must not be Large.
        var raw = Machine.decorate({
            phase: "work", deadline: t0 + 50 * min,
            preset: { label: "50/10", workMin: 50, breakMin: 10 },
            completedBlocks: 3, cycleLength: 4, cycleDay: yesterdayKey(),
            pendingBreak: false, continueEnabled: false, largeBreak: false, effects: []
        });
        var st = Machine.tick(raw, t0 + 50 * min);
        compare(st.phase, "break");
        compare(st.completedBlocks, 1);
        compare(st.largeBreak, false);
        compare(st.deadline, t0 + 60 * min);       // the normal 10-min break
        compare(st.cycleDay, Machine.workDayKey(t0));
    }

    function test_cycle_sameDay_keepsCountingToLarge() {
        var raw = Machine.decorate({
            phase: "work", deadline: t0 + 50 * min,
            preset: { label: "50/10", workMin: 50, breakMin: 10 },
            completedBlocks: 3, cycleLength: 4, cycleDay: Machine.workDayKey(t0),
            pendingBreak: false, continueEnabled: false, largeBreak: false, effects: []
        });
        var st = Machine.tick(raw, t0 + 50 * min);
        compare(st.completedBlocks, 4);
        compare(st.largeBreak, true);
    }

    function test_cycle_legacySnapshotWithoutCycleDay_resetsOnItsNextBreak() {
        var raw = Machine.decorate({
            phase: "work", deadline: t0 + 50 * min,
            preset: { label: "50/10", workMin: 50, breakMin: 10 },
            completedBlocks: 3, cycleLength: 4,
            pendingBreak: false, continueEnabled: false, largeBreak: false, effects: []
        });
        var st = Machine.tick(raw, t0 + 50 * min);
        compare(st.completedBlocks, 1);
        compare(st.largeBreak, false);
        compare(st.cycleDay, Machine.workDayKey(t0));
    }

    function test_cycle_firstBreakOfTheDay_recordsTheDay() {
        var st = Machine.handle(start50x10(), { type: "tick" }, t0 + 50 * min + 1);
        compare(st.completedBlocks, 1);
        compare(st.cycleDay, Machine.workDayKey(t0));
    }

    function test_cycle_delayFromBreak_unCountsButKeepsTheDay() {
        var delayed = Machine.handle(startBreak(), { type: "delayBreak" }, t0 + 52 * min);
        compare(delayed.completedBlocks, 0);
        compare(delayed.cycleDay, Machine.workDayKey(t0));
    }

    function test_cycleInfo_freshDay_blockOneWithLargeFarAway() {
        var info = Machine.cycleInfo(freshState(), t0);
        compare(info.blockNo, 1);
        compare(info.cycleLength, 4);
        compare(info.largeNext, false);
    }

    function test_cycleInfo_runningBlockFour_isLargeNext() {
        var raw = Machine.decorate({
            phase: "work", deadline: t0 + 50 * min,
            preset: { label: "50/10", workMin: 50, breakMin: 10 },
            completedBlocks: 3, cycleLength: 4, cycleDay: Machine.workDayKey(t0),
            pendingBreak: false, continueEnabled: false, largeBreak: false, effects: []
        });
        var info = Machine.cycleInfo(raw, t0 + min);
        compare(info.blockNo, 4);
        compare(info.largeNext, true);
    }

    function test_cycleInfo_duringBreak_isTheBlockThatJustFinished() {
        var brk = startBreak();   // break after block 1
        var info = Machine.cycleInfo(brk, t0 + 52 * min);
        compare(info.blockNo, 1);
        compare(info.largeNext, false);
    }

    function test_cycleInfo_newDay_countsFromZero() {
        var raw = Machine.decorate({
            phase: "idle", deadline: 0, preset: null,
            completedBlocks: 3, cycleLength: 4, cycleDay: yesterdayKey(),
            effects: []
        });
        var info = Machine.cycleInfo(raw, t0);
        compare(info.blockNo, 1);
        compare(info.largeNext, false);
    }

    function test_cycleInfo_hostileCycleLength_fallsBackToFour() {
        var info = Machine.cycleInfo(Machine.decorate({
            phase: "idle", completedBlocks: 0, cycleDay: "", cycleLength: NaN, effects: []
        }), t0);
        compare(info.cycleLength, 4);
    }

    // --- SPEC-006 Part B: restore shapes (raw states, no handle()) ---

    function test_desk_rawStateWithoutDeskFields_startsSittingOnFirstSync() {
        var raw = Machine.decorate({
            phase: "idle", deadline: 0, preset: null, completedBlocks: 0, cycleLength: 4,
            deskEnabled: true, effects: []
        });
        var st = Machine.tick(raw, t0 + 10 * min);
        compare(st.deskPosture, "sit");
        compare(st.deskDeadline, t0 + 10 * min + 40 * min);
        compare(st.deskRemainingMs, 0);
    }

    function test_desk_rawGarbageFields_areSanitized() {
        var raw = Machine.decorate({
            phase: "idle", deadline: 0, preset: null, completedBlocks: 0, cycleLength: 4,
            deskEnabled: true, deskPosture: "lying", deskDeadline: "soon",
            deskRemainingMs: -5, deskDue: "yes", effects: []
        });
        var st = Machine.tick(raw, t0);
        compare(st.deskPosture, "sit");
        compare(st.deskDue, false);
        compare(st.deskDeadline, t0 + 40 * min);
    }

    function test_desk_restoredDue_promptSurvivesWithoutRechime_thenAcks() {
        var raw = Machine.decorate({
            phase: "idle", deadline: 0, preset: null, completedBlocks: 0, cycleLength: 4,
            deskEnabled: true, deskPosture: "sit", deskDeadline: 0, deskRemainingMs: 0,
            deskDue: true, deskUserPaused: false, effects: []
        });
        var st = Machine.tick(raw, t0 + 45 * min);
        compare(st.deskDue, true);
        compare(st.effects.length, 0);
        var acked = Machine.handle(st, { type: "deskAck" }, t0 + 46 * min);
        compare(acked.deskPosture, "stand");
        compare(acked.deskDeadline, t0 + 66 * min);
    }

    function test_desk_restoredUserPause_isKept_andFreezesTheClock() {
        var raw = Machine.decorate({
            phase: "work", deadline: t0 + 50 * min,
            preset: { label: "50/10", workMin: 50, breakMin: 10 },
            completedBlocks: 0, cycleLength: 4, cycleDay: "",
            deskEnabled: true, deskPosture: "sit", deskDeadline: 0, deskRemainingMs: 0,
            deskDue: false, deskUserPaused: true, effects: []
        });
        var st = Machine.tick(raw, t0 + 10 * min);
        compare(st.deskUserPaused, true);
        compare(st.deskDeadline, 0);
        compare(st.deskRemainingMs, 0);            // paused: a full period waits, nothing counts
        compare(Machine.deskInfo(st, t0 + 10 * min).running, false);
    }

    // --- SPEC-008: the Work Day starts at 06:00 local time (not at midnight) ---
    // Every instant below is built with localOn (explicit date, local constructor),
    // so each test pins local wall-clock time and holds in any host timezone.

    function test_workDay_keyIsTheDateFrom0600_andThePreviousDayBefore() {
        compare(Machine.workDayKey(localOn(2026, 0, 1, 5, 59)), "2025-12-31",
                "05:59 belongs to the previous Work Day");
        compare(Machine.workDayKey(localOn(2026, 0, 1, 6, 0)), "2026-01-01",
                "06:00 starts the new Work Day");
        compare(Machine.workDayKey(localOn(2026, 0, 1, 23, 59)), "2026-01-01");
        compare(Machine.dayKey(localOn(2026, 0, 1, 5, 59)), "2026-01-01",
                "dayKey stays the calendar date");
    }

    function test_workDay_monthAndYearEdges() {
        compare(Machine.workDayKey(localOn(2026, 0, 1, 5, 0)), "2025-12-31",
                "1 Jan 05:00 is the previous year's 31 Dec");
        compare(Machine.workDayKey(localOn(2027, 0, 1, 5, 59)), "2026-12-31");
        compare(Machine.workDayKey(localOn(2026, 2, 1, 5, 0)), "2026-02-28",
                "1 Mar 05:00 in a common year is 28 Feb");
        compare(Machine.workDayKey(localOn(2028, 2, 1, 5, 0)), "2028-02-29",
                "1 Mar 05:00 in a leap year is 29 Feb");
        compare(Machine.workDayKey(localOn(2026, 11, 1, 5, 30)), "2026-11-30");
        compare(Machine.workDayKey(localOn(2026, 2, 1, 6, 0)), "2026-03-01");
    }

    function test_workDay_startIsTheLatestSixAmAtOrBefore() {
        var dec31Six = localOn(2025, 11, 31, 6, 0);
        var jan1Six = localOn(2026, 0, 1, 6, 0);
        compare(Machine.workDayStart(localOn(2026, 0, 1, 5, 59, 59)), dec31Six,
                "before 06:00: the previous 06:00");
        compare(Machine.workDayStart(localOn(2026, 0, 1, 5, 0)), dec31Six);
        compare(Machine.workDayStart(localOn(2026, 0, 1, 6, 0)), jan1Six, "at 06:00: this one");
        compare(Machine.workDayStart(localOn(2026, 0, 1, 9, 30)), jan1Six, "after 06:00: this one");
        compare(Machine.workDayStart(localOn(2026, 0, 1, 23, 59)), jan1Six);
    }

    function test_workDay_dstDays_keepTheLocalSixAmBoundary() {
        // US DST began 8 Mar 2026; Australian DST ended 5 Apr 2026. The boundary is
        // local 06:00 on those days too (expectations use the same local constructor).
        compare(Machine.workDayKey(localOn(2026, 2, 8, 5, 59)), "2026-03-07");
        compare(Machine.workDayKey(localOn(2026, 2, 8, 6, 0)), "2026-03-08");
        compare(Machine.workDayStart(localOn(2026, 2, 8, 6, 30)), localOn(2026, 2, 8, 6, 0));
        compare(Machine.workDayKey(localOn(2026, 3, 5, 5, 59)), "2026-04-04");
        compare(Machine.workDayKey(localOn(2026, 3, 5, 6, 0)), "2026-04-05");
        compare(Machine.workDayStart(localOn(2026, 3, 5, 6, 30)), localOn(2026, 3, 5, 6, 0));
    }

    function test_workDay_accrualAcross0600_splitsAtSix() {
        // The Work Day turns over at 06:00: the 05:59:30 to 06:00 part belongs to the
        // previous Work Day and is not credited to the new one.
        var block = quietBlock(5, 50);   // a 50-min block from 05:50, Desk Clock off
        var st = Machine.decorate(Object.assign({}, block, {
            workDay: workDayOn(2025, 11, 31), workedMs: 9 * min, workTargetReachedAt: 0,
            lastAccrueAt: localOn(2026, 0, 1, 5, 59, 30)
        }));
        var after = Machine.accrueWork(st, localOn(2026, 0, 1, 6, 0, 30), true);
        compare(after.workDay, workDayOn(2026, 0, 1));
        compare(after.workedMs, 30000, "only the 30 s after 06:00 count for the new Work Day");
        var later = Machine.accrueWork(after, localOn(2026, 0, 1, 6, 1, 30), true);
        compare(later.workedMs, 90000, "a block that runs on past 06:00 keeps counting");
    }

    function test_workDay_workAt0100_countsForThePreviousWorkDay() {
        // 01:00 on 2 Jan is still the Work Day of 1 Jan, so its minute counts there.
        var st = Machine.handle(Machine.decorate(Object.assign({}, freshState(), { deskEnabled: false })),
                                { type: "startPreset", preset: defaultPreset() }, localOn(2026, 0, 2, 1, 0));
        st = Machine.decorate(Object.assign({}, st, {
            workDay: workDayOn(2026, 0, 1), workedMs: 7 * 60 * min, lastAccrueAt: localOn(2026, 0, 2, 1, 0)
        }));
        var after = Machine.accrueWork(st, localOn(2026, 0, 2, 1, 1), true);
        compare(after.workDay, workDayOn(2026, 0, 1), "01:01 keeps the Work Day of 1 Jan");
        compare(after.workedMs, 7 * 60 * min + min, "the minute counts toward that Work Day");
        compare(Machine.workInfo(after, localOn(2026, 0, 2, 1, 30)).workedMs, 7 * 60 * min + min);
        compare(Machine.workInfo(after, localOn(2026, 0, 2, 6, 0)).workedMs, 0,
                "06:00 starts a fresh Work Day");
    }

    function test_workDay_targetOfYesterday_doesNotBlockAutoStartAt0605() {
        var yesterday = Machine.decorate(Object.assign({}, autoState(true, 5), {
            workDay: workDayOn(2026, 0, 1), workedMs: Machine.WORK_TARGET_MS,
            workTargetReachedAt: localOn(2026, 0, 1, 17, 0)
        }));
        var open = Machine.handle(yesterday, { type: "screenUnlocked" }, localOn(2026, 0, 2, 6, 0));
        var now = localOn(2026, 0, 2, 6, 5);
        verify(Machine.inWorkingHours(open, now), "06:05 is inside Working hours");
        verify(!Machine.workTargetReached(open, now), "yesterday's target is not today's");
        var st = Machine.handle(open, { type: "presenceTick" }, now);
        compare(st.phase, "work", "Auto-start fires on the new Work Day");
        compare(st.deadline, now + 55 * min);
    }

    function test_workDay_lateWakeUp_yesterdaysSnapshotReadsZeroBeforeAnyAccrual() {
        // Saved at 22:00 with 8 h of the Work Day of 1 Jan; the widget wakes at 09:30 on 2 Jan.
        var snap = Machine.decorate(Object.assign({}, freshState(), {
            workDay: workDayOn(2026, 0, 1), workedMs: Machine.WORK_TARGET_MS,
            workTargetReachedAt: localOn(2026, 0, 1, 17, 0), lastAccrueAt: 0
        }));
        var now = localOn(2026, 0, 2, 9, 30);
        var info = Machine.workInfo(snap, now);
        compare(info.workedMs, 0, "yesterday's total reads zero at once");
        compare(info.reached, false);
        compare(Machine.workTargetReached(snap, now), false, "the Work target is not reached today");
        // The first tick's accrual moves the Work Day over and keeps the zero.
        var ticked = Machine.accrueWork(snap, now, false);
        compare(ticked.workDay, workDayOn(2026, 0, 2));
        compare(ticked.workedMs, 0);
        compare(ticked.workTargetReachedAt, 0);
    }

    function test_workDay_stateJson_usesTheWorkDayKey() {
        var before = localOn(2026, 0, 2, 5, 59);
        compare(Machine.workStateJson(Machine.workDayKey(before), 0, before),
                '{"dayKey":"2026-01-01","workedMinutes":0,"updatedAt":' + before + '}');
        var after = localOn(2026, 0, 2, 6, 0);
        compare(Machine.workStateJson(Machine.workDayKey(after), 0, after),
                '{"dayKey":"2026-01-02","workedMinutes":0,"updatedAt":' + after + '}');
    }

    function test_workDay_cycleRestartsAt0600_notAtMidnight() {
        // A Break at 05:30 still belongs to the previous Work Day: the fourth is Large.
        var fourth = Machine.decorate({
            phase: "work", deadline: localOn(2026, 0, 2, 5, 30),
            preset: { label: "50/10", workMin: 50, breakMin: 10 },
            completedBlocks: 3, cycleLength: 4, cycleDay: workDayOn(2026, 0, 1),
            pendingBreak: false, continueEnabled: false, largeBreak: false, effects: []
        });
        var early = Machine.tick(fourth, localOn(2026, 0, 2, 5, 30));
        compare(early.completedBlocks, 4);
        compare(early.largeBreak, true, "05:30 is still the previous Work Day's Cycle");
        // A Break at 06:10 is the first of the new Work Day's Cycle.
        var morningRaw = Machine.decorate(Object.assign({}, fourth, { deadline: localOn(2026, 0, 2, 6, 10) }));
        var morning = Machine.tick(morningRaw, localOn(2026, 0, 2, 6, 10));
        compare(morning.completedBlocks, 1);
        compare(morning.largeBreak, false);
        compare(morning.cycleDay, workDayOn(2026, 0, 2));
        // The popup caption follows the same boundary.
        var idle = Machine.decorate({ phase: "idle", deadline: 0, preset: null, completedBlocks: 3,
                                      cycleLength: 4, cycleDay: workDayOn(2026, 0, 1), effects: [] });
        compare(Machine.cycleInfo(idle, localOn(2026, 0, 2, 5, 59)).blockNo, 4);
        compare(Machine.cycleInfo(idle, localOn(2026, 0, 2, 6, 0)).blockNo, 1);
    }

    function test_workDay_dayChanged_decidesTheWriteAtSix() {
        compare(Machine.workDayChanged(workDayOn(2026, 0, 1), localOn(2026, 0, 2, 5, 59)), false,
                "05:59 is still the same Work Day");
        compare(Machine.workDayChanged(workDayOn(2026, 0, 1), localOn(2026, 0, 2, 6, 0)), true,
                "06:00 changes the Work Day");
        compare(Machine.workDayChanged(workDayOn(2026, 0, 1), localOn(2026, 0, 1, 23, 59)), false);
        compare(Machine.workDayChanged("", localOn(2026, 0, 2, 9, 0)), true, "an unknown day always changes");
    }

    function test_workDay_firstTickAfter0600_rewritesWithNewKeyAndZero_evenWhenIdle() {
        // Nothing accrues (Idle, locked or Disabled), yet the accrual moves the Work Day
        // over, so the host writes the new key with zero minutes.
        var now = localOn(2026, 0, 2, 6, 0, 1);
        var yesterdayTotal = { workDay: workDayOn(2026, 0, 1), workedMs: 5 * min,
                               lastAccrueAt: localOn(2026, 0, 2, 5, 59, 59) };
        var states = [
            Machine.decorate(Object.assign({}, freshState(), yesterdayTotal)),
            Machine.decorate(Object.assign({}, freshState(), yesterdayTotal, { locked: true })),
            Machine.decorate(Object.assign({}, freshState(), yesterdayTotal, { phase: "disabled" }))
        ];
        states.forEach(function (idle) {
            verify(Machine.workDayChanged(idle.workDay, now), "the day change fires in " + idle.phase);
            var next = Machine.accrueWork(idle, now, false);
            compare(next.workDay, "2026-01-02");
            compare(next.workedMs, 0);
            compare(Machine.workStateJson(next.workDay, Machine.workInfo(next, now).workedMs, now),
                    '{"dayKey":"2026-01-02","workedMinutes":0,"updatedAt":' + now + '}');
        });
    }

    // --- SPEC-008 Part B: Auto-start starts the Desk Clock (ends the meeting pause) ---

    function test_auto_clearsTheMeetingPause_andTheDeskClockRuns() {
        // The Desk Clock paused at 1 min with 39 min left; Auto-start at 5 min resumes it.
        var st = Machine.handle(presenceOpened(true, 5), { type: "deskPause" }, tUnlock + min);
        compare(st.deskUserPaused, true);
        st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 5 * min);
        compare(st.phase, "work");
        compare(st.deskUserPaused, false, "the automatic start ends the pause");
        compare(st.deskDeadline, tUnlock + 5 * min + 39 * min, "the frozen 39 minutes run again");
        compare(st.deskDue, false);
        compare(st.deskEnabled, true, "the Desk Clock setting is untouched");
        compare(Machine.deskInfo(st, tUnlock + 5 * min).running, true);
    }

    function test_auto_withDeskOff_leavesTheDeskClockOff() {
        var st = withFields(presenceOpened(true, 5), { deskEnabled: false, deskUserPaused: true });
        st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 5 * min);
        compare(st.phase, "work");
        compare(st.deskEnabled, false, "the setting is not changed");
        compare(st.deskUserPaused, false);
        compare(st.deskDeadline, 0);
        compare(st.deskRemainingMs, 0);
        compare(Machine.deskInfo(st, tUnlock + 5 * min).running, false, "switched off: not running");
    }

    function test_auto_keepsADuePrompt_whileClearingThePause() {
        var st = withFields(presenceOpened(true, 5), { deskDue: true, deskUserPaused: true, deskDeadline: 0 });
        st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 5 * min);
        compare(st.phase, "work");
        compare(st.deskUserPaused, false);
        compare(st.deskDue, true, "Auto-start does not clear the switch prompt");
        compare(st.deskDeadline, 0, "a due prompt holds the countdown");
    }

    function test_manualStart_keepsTheMeetingPause() {
        var paused = Machine.handle(freshState(), { type: "deskPause" }, t0 + 10 * min);
        var st = Machine.handle(paused, { type: "startPreset", preset: defaultPreset() }, t0 + 12 * min);
        compare(st.phase, "work");
        compare(st.deskUserPaused, true, "a manual start keeps the operator's pause");
        compare(st.deskDeadline, 0);
        compare(Machine.deskInfo(st, t0 + 12 * min).running, false);
    }

    // --- SPEC-009: Sunday is a rest day (the Work Day that starts on a Sunday) ---
    // Jan 1 2026 is a Thursday: Saturday is Jan 3, Sunday Jan 4, Monday Jan 5.
    // Every instant is built with localOn, so the suite is timezone-independent.

    // A Work Block started by hand at a local instant on an explicit date, Desk Clock off.
    function quietBlockOn(y, m, d, h, mi, preset) {
        var st = Machine.decorate(Object.assign({}, freshState(), { deskEnabled: false }));
        return Machine.handle(st, { type: "startPreset", preset: preset || defaultPreset() },
                              localOn(y, m, d, h, mi));
    }

    // An 8-hour block: it is still running when the next 06:00 comes.
    function longPreset() {
        return { label: "8h", workMin: 480, breakMin: 5 };
    }

    function test_restDay_initialStateHasNoKey() {
        compare(freshState().restDayStopKey, "");
    }

    function test_restDay_isTheWorkDayThatStartsOnASunday() {
        compare(new Date(2026, 0, 4).getDay(), 0, "4 Jan 2026 is a Sunday");
        verify(Machine.isRestDay(localOn(2026, 0, 4, 6, 0)), "Sunday 06:00 starts the rest day");
        verify(Machine.isRestDay(localOn(2026, 0, 4, 10, 0)), "Sunday 10:00");
        verify(Machine.isRestDay(localOn(2026, 0, 5, 5, 59)), "Monday 05:59 is still the Sunday Work Day");
        verify(!Machine.isRestDay(localOn(2026, 0, 4, 5, 59)), "Sunday 05:59 is the Saturday Work Day");
        verify(!Machine.isRestDay(localOn(2026, 0, 5, 6, 0)), "Monday 06:00 begins a Monday Work Day");
        verify(!Machine.isRestDay(localOn(2026, 0, 3, 10, 0)), "Saturday is not a rest day");
    }

    function test_restDay_autoStartIsRefusedOnSunday_andFiresAtMondaySix() {
        var st = Machine.handle(autoState(true, 5), { type: "screenUnlocked" }, localOn(2026, 0, 4, 9, 50));
        st = Machine.handle(st, { type: "presenceTick" }, localOn(2026, 0, 4, 10, 0));
        compare(st.phase, "idle", "Sunday 10:00 is the rest day");
        st = Machine.handle(st, { type: "presenceTick" }, localOn(2026, 0, 4, 23, 0));
        compare(st.phase, "idle", "Sunday 23:00 too");
        compare(st.presenceSince, localOn(2026, 0, 4, 9, 50), "the Presence window stays open");
        st = Machine.handle(st, { type: "presenceTick" }, localOn(2026, 0, 5, 5, 59));
        compare(st.phase, "idle", "Monday 05:59 is still the Sunday Work Day");
        st = Machine.handle(st, { type: "presenceTick" }, localOn(2026, 0, 5, 6, 0));
        compare(st.phase, "work", "Monday 06:00 fires normally");
        compare(st.deadline, localOn(2026, 0, 5, 6, 0) + 55 * min);
    }

    function test_restDay_autoStartStillFiresOnSaturday() {
        var st = Machine.handle(autoState(true, 5), { type: "screenUnlocked" }, localOn(2026, 0, 3, 9, 55));
        st = Machine.handle(st, { type: "presenceTick" }, localOn(2026, 0, 3, 10, 0));
        compare(st.phase, "work", "Saturday is an ordinary Work Day");
    }

    function test_restDay_saturdayBlockRunningAtSundaySix_stopsAtOnceWithTheNotice() {
        // The rest day stops the block itself, not through the old cascade (no Break, no wait).
        var block = quietBlockOn(2026, 0, 3, 23, 0, longPreset());
        var st = Machine.tick(block, localOn(2026, 0, 4, 6, 0, 1));
        assertIdleClean(st);
        compare(st.completedBlocks, 0, "the Cycle restarts");
        compare(effectTypes(st), ["notifyRestDay"]);
        compare(st.restDayStopKey, workDayOn(2026, 0, 4));
    }

    function test_restDay_fiveFiftyNineOnSunday_isStillTheSaturdayWorkDay() {
        var block = quietBlockOn(2026, 0, 3, 23, 0, longPreset());
        var before = Machine.tick(block, localOn(2026, 0, 4, 5, 59, 59));
        compare(before.phase, "work", "05:59:59 is the Saturday Work Day: nothing stops");
        compare(before.restDayStopKey, "");
        var after = Machine.tick(before, localOn(2026, 0, 4, 6, 0, 0));
        compare(after.phase, "idle", "06:00:00 begins the rest day");
    }

    function test_restDay_breakOrWaitAcrossSundaySix_landsIdleAndHidesTheOverlay() {
        // A Break that would end at 06:10 stops at 06:00:01 and takes the overlay down.
        var brk = rawBreak(localOn(2026, 0, 3, 23, 55), localOn(2026, 0, 4, 6, 10));
        var st = Machine.tick(brk, localOn(2026, 0, 4, 6, 0, 1));
        assertIdleClean(st);
        compare(effectTypes(st), ["hideOverlay", "notifyRestDay"]);

        var wait = Machine.decorate(Object.assign({}, freshState(), {
            phase: "wait", continueEnabled: true, preset: defaultPreset(), deskEnabled: false
        }));
        st = Machine.tick(wait, localOn(2026, 0, 4, 6, 0, 1));
        assertIdleClean(st);
        compare(effectTypes(st), ["hideOverlay", "notifyRestDay"]);
    }

    function test_restDay_pausedSaturdayBlock_isStoppedWithItsPauseCleared() {
        var locked = Machine.handle(quietBlockOn(2026, 0, 3, 23, 0, longPreset()),
                                    { type: "screenLocked" }, localOn(2026, 0, 3, 23, 30));
        compare(locked.paused, true);
        var st = Machine.tick(locked, localOn(2026, 0, 4, 6, 0, 1));
        assertIdleClean(st);
        compare(effectTypes(st), ["notifyRestDay"]);
    }

    function test_restDay_idleOnSunday_recordsTheDayWithoutEffects() {
        var st = Machine.tick(freshState(), localOn(2026, 0, 4, 10, 0));
        compare(st.phase, "idle");
        compare(st.restDayStopKey, "2026-01-04");
        compare(st.effects.length, 0);
        st = Machine.tick(st, localOn(2026, 0, 4, 11, 0));
        compare(st.restDayStopKey, "2026-01-04", "recorded once for the Sunday");
    }

    function test_restDay_disabledOnSunday_staysDisabled() {
        // Desk Clock off: a sit period that ends while Disabled would raise its own chime.
        var quiet = Machine.decorate(Object.assign({}, freshState(), { deskEnabled: false }));
        var disabled = Machine.handle(quiet, { type: "disable" }, localOn(2026, 0, 3, 20, 0));
        var st = Machine.tick(disabled, localOn(2026, 0, 4, 10, 0));
        compare(st.phase, "disabled");
        compare(st.restDayStopKey, "2026-01-04");
        compare(st.effects.length, 0);
    }

    function test_restDay_manualStartAfterTheKey_runsItsBlockNormally() {
        var keyed = Machine.tick(freshState(), localOn(2026, 0, 4, 6, 0, 1));
        var st = Machine.handle(keyed, { type: "startPreset", preset: defaultPreset() },
                                localOn(2026, 0, 4, 10, 0));
        compare(st.phase, "work", "a manual start is allowed on the rest day");
        st = Machine.tick(st, localOn(2026, 0, 4, 10, 30));
        compare(st.phase, "work", "the day's key stops nothing a second time");
        st = Machine.tick(st, localOn(2026, 0, 4, 10, 50));
        compare(st.phase, "break", "the block reaches its Break normally");
        compare(st.completedBlocks, 1);
    }

    function test_restDay_restoredKeyKeepsAManualBlockRunning() {
        // A restart on the rest day restores its key, so a block started by hand is not stopped again.
        var raw = Machine.decorate({
            phase: "work", deadline: localOn(2026, 0, 4, 11, 0),
            preset: { label: "60/5", workMin: 60, breakMin: 5 },
            completedBlocks: 0, cycleLength: 4, cycleDay: "", pendingBreak: false,
            continueEnabled: false, largeBreak: false, deskEnabled: false,
            phaseStartedAt: localOn(2026, 0, 4, 10, 0), restDayStopKey: workDayOn(2026, 0, 4),
            effects: []
        });
        var st = Machine.tick(raw, localOn(2026, 0, 4, 10, 30));
        compare(st.phase, "work");
        compare(st.effects.length, 0);
    }

    function test_restDay_stopLeavesTheDeskClockRunning() {
        var block = Machine.handle(freshState(), { type: "startPreset", preset: longPreset() },
                                   localOn(2026, 0, 3, 23, 0));
        var st = Machine.tick(block, localOn(2026, 0, 4, 6, 0, 1));
        assertIdleClean(st);
        compare(st.deskEnabled, true, "the Desk Clock setting is untouched");
        compare(Machine.deskInfo(st, localOn(2026, 0, 4, 6, 0, 1)).running, true);
    }
}
