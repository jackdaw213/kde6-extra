// Tests for the Pomodoro state machine (the one test seam).
// Pure behavior: intents + wall-clock time in, state + effects out.
import QtTest 1.0
import "../plasmoid/contents/ui/pomodoro-machine.js" as Machine

TestCase {
    name: "PomodoroMachine"

    // Fixed wall-clock anchor: Thu Jan 1 2026 06:00 LOCAL time, in epoch ms.
    // Local (not UTC) so the end-of-day rule (SPEC-005, 17:00 local) never
    // fires inside the legacy tests, whatever the host timezone: they span at
    // most a few hours, ending well before 17:00.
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

    // The presence tests' unlock instant: 10:00 local on the t0 day — inside
    // Working hours (SPEC-004), so their presenceTicks exercise the Presence
    // window, not the hours gate. (They previously unlocked at the raw UTC t0,
    // whose local wall-clock meaning varies by host timezone.)
    readonly property real tUnlock: atLocal(dayAnchor, 10, 0)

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
        compare(st.effects.map(function (e) { return e.type; }),
                ["showOverlay", "pauseMedia", "chime"]);
    }

    function test_breakNotCounted_beforeExpiry() {
        var st = Machine.handle(start50x10(), { type: "tick" }, t0 + 49 * min);
        compare(st.phase, "work");
        compare(st.completedBlocks, 0);
        compare(st.effects.length, 0);
    }

    // --- Slice 3: break expiry enables Continue ---

    function startBreak() {
        return Machine.handle(start50x10(), { type: "tick" }, t0 + 50 * min + 1);
    }

    // The 4th block's break (cycle 4): a Large Break, 50/10 → 30 min, at t0+80.
    function largeBreakState() {
        var st = Object.assign(start50x10(), { completedBlocks: 3 });
        return Machine.handle(st, { type: "tick" }, t0 + 50 * min + 1);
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

    // --- Slice 4: returning to work (Continue; Skip no longer exists, SPEC-006) ---

    function test_continueInWait_startsFreshWorkOfSamePreset() {
        var wait = Machine.handle(startBreak(), { type: "tick" }, t0 + 60 * min + 1);
        var st = Machine.handle(wait, { type: "continue" }, t0 + 75 * min);
        compare(st.phase, "work");
        compare(st.deadline, t0 + 125 * min);   // fresh 50 minutes from NOW
        compare(st.preset.label, "50/10");
        compare(st.effects.map(function (e) { return e.type; }), ["hideOverlay"]);
    }

    function test_skipBreakConfirmed_isRefusedInEveryPhase() {
        // SPEC-006: Skip no longer exists. The intent is a no-op everywhere.
        var work = start50x10();
        var brk = startBreak();
        var wait = Machine.handle(brk, { type: "tick" }, t0 + 61 * min);
        var dis = Machine.handle(start50x10(), { type: "disable" }, t0 + 10 * min);
        var states = [freshState(), work, brk, wait, dis];
        for (let i = 0; i < states.length; i++) {
            let st = Machine.handle(states[i], { type: "skipBreakConfirmed" }, t0 + 52 * min);
            verify(st === states[i], "skipBreakConfirmed must return the state unchanged in "
                   + states[i].phase);
        }
        // Large break too.
        var large = largeBreakState();
        verify(Machine.handle(large, { type: "skipBreakConfirmed" }, t0 + 52 * min) === large);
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

    // Drive one full work→break→wait→continue cycle; returns the state with the
    // next work block running (its deadline is a fresh work length from the continue).
    function workBreakDone(st) {
        st = Machine.handle(st, { type: "tick" }, st.deadline + 1);
        if (st.phase !== "break")
            return st;
        var breakEnd = st.deadline;
        st = Machine.handle(st, { type: "tick" }, breakEnd);
        return Machine.handle(st, { type: "continue" }, breakEnd);
    }

    function test_fourthBreak_isLarge_derivedFromRule() {
        var st = start50x10();
        // Three normal (50/10) blocks, each break run to its end.
        st = workBreakDone(st);
        st = workBreakDone(st);
        st = workBreakDone(st);
        compare(st.completedBlocks, 3);
        // 4th block: continues at t0+180, expires t0+230 → LARGE break (10 → 30 by rule).
        compare(st.deadline, t0 + 230 * min);
        st = Machine.handle(st, { type: "tick" }, t0 + 230 * min);
        compare(st.phase, "break");
        compare(st.largeBreak, true);
        compare(st.deadline, t0 + 260 * min);   // expiry + 30 min
        compare(st.completedBlocks, 4);
    }

    function test_fourthBreak_largeOverriddenByPresetValue() {
        var preset = { label: "25/5+12", workMin: 25, breakMin: 5, largeBreakMin: 12 };
        var st = Machine.handle(freshState(), { type: "startPreset", preset: preset }, t0);
        st = workBreakDone(st);
        st = workBreakDone(st);
        st = workBreakDone(st);
        compare(st.deadline, t0 + 115 * min);
        st = Machine.handle(st, { type: "tick" }, t0 + 115 * min);
        compare(st.phase, "break");
        compare(st.largeBreak, true);
        compare(st.deadline, t0 + 127 * min);   // expiry + explicit 12 min
    }

    function test_cadenceHoldsAcrossCompletedBreaks() {
        var st = start50x10();
        st = workBreakDone(st);
        st = workBreakDone(st);
        st = workBreakDone(st);
        compare(st.completedBlocks, 3);
        st = Machine.handle(st, { type: "tick" }, st.deadline);  // block 4 → large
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
        compare(st.preset.workMin, 50);         // fresh default 50/10, not the old block
        compare(st.preset.breakMin, 10);
        compare(st.deadline, t0 + 90 * min);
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

    function test_enable_withoutHostDefault_stillUsesBuiltIn50x10() {
        var dis = Machine.handle(start50x10(), { type: "disable" }, t0 + 10 * min);
        dis.defaultPreset = null;
        var st = Machine.handle(dis, { type: "enable" }, t0 + 40 * min);
        compare(st.preset.label, "50/10");
    }

    function test_enable_withGarbageHostDefault_degradesToBuiltIn() {
        var dis = Machine.handle(start50x10(), { type: "disable" }, t0 + 10 * min);
        dis.defaultPreset = { label: "x", workMin: NaN, breakMin: -3 };
        var st = Machine.handle(dis, { type: "enable" }, t0 + 40 * min);
        compare(st.preset.workMin, 50);
        compare(st.preset.breakMin, 10);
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
        compare(st.phase, "break");          // use Continue during a break, not presets

        var work = start50x10();
        st = Machine.handle(work, { type: "startPreset", preset: defaultPreset() }, t0 + 10 * min);
        compare(st.phase, "work");           // presets must not restart a running block
        compare(st.deadline, t0 + 50 * min); // state unchanged
    }

    function test_startPreset_fromWait_startsChosenPreset_andHidesOverlay() {
        // Break finished; overlay waits indefinitely. Picking a different preset
        // must start that block (not silently do nothing / force default 50/10).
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

    // --- Slice 10: Desk Reminder arms at every Work Block start ---

    function test_deskEnabled_armsCountdownAtWorkStart() {
        var st = Machine.initialState();
        st.deskEnabled = true;
        st.deskMinutes = 30;
        st = Machine.handle(st, { type: "startPreset", preset: defaultPreset() }, t0);
        compare(st.phase, "work");
        compare(st.deskDeadline, t0 + 30 * min);  // full interval from block start
        compare(st.deskDue, false);
    }

    function test_deskDisabled_leavesNoCountdown() {
        var st = Machine.handle(freshState(), { type: "startPreset", preset: defaultPreset() }, t0);
        compare(st.deskDeadline, 0);
        compare(st.deskDue, false);
    }

    // --- Slice 11: desk expiry, desk-due persistence, acknowledgement ---

    function startDeskWork() {
        var st = Machine.initialState();
        st.deskEnabled = true;
        st.deskMinutes = 30;
        return Machine.handle(st, { type: "startPreset", preset: defaultPreset() }, t0);
    }

    function test_deskExpiry_showsOverlay_chimes_keepsWorkRunning() {
        var st = Machine.handle(startDeskWork(), { type: "tick" }, t0 + 30 * min + 1);
        compare(st.deskDue, true);
        compare(st.deskDeadline, 0);              // countdown stops while due
        compare(st.phase, "work");                // the Work Block keeps running underneath
        compare(st.deadline, t0 + 50 * min);      // untouched
        compare(st.effects.map(function (e) { return e.type; }),
                ["showDeskOverlay", "chime"]);
    }

    function test_deskDue_persistsWithoutRefiring() {
        var st = Machine.handle(startDeskWork(), { type: "tick" }, t0 + 31 * min);
        st = Machine.handle(st, { type: "tick" }, t0 + 40 * min);
        compare(st.deskDue, true);                // stays up until acknowledged/superseded
        compare(st.effects.length, 0);            // no repeated chime
    }

    function test_deskAck_dismissesAndRestartsCountdown() {
        var due = Machine.handle(startDeskWork(), { type: "tick" }, t0 + 31 * min);
        var st = Machine.handle(due, { type: "deskAck" }, t0 + 35 * min);
        compare(st.deskDue, false);
        compare(st.deskDeadline, t0 + 35 * min + 30 * min); // full interval from NOW
        compare(st.phase, "work");
        compare(st.effects.map(function (e) { return e.type; }), ["hideOverlay"]);
    }

    function test_deskAck_withoutDuePromptIsANoop() {
        var st = startDeskWork();
        var after = Machine.handle(st, { type: "deskAck" }, t0 + 5 * min);
        compare(after.effects.length, 0);
        compare(after.deskDue, false);
        compare(after.deskDeadline, t0 + 30 * min); // countdown untouched
    }

    // Defensive symmetry: if Disable somehow fires while the Desk Overlay is up
    // (unreachable via the fullscreen UI today), the overlay must still be
    // told to hide — matching disable-during-break behavior.
    function test_disable_whileDeskDue_hidesOverlay() {
        var due = Machine.handle(startDeskWork(), { type: "tick" }, t0 + 31 * min);
        var st = Machine.handle(due, { type: "disable" }, t0 + 32 * min);
        compare(st.phase, "disabled");
        compare(st.deskDue, false);
        compare(st.effects.map(function (e) { return e.type; }), ["hideOverlay"]);
    }

    // --- Slice 12: a due Break outranks the Desk Overlay; disable clears desk ---

    function test_dueBreak_beatsDeskPrompt_atSameInstant() {
        // Work and desk deadlines land on the same instant: the Break must win.
        var st = Machine.initialState();
        st.deskEnabled = true;
        st = Machine.handle(st, { type: "startPreset", preset: defaultPreset() }, t0);
        st = Machine.decorate(Object.assign({}, st, { deskDeadline: st.deadline }));
        st = Machine.handle(st, { type: "tick" }, t0 + 50 * min);
        compare(st.phase, "break");
        compare(st.deskDue, false);                   // superseded, not co-existing
        compare(st.deskDeadline, 0);                  // restarts with the next block
        var types = st.effects.map(function (e) { return e.type; });
        compare(types.indexOf("showDeskOverlay"), -1);
        compare(types[0], "showOverlay");             // break content takes the window
    }

    function test_workExpiry_whileDeskDue_supersedesThePrompt() {
        var due = Machine.handle(startDeskWork(), { type: "tick" }, t0 + 31 * min);
        compare(due.deskDue, true);
        var st = Machine.handle(due, { type: "tick" }, t0 + 50 * min + 1);
        compare(st.phase, "break");
        compare(st.deskDue, false);                   // prompt gone; break content shows
        var types = st.effects.map(function (e) { return e.type; });
        compare(types.indexOf("showDeskOverlay"), -1);
    }

    function test_disable_clearsDeskCountdownAndPrompt() {
        var due = Machine.handle(startDeskWork(), { type: "tick" }, t0 + 31 * min);
        var st = Machine.handle(due, { type: "disable" }, t0 + 33 * min);
        compare(st.phase, "disabled");
        compare(st.deskDue, false);
        compare(st.deskDeadline, 0);
        var armed = startDeskWork();
        var off = Machine.handle(armed, { type: "disable" }, t0 + 3 * min);
        compare(off.deskDeadline, 0);
        compare(off.deskDue, false);
    }

    // --- Slice 13: desk countdown survives restarts (wall clock, raw states) ---

    // Builds a state exactly the way main.qml's restore() does: raw fields, no
    // handle() involved. Pre-SPEC-002 snapshots lack the desk fields entirely.
    function restoredDeskState(deskDeadline, deskDue, deskEnabled) {
        return Machine.decorate({
            phase: "work", deadline: t0 + 50 * min,
            preset: { label: "50/10", workMin: 50, breakMin: 10 },
            completedBlocks: 0, cycleLength: 4,
            pendingBreak: false, continueEnabled: false, largeBreak: false,
            deskDeadline: deskDeadline, deskDue: deskDue, deskEnabled: deskEnabled,
            deskMinutes: 30, defaultPreset: null, effects: []
        });
    }

    function test_restartedDeskCountdown_resumesWithOriginalDeadline() {
        var st = Machine.tick(restoredDeskState(t0 + 20 * min, false, true), t0 + 10 * min);
        compare(st.phase, "work");
        compare(st.deskDeadline, t0 + 20 * min);  // untouched by the restart
        compare(st.effects.length, 0);
        st = Machine.tick(st, t0 + 20 * min + 1); // then fires exactly once
        compare(st.deskDue, true);
        compare(st.effects.map(function (e) { return e.type; }),
                ["showDeskOverlay", "chime"]);
    }

    function test_restartedDeskDue_promptSurvivesWithoutRechime() {
        var st = Machine.tick(restoredDeskState(0, true, true), t0 + 45 * min);
        compare(st.deskDue, true);   // overlay must come back after the restart
        compare(st.effects.length, 0);
        var acked = Machine.handle(st, { type: "deskAck" }, t0 + 46 * min);
        compare(acked.deskDeadline, t0 + 46 * min + 30 * min);
    }

    function test_legacySnapshotWithoutDeskFields_armsFreshOnFirstTick() {
        var st = Machine.tick(restoredDeskState(0, false, true), t0 + 10 * min);
        compare(st.deskDeadline, t0 + 40 * min);  // lazily armed: full interval from now
        compare(st.effects.length, 0);
    }

    function test_deskOff_neverArmsLazily() {
        var st = Machine.tick(restoredDeskState(0, false, false), t0 + 10 * min);
        compare(st.deskDeadline, 0);
        compare(st.deskDue, false);
        compare(st.effects.length, 0);
    }

    function test_hostileDeskMinutes_fallBackToDefaultInterval() {
        var raw = restoredDeskState(0, false, true);
        raw.deskMinutes = NaN;
        var st = Machine.handle(raw, { type: "tick" }, t0 + 10 * min);
        compare(st.deskDeadline, t0 + 10 * min + 30 * min);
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
        compare(st.deadline, t0 + 50 * min);
        st = Machine.handle(freshState(), { type: "startPreset",
            preset: { label: "g", workMin: -20, breakMin: 10 } }, t0);
        compare(st.deadline, t0 + 50 * min);
    }

    function test_negativeBreakMin_isStillEnforced() {
        // breakMin: -5 used to skip the rest entirely (instant wait).
        var st = Machine.handle(freshState(), { type: "startPreset",
            preset: { label: "g", workMin: 50, breakMin: -5 } }, t0);
        st = Machine.handle(st, { type: "tick" }, t0 + 50 * min);
        compare(st.phase, "break");
        compare(st.deadline, t0 + 60 * min); // default 10-minute break enforced
        compare(Machine.handle(st, { type: "tick" }, t0 + 55 * min).phase, "break");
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
            completedBlocks: 3, cycleLength: 4,
            pendingBreak: false, continueEnabled: false, largeBreak: false, effects: []
        });
        var st = Machine.tick(raw, t0 + 50 * min);
        compare(st.phase, "break");
        compare(st.deadline, t0 + 50 * min + 30 * min); // fallback break 10, derived large 30
    }

    function test_zeroOrJunkCycleLength_fallsBackToDefault() {
        var mk = function (cycleLength) {
            return Machine.decorate({
                phase: "work", deadline: t0 + 50 * min,
                preset: { label: "g", workMin: 50, breakMin: 10 },
                completedBlocks: 3, cycleLength: cycleLength,
                pendingBreak: false, continueEnabled: false, largeBreak: false, effects: []
            });
        };
        var st0 = Machine.tick(mk(0), t0 + 50 * min);
        compare(st0.largeBreak, true, "cycleLength 0 must fall back to 4 (4th block large)");
        var st1 = Machine.tick(mk(NaN), t0 + 50 * min);
        compare(st1.largeBreak, true, "cycleLength NaN must fall back to 4");
    }

    // --- Slice 15: six-slot preset storage (SPEC-002) ---
    // NOTE: no for/while loops with array subscripts in these tests — this lint
    // build crashes on that pattern (see the Slice 9 note above).

    function test_slots_garbageYieldsSeededBuiltinsAndEmptyUserSlots() {
        [null, "not json", "{}", 42].forEach(function (junk) {
            var r = Machine.normalizePresetSlots(junk);
            compare(r.length, 6, "junk=" + junk);
            compare(r[0].label, "50/10", "junk=" + junk);
            compare(r[1].label, "25/5", "junk=" + junk);
            compare(r[2].label, "45/15", "junk=" + junk);
            compare(r[3], null, "junk=" + junk);
            compare(r[4], null, "junk=" + junk);
            compare(r[5], null, "junk=" + junk);
        });
    }

    function test_slots_handEditedAwayBuiltins_areReSeeded() {
        var r = Machine.normalizePresetSlots(
            '[null,{"label":"25/5","workMin":25,"breakMin":5},null,{"label":"My 60","workMin":60,"breakMin":9}]');
        compare(r[0].label, "50/10");      // restored, never lost
        compare(r[1].label, "25/5");
        compare(r[2].label, "45/15");      // restored
        compare(r[3].label, "60/9");       // user label derives from the minutes
        compare(r[4], null);
        compare(r[5], null);
    }

    function test_slots_legacyThreeEntryArray_migratesToSixSlots() {
        var r = Machine.normalizePresetSlots(
            '[{"label":"50/10","workMin":50,"breakMin":10},' +
            '{"label":"25/5","workMin":25,"breakMin":5},' +
            '{"label":"45/15","workMin":45,"breakMin":15}]');
        compare(r.length, 6);
        compare(r[0].label, "50/10");
        compare(r[3], null);
        compare(r[5], null);
    }

    function test_slots_legacyDisplacedUserPresets_moveIntoUserSlots() {
        // Pre-SPEC-002 editor let users delete built-ins, shifting customs into
        // slots 0-2. Nothing user-made may vanish: built-ins return to 0-2 and
        // the customs land in the user slots, capped at three.
        var legacy = '[{"label":"Mine A","workMin":11,"breakMin":2},' +
            '{"label":"50/10","workMin":50,"breakMin":10},' +
            '{"label":"Mine B","workMin":22,"breakMin":4},' +
            '{"label":"Mine C","workMin":33,"breakMin":6},' +
            '{"label":"Mine D","workMin":44,"breakMin":8},' +
            '{"label":"Mine E","workMin":55,"breakMin":1}]';
        var r = Machine.normalizePresetSlots(legacy);
        compare(r[0].label, "50/10");
        compare(r[1].label, "25/5");
        compare(r[2].label, "45/15");
        compare(r[3].label, "11/2");       // derived: "Mine A" was 11/2
        compare(r[4].label, "22/4");       // derived: "Mine B" was 22/4
        compare(r[5].label, "33/6");       // derived: "Mine C" was 33/6
    }

    function test_slots_junkUserEntries_becomeNulls() {
        var r = Machine.normalizePresetSlots(
            '[{"label":"50/10","workMin":50,"breakMin":10},' +
            '{"label":"25/5","workMin":25,"breakMin":5},' +
            '{"label":"45/15","workMin":45,"breakMin":15},' +
            '"junk",{"label":"ok","workMin":30,"breakMin":6},{"workMin":-5,"breakMin":3}]');
        compare(r[3].label, "30/6"); // sane user entries compact into slots 3-5
        compare(r[4], null);
        compare(r[5], null);
    }

    function test_slots_mutatedMinutes_noLongerMatchBuiltin_movesToUserSlot() {
        // A pre-SPEC-002 edited "50/11" is not the built-in anymore: the built-in
        // is restored AND the user's variant survives as a user preset.
        var r = Machine.normalizePresetSlots(
            '[{"label":"50/10","workMin":51,"breakMin":10},' +
            '{"label":"25/5","workMin":25,"breakMin":5},' +
            '{"label":"45/15","workMin":45,"breakMin":15}]');
        compare(r[0].workMin, 50);
        compare(r[3].label, "51/10");   // derived from the mutated minutes
        compare(r[3].workMin, 51);
    }

    // --- Slice 16: derived preset labels (operator: no custom name field) ---

    function test_slots_userLabels_areDerivedFromMinutes() {
        // The label IS the minutes ("W/B"); stored names are ignored on read.
        // Built-ins keep their canonical labels; legacy hand-named user entries
        // ("Deep Work", "custom") migrate to the derived form.
        var r = Machine.normalizePresetSlots(
            '[{"label":"50/10","workMin":50,"breakMin":10},' +
            '{"label":"25/5","workMin":25,"breakMin":5},' +
            '{"label":"45/15","workMin":45,"breakMin":15},' +
            '{"label":"Deep Work","workMin":90,"breakMin":12},' +
            '{"label":"custom","workMin":25,"breakMin":5}]');
        compare(r[0].label, "50/10");
        compare(r[1].label, "25/5");
        compare(r[2].label, "45/15");
        compare(r[3].label, "90/12");
        compare(r[4].label, "25/5");   // migrated
        compare(r[3].workMin, 90);     // minutes themselves untouched
        compare(r[4].workMin, 25);
    }

    function test_slots_legacyBuiltinMinuteEntry_convergesOnNextWrite() {
        // Pinned round-5 migration edge: a legacy hand-named entry whose
        // MINUTES equal a Built-in ("custom" 25/5) survives every READ (dedup
        // matches its raw stored label first) and displays as a visual
        // duplicate of that Built-in tile — but it is NOT durable storage.
        // The card's mutators write the RELABELED normalized view, whose
        // entry is an exact Built-in match, so the next read after any card
        // write drops it: storage converges, silently, one write after the
        // migration. This pins the convergence so a future refactor cannot
        // accidentally turn it into duplicate storage or eager read-loss.
        var r = Machine.normalizePresetSlots(
            '[{"label":"50/10","workMin":50,"breakMin":10},' +
            '{"label":"25/5","workMin":25,"breakMin":5},' +
            '{"label":"45/15","workMin":45,"breakMin":15},' +
            '{"label":"Deep Work","workMin":90,"breakMin":12},' +
            '{"label":"custom","workMin":25,"breakMin":5}]');
        compare(r[3].label, "90/12");      // filler occupies the first user slot
        compare(r[4].label, "25/5");       // survives the read, relabeled
        // Simulate any card mutation: it persists the relabeled view...
        var echoed = JSON.stringify(r);
        // ...and the next read converges: the Built-in identity is dropped.
        var r2 = Machine.normalizePresetSlots(echoed);
        compare(r2[4], null);
        compare(r2[0].label, "50/10");     // the real Built-in stays canonical
    }

    function test_derivedLabel_returnsWorkOverBreak() {
        compare(Machine.derivedLabel(25, 5), "25/5");
        compare(Machine.derivedLabel(50, 10), "50/10");
        compare(Machine.derivedLabel(45, 15), "45/15");
        compare(Machine.derivedLabel(90, 12), "90/12");
    }

    function test_derivedLabelCollision_minutesAloneEqualBuiltin() {
        // The card's Built-in-collision refusal composes derivedLabel with
        // builtinIndex: a user preset whose MINUTES equal a Built-in derives
        // the Built-in's label and is indistinguishable from it. Different
        // minutes derive a different label: never a false positive.
        compare(Machine.builtinIndex({
            label: Machine.derivedLabel(25, 5), workMin: 25, breakMin: 5 }), 1);
        compare(Machine.builtinIndex({
            label: Machine.derivedLabel(50, 10), workMin: 50, breakMin: 10 }), 0);
        compare(Machine.builtinIndex({
            label: Machine.derivedLabel(50, 11), workMin: 50, breakMin: 11 }), -1);
    }

    // --- Slice 17: UI-normalized presets keep the explicit-large contract ---
    // The card editor writes {label, workMin, breakMin} plus largeBreakMin only
    // when >0. Regression: that exact shape must honor the auto rule vs the
    // explicit override at the 4th (Large) break.

    function test_uiNormalizedPreset_omittedLargeBreak_usesAutoRule() {
        var slots = Machine.normalizePresetSlots(
            '[{"label":"50/10","workMin":50,"breakMin":10},' +
            '{"label":"25/5","workMin":25,"breakMin":5},' +
            '{"label":"45/15","workMin":45,"breakMin":15},' +
            '{"label":"40/4","workMin":40,"breakMin":4}]');
        var st = Machine.handle(freshState(), { type: "startPreset", preset: slots[3] }, t0);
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

    function test_uiNormalizedPreset_explicitLargeBreak_wins() {
        var slots = Machine.normalizePresetSlots(
            '[{"label":"50/10","workMin":50,"breakMin":10},' +
            '{"label":"25/5","workMin":25,"breakMin":5},' +
            '{"label":"45/15","workMin":45,"breakMin":15},' +
            '{"label":"40/4","workMin":40,"breakMin":4,"largeBreakMin":45}]');
        var st = Machine.handle(freshState(), { type: "startPreset", preset: slots[3] }, t0);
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
        compare(st.deskPausedRemainingMs, 0);
    }

    function test_screenLocked_pausesRunningWork_andFreezesDesk() {
        var st = Machine.handle(startDeskWork(), { type: "screenLocked" }, t0 + 10 * min);
        compare(st.phase, "work");
        compare(st.locked, true);
        compare(st.presenceSince, 0);
        compare(st.paused, true);
        compare(st.pausedRemainingMs, 40 * min);
        compare(st.deskPausedRemainingMs, 20 * min);
        compare(st.deadline, 0);
        compare(st.deskDeadline, 0);
        compare(st.effects.length, 0);
    }

    function test_screenLocked_whenAlreadyLocked_isIdentityNoop() {
        var locked = Machine.handle(start50x10(), { type: "screenLocked" }, t0 + 10 * min);
        var again = Machine.handle(locked, { type: "screenLocked" }, t0 + 11 * min);
        verify(again === locked, "a repeated lock observation must not clone state");
    }

    function test_screenUnlocked_resumesWorkAndDeskFromFrozenTimes() {
        var locked = Machine.handle(startDeskWork(), { type: "screenLocked" }, t0 + 10 * min);
        var st = Machine.handle(locked, { type: "screenUnlocked" }, t0 + 40 * min);
        compare(st.locked, false);
        compare(st.presenceSince, t0 + 40 * min);
        compare(st.paused, false);
        compare(st.pausedRemainingMs, 0);
        compare(st.deskPausedRemainingMs, 0);
        compare(st.deadline, t0 + 40 * min + 40 * min);
        compare(st.deskDeadline, t0 + 40 * min + 20 * min);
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

    function test_screenLocked_whileDeskDue_keepsPromptAndFreezesWork() {
        var due = Machine.handle(startDeskWork(), { type: "tick" }, t0 + 31 * min);
        compare(due.deskDue, true);
        var locked = Machine.handle(due, { type: "screenLocked" }, t0 + 32 * min);
        compare(locked.paused, true);
        compare(locked.pausedRemainingMs, 18 * min);
        compare(locked.deskDue, true);
        compare(locked.deskPausedRemainingMs, 0);
        var st = Machine.handle(locked, { type: "screenUnlocked" }, t0 + 42 * min);
        compare(st.deskDue, true);
        compare(st.deskDeadline, 0);
        compare(st.deadline, t0 + 42 * min + 18 * min);
    }

    function presenceOpened(enabled, minutes) {
        return Machine.handle(autoState(enabled, minutes), { type: "screenUnlocked" }, tUnlock);
    }

    function test_presenceTick_atWindow_startsDefault_andNotifiesOnce() {
        var st = Machine.handle(presenceOpened(true, 5), { type: "presenceTick" }, tUnlock + 5 * min);
        compare(st.phase, "work");
        compare(st.preset.label, "50/10");
        compare(st.deadline, tUnlock + 5 * min + 50 * min);
        compare(st.presenceSince, 0);
        compare(st.paused, false);
        compare(st.effects.length, 1);
        compare(st.effects[0].type, "notifyAutoStart");
        compare(st.effects[0].preset, "50/10");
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
        compare(st.preset.label, "50/10");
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

    function test_presenceTick_missingStar_fallsBackToBuiltIn50x10() {
        var st = presenceOpened(true, 5);
        st.defaultPreset = null;
        st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 5 * min);
        compare(st.phase, "work");
        compare(st.preset.label, "50/10");
        compare(st.effects[0].preset, "50/10");
    }

    function test_presenceTick_hostileStar_fallsBackToBuiltIn() {
        var st = presenceOpened(true, 5);
        st.defaultPreset = { label: "x", workMin: NaN, breakMin: -3 };
        st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 5 * min);
        compare(st.preset.workMin, 50);
        compare(st.preset.breakMin, 10);
        compare(st.effects[0].preset, "50/10");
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
        compare(st.effects.length, 0);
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
        compare(st.preset.label, "50/10");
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

    function test_presenceTick_withDeskDue_hidesStaleOverlay() {
        // Defensive path: a restored idle state can still carry a due prompt.
        var st = autoState(true, 5);
        st.presenceSince = tUnlock;
        st.deskDue = true;
        st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 5 * min);
        compare(st.phase, "work");
        compare(st.deskDue, false);
        var types = st.effects.map(function (e) { return e.type; });
        compare(types.indexOf("hideOverlay") >= 0, true);
        compare(types.indexOf("notifyAutoStart") >= 0, true);
        compare(types.indexOf("showOverlay"), -1);
        compare(types.indexOf("chime"), -1);
    }

    function test_presenceTick_startsWorkWithDeskCountdownArmed() {
        var st = autoState(true, 5);
        st.deskEnabled = true;
        st.deskMinutes = 30;
        st.presenceSince = tUnlock;
        st = Machine.handle(st, { type: "presenceTick" }, tUnlock + 5 * min);
        compare(st.phase, "work");
        compare(st.deskDeadline, tUnlock + 5 * min + 30 * min);
    }

    // --- Slice 19: a Paused Work Block ignores ticks and clears on transitions ---

    function test_pausedTick_neitherExpiresWorkNorStepsDesk() {
        var locked = Machine.handle(startDeskWork(), { type: "screenLocked" }, t0 + 10 * min);
        // Far past the original work deadline and the desk deadline.
        var st = Machine.tick(locked, t0 + 300 * min);
        compare(st.phase, "work");
        compare(st.paused, true);
        compare(st.deadline, 0);
        compare(st.deskDeadline, 0);
        compare(st.pausedRemainingMs, 40 * min);
        compare(st.deskPausedRemainingMs, 20 * min);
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
            deskDeadline: 0, deskDue: false, deskEnabled: true, deskMinutes: 30,
            defaultPreset: null,
            autoStartEnabled: true, autoStartMinutes: 5, autoStartArmed: false,
            presenceSince: 0, locked: true,
            paused: true, pausedRemainingMs: 12 * min, deskPausedRemainingMs: 3 * min,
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
        compare(st.deskDeadline, t0 + 120 * min + 3 * min);
    }

    function test_disable_clearsPauseFieldsAndDisarms() {
        var locked = Machine.handle(start50x10(), { type: "screenLocked" }, t0 + 10 * min);
        var st = Machine.handle(locked, { type: "disable" }, t0 + 20 * min);
        compare(st.phase, "disabled");
        compare(st.paused, false);
        compare(st.pausedRemainingMs, 0);
        compare(st.deskPausedRemainingMs, 0);
        compare(st.autoStartArmed, false);
    }

    function test_enterWork_clearsPauseFieldsAndPresenceWindow() {
        var st = autoState(true, 5);
        st.presenceSince = t0 - 10 * min;
        st.paused = true;
        st.pausedRemainingMs = 5 * min;
        st.deskPausedRemainingMs = 2 * min;
        st = Machine.handle(st, { type: "startPreset", preset: defaultPreset() }, t0);
        compare(st.phase, "work");
        compare(st.paused, false);
        compare(st.pausedRemainingMs, 0);
        compare(st.deskPausedRemainingMs, 0);
        compare(st.presenceSince, 0);
    }

    function test_screenLocked_withDeskOff_freezesWorkOnly() {
        var st = Machine.handle(start50x10(), { type: "screenLocked" }, t0 + 10 * min);
        compare(st.pausedRemainingMs, 40 * min);
        compare(st.deskPausedRemainingMs, 0);
        st = Machine.handle(st, { type: "screenUnlocked" }, t0 + 30 * min);
        compare(st.deadline, t0 + 30 * min + 40 * min);
        compare(st.deskDeadline, 0);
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
        var locked = Machine.handle(startDeskWork(), { type: "screenLocked" }, t0 + 10 * min);
        var st = Machine.handle(locked, { type: "startBreakNow" }, t0 + 12 * min);
        verify(st === locked, "a paused block must refuse Start break now");
    }

    function test_screenLocked_atDeskDeadline_preservesDuePrompt() {
        // Locking exactly at the desk deadline, before the next tick, must not
        // turn the already-due prompt into a fresh full interval on unlock.
        var locked = Machine.handle(startDeskWork(), { type: "screenLocked" }, t0 + 30 * min);
        compare(locked.paused, true);
        var resumed = Machine.handle(locked, { type: "screenUnlocked" }, t0 + 40 * min);
        var due = Machine.tick(resumed, t0 + 40 * min + 1);
        compare(due.deskDue, true);
        var types = due.effects.map(function (e) { return e.type; });
        verify(types.indexOf("showDeskOverlay") >= 0,
               "an already-due desk prompt must fire after resume, got " + types);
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

    // --- Slice 21: Working-hours gate for Auto-start (SPEC-004) ---
    // Auto-start may fire only when the tick instant lies in [9:00, 17:00)
    // local time, every day. All instants below are built with atLocal() so
    // the contract pinned is local wall-clock time, not a host timezone.

    function test_presenceTick_outsideHoursAt0800_windowStaysOpen() {
        // The window elapsed at 08:00, outside Working hours: no start, and
        // the Presence window stays open (time accrued keeps counting).
        var opened = atLocal(dayAnchor, 7, 50);
        var st = Machine.handle(autoState(true, 5), { type: "screenUnlocked" }, opened);
        st = Machine.handle(st, { type: "presenceTick" }, atLocal(dayAnchor, 8, 0));
        compare(st.phase, "idle");
        compare(st.presenceSince, opened);
        compare(st.effects.length, 0);
    }

    function test_presenceTick_0900Inclusive_firesWithPresenceAccruedOutsideHours() {
        // Presence opened 08:55 with a 5-minute window: the window elapses
        // exactly at 09:00 and the inclusive edge starts the block then, not
        // at 9:05 — accrued-outside-hours time counts.
        var fire = atLocal(dayAnchor, 9, 0);
        var st = Machine.handle(autoState(true, 5),
                                { type: "screenUnlocked" }, atLocal(dayAnchor, 8, 55));
        st = Machine.handle(st, { type: "presenceTick" }, fire);
        compare(st.phase, "work");
        compare(st.deadline, fire + 50 * min);
        compare(st.presenceSince, 0);
        compare(st.effects.length, 1);
        compare(st.effects[0].type, "notifyAutoStart");
    }

    function test_presenceTick_1700Exclusive_defersToNextMorning0900() {
        // 17:00:00 exactly is outside the span: no start, window stays open,
        // and the still-elapsed window fires on the first in-hours tick the
        // next morning (the overnight deferral).
        var opened = atLocal(dayAnchor, 16, 50);
        var st = Machine.handle(autoState(true, 5), { type: "screenUnlocked" }, opened);
        st = Machine.handle(st, { type: "presenceTick" }, atLocal(dayAnchor, 17, 0));
        compare(st.phase, "idle");
        compare(st.presenceSince, opened);
        compare(st.effects.length, 0);
        var nextDay = dayAnchor.getTime() + 24 * 3600 * 1000;
        st = Machine.handle(st, { type: "presenceTick" }, atLocal(nextDay, 9, 0));
        compare(st.phase, "work");
        compare(st.deadline, atLocal(nextDay, 9, 0) + 50 * min);
    }

    function test_presenceTick_blockStartedBefore1700_runsFullLength() {
        // The gate governs starts, not runs: a block fired at 16:59 keeps its
        // full work length and is not cut short when 17:00 passes.
        var fire = atLocal(dayAnchor, 16, 59);
        var st = Machine.handle(autoState(true, 5),
                                { type: "screenUnlocked" }, atLocal(dayAnchor, 16, 50));
        st = Machine.handle(st, { type: "presenceTick" }, fire);
        compare(st.phase, "work");
        compare(st.deadline, fire + 50 * min);
        st = Machine.handle(st, { type: "tick" }, atLocal(dayAnchor, 17, 30));
        compare(st.phase, "work");
        compare(st.deadline, fire + 50 * min);   // untouched, still running
    }

    function test_presenceTick_reArmedDisabled_outsideHoursDoesNothing_firesNextMorning() {
        // The Disabled re-arm path is gated too: a window elapsing at 20:00
        // starts nothing; the next morning's 09:00 tick does.
        var st = Machine.handle(autoState(true, 5), { type: "disable" }, atLocal(dayAnchor, 8, 0));
        st = Machine.handle(st, { type: "screenLocked" }, atLocal(dayAnchor, 19, 0));
        compare(st.autoStartArmed, true);
        st = Machine.handle(st, { type: "screenUnlocked" }, atLocal(dayAnchor, 19, 30));
        st = Machine.handle(st, { type: "presenceTick" }, atLocal(dayAnchor, 20, 0));
        compare(st.phase, "disabled");
        compare(st.presenceSince, atLocal(dayAnchor, 19, 30));
        compare(st.effects.length, 0);
        var nextDay = dayAnchor.getTime() + 24 * 3600 * 1000;
        st = Machine.handle(st, { type: "presenceTick" }, atLocal(nextDay, 9, 0));
        compare(st.phase, "work");
        compare(st.deadline, atLocal(nextDay, 9, 0) + 50 * min);
    }

    function test_presenceTick_saturdayMorning_fires() {
        // The gate pins hours, not weekdays: Saturday behaves like Monday.
        compare(satAnchor.getDay(), 6, "the chosen anchor must be a Saturday");
        var fire = atLocal(satAnchor, 10, 0);
        var st = Machine.handle(autoState(true, 5),
                                { type: "screenUnlocked" }, atLocal(satAnchor, 9, 55));
        st = Machine.handle(st, { type: "presenceTick" }, fire);
        compare(st.phase, "work");
        compare(st.deadline, fire + 50 * min);
    }

    function test_startPreset_outsideHours_stillEntersWork() {
        // Manual starts are never gated: a preset clicked at 06:00 works.
        var st = Machine.handle(freshState(),
                                { type: "startPreset", preset: defaultPreset() },
                                atLocal(dayAnchor, 6, 0));
        compare(st.phase, "work");
        compare(st.deadline, atLocal(dayAnchor, 6, 0) + 50 * min);
    }

    // --- SPEC-005: end-of-day stop at 17:00 local ---

    function localAt(h, m, sec) {
        var d = new Date(dayAnchor);
        d.setHours(h, m, sec || 0, 0);
        return d.getTime();
    }

    function startedAt(h, m, preset) {
        return Machine.handle(freshState(),
                              { type: "startPreset", preset: preset || defaultPreset() },
                              localAt(h, m));
    }

    function tickAt(st, h, m, sec) {
        return Machine.handle(st, { type: "tick" }, localAt(h, m, sec));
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
        compare(st.deskDeadline, 0);
        compare(st.deskDue, false);
        compare(st.paused, false);
        compare(st.pausedRemainingMs, 0);
    }

    function test_eod_startRecordsPhaseStart() {
        compare(startedAt(10, 0).phaseStartedAt, localAt(10, 0));
        compare(freshState().phaseStartedAt, 0);
    }

    function test_eod_workCrossing1700_endsIdleWithoutBreak() {
        var st = startedAt(16, 30); // ends 17:20
        st = tickAt(st, 17, 10);
        compare(st.phase, "work", "still running past 17:00: finish the block");
        st = tickAt(st, 17, 20);
        assertIdleClean(st);
        compare(effectTypes(st), ["chime", "notifyEndOfDay"]);
        compare(st.completedBlocks, 0, "the day's end restarts the Cycle");
    }

    function test_eod_workEndingExactly1700_stops() {
        // 17:00 is exclusive: a block ending at 17:00 sharp crossed it.
        var st = tickAt(startedAt(16, 10), 17, 0);
        compare(st.phase, "idle");
        compare(effectTypes(st), ["chime", "notifyEndOfDay"]);
    }

    function test_eod_workEndingJustBefore1700_startsBreak_thenBreakStops() {
        // Starts 16:09:59.999, ends 16:59:59.999 — before 17:00: a Break starts,
        // and that Break (running when 17:00 passes) is the day's last phase.
        var st = Machine.handle(freshState(), { type: "startPreset", preset: defaultPreset() },
                                localAt(16, 9, 59) + 999);
        st = Machine.handle(st, { type: "tick" }, localAt(16, 59, 59) + 999);
        compare(st.phase, "break");
        compare(st.completedBlocks, 1);
        st = tickAt(st, 17, 10);
        compare(st.phase, "idle");
    }

    function test_eod_breakCrossing1700_endsIdleAndHidesOverlay() {
        var st = tickAt(startedAt(16, 5), 16, 55); // work ends 16:55, break to 17:05
        compare(st.phase, "break");
        st = tickAt(st, 17, 4, 59);
        compare(st.phase, "break", "the Break runs past 17:00 normally");
        st = tickAt(st, 17, 5);
        assertIdleClean(st);
        compare(effectTypes(st), ["hideOverlay", "notifyEndOfDay"]);
        compare(st.completedBlocks, 0, "the day's end restarts the Cycle");
    }

    function test_eod_breakEndingBefore1700_goesToWaitAsUsual() {
        var st = tickAt(startedAt(15, 0), 15, 50); // break to 16:00
        st = tickAt(st, 16, 0);
        compare(st.phase, "wait");
        compare(st.continueEnabled, true);
        compare(effectTypes(st), []);
    }

    function test_eod_blockStartedManuallyAfter1700_runsNormally() {
        var st = startedAt(18, 0);
        st = tickAt(st, 18, 50);
        compare(st.phase, "break");
        compare(st.completedBlocks, 1);
        st = tickAt(st, 19, 0);
        compare(st.phase, "wait");
        compare(st.continueEnabled, true);
        st = Machine.handle(st, { type: "continue" }, localAt(19, 5));
        compare(st.phase, "work");
        compare(st.phaseStartedAt, localAt(19, 5));
    }

    function test_eod_blockStartedAfter1700_stopsAtNextDays1700() {
        // Crossing is judged from the start instant, across midnight too.
        var st = startedAt(18, 0, { label: "x", workMin: 1400, breakMin: 10 }); // ends 17:20 next day
        var nextDay = dayAnchor.getTime() + 24 * 3600 * 1000;
        compare(Machine.handle(st, { type: "tick" }, atLocal(nextDay, 16, 59)).phase, "work");
        st = Machine.handle(st, { type: "tick" }, atLocal(nextDay, 17, 20));
        compare(st.phase, "idle");
        var shorter = startedAt(18, 0, { label: "y", workMin: 1000, breakMin: 10 }); // ends 10:40 next day
        compare(Machine.handle(shorter, { type: "tick" }, atLocal(nextDay, 10, 40)).phase, "break");
    }

    function test_eod_sleepCascade_workExpired1650_breakCrosses_idle() {
        var st = startedAt(16, 0); // work ends 16:50, break to 17:00
        st = tickAt(st, 20, 0);    // woke up at 20:00
        assertIdleClean(st);
        compare(effectTypes(st).slice(-2), ["hideOverlay", "notifyEndOfDay"]);
        compare(st.completedBlocks, 0);
    }

    function test_eod_sleepCascade_workCrossed_goesStraightToIdle() {
        var st = tickAt(startedAt(16, 30), 23, 0);
        assertIdleClean(st);
        compare(effectTypes(st), ["chime", "notifyEndOfDay"]);
    }

    function test_eod_sleepCascade_noCrossing_isUnchanged() {
        var st = tickAt(startedAt(8, 0), 12, 0); // break 08:50-09:00, waiting since
        compare(st.phase, "wait");
        compare(st.continueEnabled, true);
    }

    function test_eod_legacyStateWithoutPhaseStart_behavesAsBefore() {
        var legacy = Object.assign({}, startedAt(16, 30), { phaseStartedAt: 0 });
        var st = tickAt(legacy, 17, 20);
        compare(st.phase, "break");
        st = tickAt(st, 17, 30);
        compare(st.phase, "wait");
    }

    function test_eod_delayedWorkCrossing_stopsAtItsEnd() {
        var st = startedAt(16, 0, { label: "25/5", workMin: 25, breakMin: 5 });
        st = Machine.handle(st, { type: "startBreakNow" }, localAt(16, 52)); // break to 16:57
        st = Machine.handle(st, { type: "delayBreak" }, localAt(16, 55));     // work to 17:00
        compare(st.phase, "work");
        compare(st.phaseStartedAt, localAt(16, 55));
        st = tickAt(st, 17, 0);
        compare(st.phase, "idle");
        compare(effectTypes(st), ["chime", "notifyEndOfDay"]);
    }

    function test_eod_delayAfterCrossedBreak_keepsTheCrossing() {
        var st = tickAt(startedAt(16, 5), 16, 55);   // break to 17:05
        st = Machine.handle(st, { type: "delayBreak" }, localAt(17, 2)); // work to 17:07
        compare(st.phaseStartedAt, localAt(16, 55), "the crossed phase's start is kept");
        st = Machine.handle(st, { type: "delayBreak" }, localAt(17, 6)); // extend again, 17:11
        st = tickAt(st, 17, 11);
        compare(st.phase, "idle");
    }

    function test_eod_delayedWorkBeforeHours_breaksNormally() {
        var st = tickAt(startedAt(10, 0), 10, 50);
        st = Machine.handle(st, { type: "delayBreak" }, localAt(10, 52));
        st = tickAt(st, 10, 57);
        compare(st.phase, "break");
    }

    function test_eod_startBreakNow_afterCrossing_endsTheDay() {
        var st = startedAt(16, 30);
        var early = Machine.handle(st, { type: "startBreakNow" }, localAt(16, 40));
        compare(early.phase, "break", "before 17:00 it is an ordinary early break");
        var late = Machine.handle(st, { type: "startBreakNow" }, localAt(17, 10));
        assertIdleClean(late);
        compare(effectTypes(late), ["chime", "notifyEndOfDay"]);
    }

    function test_eod_pausedBlock_resumedBefore1700_endingPast1700_stops() {
        var st = startedAt(16, 30);                                          // 50 min
        st = Machine.handle(st, { type: "screenLocked" }, localAt(16, 40));  // 40 min left
        st = tickAt(st, 16, 45);
        compare(st.phase, "work", "a paused block never expires");
        st = Machine.handle(st, { type: "screenUnlocked" }, localAt(16, 50)); // ends 17:30
        st = tickAt(st, 17, 30);
        compare(st.phase, "idle");
    }

    function test_eod_pausedBlock_resumedAfter1700_runsNormally() {
        var st = startedAt(16, 30);
        st = Machine.handle(st, { type: "screenLocked" }, localAt(16, 40));
        st = Machine.handle(st, { type: "screenUnlocked" }, localAt(18, 0)); // ends 18:40
        compare(st.phaseStartedAt, localAt(18, 0));
        st = tickAt(st, 18, 40);
        compare(st.phase, "break");
    }

    function test_eod_pausedBlock_resumedNextMorning_runsNormally() {
        var nextDay = dayAnchor.getTime() + 24 * 3600 * 1000;
        var st = startedAt(10, 0);
        st = Machine.handle(st, { type: "screenLocked" }, localAt(10, 10));
        st = Machine.handle(st, { type: "screenUnlocked" }, atLocal(nextDay, 9, 0)); // 40 min left
        st = Machine.handle(st, { type: "tick" }, atLocal(nextDay, 9, 40));
        compare(st.phase, "break");
    }

    function test_eod_garbagePhaseStart_isIgnored() {
        // Not a finite positive number, after the deadline, or > 48 h old:
        // unknown → the rule is off and a block ending past 17:00 gets its Break.
        var base = startedAt(16, 30); // ends 17:20
        var bad = [1, "abc", NaN, -5, null, undefined, "1767225600000",
                   Infinity, localAt(18, 0), localAt(16, 30) - 49 * 3600 * 1000];
        var st = null;
        for (let i = 0; i < bad.length; i++) {
            st = Object.assign({}, base, { phaseStartedAt: bad[i] });
            st = tickAt(st, 17, 20);
            compare(st.phase, "break", "phaseStartedAt " + String(bad[i]));
        }
        // 47 h old is still trusted: a plausible (if long) phase.
        var ok = Object.assign({}, base, { phaseStartedAt: localAt(16, 30) - 47 * 3600 * 1000 });
        compare(tickAt(ok, 17, 20).phase, "idle");
    }

    function test_eod_dueDeskPromptIsDismissedAtWorkEnd() {
        var st = startedAt(16, 30);
        st.deskEnabled = true;
        st.deskDue = true;
        st = tickAt(st, 17, 20);
        compare(st.phase, "idle");
        compare(st.deskDue, false);
        compare(effectTypes(st), ["hideOverlay", "chime", "notifyEndOfDay"]);
    }

    function test_eod_afterStop_manualStartWorksNormally() {
        var st = tickAt(startedAt(16, 30), 17, 20);
        st = Machine.handle(st, { type: "startPreset", preset: defaultPreset() }, localAt(17, 30));
        compare(st.phase, "work");
        st = tickAt(st, 18, 20);
        compare(st.phase, "break");
    }

    function test_eod_disableClearsPhaseStart() {
        var st = Machine.handle(startedAt(16, 30), { type: "disable" }, localAt(16, 40));
        compare(st.phaseStartedAt, 0);
        st = Machine.handle(st, { type: "enable" }, localAt(16, 50));
        compare(st.phaseStartedAt, localAt(16, 50));
    }

    // --- SPEC-006: forced breaks (no Skip; Large Break delays capped at 3) ---

    // One Delay press from a break, then the delayed work running out back into
    // the break. Returns the state at the re-entered break (or, when the delay
    // was refused, the unchanged break state).
    function delayAndReturn(brk) {
        let delayed = Machine.handle(brk, { type: "delayBreak" }, brk.deadline - 1 * min);
        if (delayed === brk)
            return brk;
        return Machine.handle(delayed, { type: "tick" }, delayed.deadline);
    }

    function test_limitConstant_isThree() {
        compare(Machine.LARGE_BREAK_DELAY_LIMIT, 3);
    }

    function test_smallBreak_delayIsUnlimited() {
        var st = startBreak();
        for (let i = 0; i < 7; i++) {
            compare(st.phase, "break");
            compare(st.largeBreak, false);
            compare(st.canDelay, true);
            compare(st.delayLimited, false);
            compare(st.delaysLeft, null);
            let next = delayAndReturn(st);
            verify(next !== st, "small-break delay #" + (i + 1) + " must be accepted");
            st = next;
        }
        compare(st.phase, "break");
        compare(st.largeDelaysUsed, 0);          // small breaks never count
        compare(st.completedBlocks, 1);
    }

    function test_largeBreak_flags_beforeAnyDelay() {
        var st = largeBreakState();
        compare(st.phase, "break");
        compare(st.largeBreak, true);
        compare(st.largeDelaysUsed, 0);
        compare(st.canDelay, true);
        compare(st.delayLimited, true);
        compare(st.delaysLeft, 3);
    }

    function test_largeBreak_threeDelaysFromBreak_fourthRefused() {
        var st = largeBreakState();
        for (let i = 1; i <= 3; i++) {
            let delayed = Machine.handle(st, { type: "delayBreak" }, st.deadline - 1 * min);
            verify(delayed !== st, "large-break delay #" + i + " must be accepted");
            compare(delayed.phase, "work");
            compare(delayed.pendingBreak, true);
            compare(delayed.largeDelaysUsed, i);
            compare(delayed.completedBlocks, 3);     // the aborted large break is un-counted
            // The delayed work runs out → the break is large again.
            st = Machine.handle(delayed, { type: "tick" }, delayed.deadline);
            compare(st.phase, "break");
            compare(st.largeBreak, true);
            compare(st.completedBlocks, 4);
            compare(st.largeDelaysUsed, i);
            compare(st.delaysLeft, 3 - i);
        }
        compare(st.canDelay, false);
        compare(st.delaysLeft, 0);
        var refused = Machine.handle(st, { type: "delayBreak" }, st.deadline - 1 * min);
        verify(refused === st, "the 4th delay must return the state unchanged");
        compare(refused.phase, "break");
        compare(refused.largeDelaysUsed, 3);
    }

    function test_largeBreak_extendingPendingDelay_countsEachUse() {
        // delayBreak while work && pendingBreak is a use too.
        var st = Machine.handle(largeBreakState(), { type: "delayBreak" }, t0 + 51 * min);
        compare(st.largeDelaysUsed, 1);
        compare(st.canDelay, true);              // work + pendingBreak, next break is large
        compare(st.delaysLeft, 2);
        st = Machine.handle(st, { type: "delayBreak" }, t0 + 52 * min);
        compare(st.largeDelaysUsed, 2);
        compare(st.deadline, t0 + 57 * min);
        st = Machine.handle(st, { type: "delayBreak" }, t0 + 53 * min);
        compare(st.largeDelaysUsed, 3);
        compare(st.deadline, t0 + 58 * min);
        compare(st.canDelay, false);
        compare(st.delaysLeft, 0);
        var refused = Machine.handle(st, { type: "delayBreak" }, t0 + 54 * min);
        verify(refused === st, "the 4th delay (from the pending-break work) is refused");
        compare(refused.deadline, t0 + 58 * min);   // not extended
    }

    function test_largeBreak_mixedDelayPaths_shareOneCounter() {
        var st = Machine.handle(largeBreakState(), { type: "delayBreak" }, t0 + 51 * min);  // 1, from break
        st = Machine.handle(st, { type: "delayBreak" }, t0 + 52 * min);                    // 2, extend
        st = Machine.handle(st, { type: "tick" }, st.deadline);                            // large break again
        compare(st.phase, "break");
        compare(st.largeDelaysUsed, 2);
        st = Machine.handle(st, { type: "delayBreak" }, st.deadline - 1 * min);            // 3, from break
        compare(st.largeDelaysUsed, 3);
        compare(Machine.handle(st, { type: "delayBreak" }, st.deadline - 1) === st, true);
    }

    function test_largeBreak_counterSurvivesStartBreakNow() {
        var st = Machine.handle(largeBreakState(), { type: "delayBreak" }, t0 + 51 * min);
        st = Machine.handle(st, { type: "startBreakNow" }, t0 + 53 * min);
        compare(st.phase, "break");
        compare(st.largeBreak, true);
        compare(st.completedBlocks, 4);
        compare(st.largeDelaysUsed, 1);
        compare(st.delaysLeft, 2);
        compare(st.canDelay, true);
    }

    function test_largeBreak_notDelayable_whenWorkNotPending() {
        // An ordinary Work Block has nothing to delay, and delayBreak is refused.
        var st = Object.assign(start50x10(), { completedBlocks: 3 });
        compare(st.canDelay, false);
        verify(Machine.handle(st, { type: "delayBreak" }, t0 + 5 * min) === st);
    }

    function test_largeBreak_pausedDelayCounts() {
        let delayed = Machine.handle(largeBreakState(), { type: "delayBreak" }, t0 + 51 * min);
        var locked = Machine.handle(delayed, { type: "screenLocked" }, t0 + 52 * min);
        var st = Machine.handle(locked, { type: "delayBreak" }, t0 + 53 * min);
        compare(st.paused, true);
        compare(st.largeDelaysUsed, 2);
        compare(st.pausedRemainingMs, 9 * min);
    }

    function test_largeBreak_counterResetsWhenBreakCompletes() {
        var st = Machine.handle(largeBreakState(), { type: "delayBreak" }, t0 + 51 * min);
        st = Machine.handle(st, { type: "tick" }, st.deadline);       // large break again
        compare(st.largeDelaysUsed, 1);
        var wait = Machine.handle(st, { type: "tick" }, st.deadline);  // break ends
        compare(wait.phase, "wait");
        compare(wait.largeDelaysUsed, 0);
        var cont = Machine.handle(wait, { type: "continue" }, wait.deadline + 1 + t0 + 200 * min);
        compare(cont.largeDelaysUsed, 0);
    }

    function test_largeBreak_nextLargeBreak_getsFreshAllowance() {
        // Use all 3 delays, finish the break, run a whole cycle: the next Large
        // Break has 3 delays again.
        var st = largeBreakState();
        for (let i = 0; i < 3; i++)
            st = delayAndReturn(st);
        compare(st.canDelay, false);
        var breakEnd = st.deadline;
        st = Machine.handle(st, { type: "tick" }, breakEnd);               // break completes
        compare(st.phase, "wait");
        st = Machine.handle(st, { type: "continue" }, breakEnd + 1);
        compare(st.phase, "work");
        compare(st.largeDelaysUsed, 0);
        st = workBreakDone(st);
        st = workBreakDone(st);
        st = workBreakDone(st);                  // blocks 5-7 breaks done
        st = Machine.handle(st, { type: "tick" }, st.deadline);   // block 8 → large break
        compare(st.largeBreak, true);
        compare(st.delaysLeft, 3);
        compare(st.canDelay, true);
    }

    function test_largeBreak_counterResetsOnFreshStart() {
        var used = Object.assign(Machine.initialState(), { largeDelaysUsed: 2 });
        var st = Machine.handle(used, { type: "startPreset", preset: defaultPreset() }, t0);
        compare(st.largeDelaysUsed, 0);
        // From the finished-break wait, a preset is a fresh block too.
        var brk = largeBreakState();
        var spent = Machine.handle(Machine.handle(brk, { type: "delayBreak" }, t0 + 51 * min),
                                   { type: "tick" }, t0 + 56 * min);
        var wait = Machine.handle(spent, { type: "tick" }, spent.deadline);
        st = Machine.handle(wait, { type: "startPreset", preset: defaultPreset() }, spent.deadline + 5 * min);
        compare(st.largeDelaysUsed, 0);
    }

    function test_largeBreak_counterResetsOnDisableAndEnable() {
        var st = Machine.handle(largeBreakState(), { type: "delayBreak" }, t0 + 51 * min);
        compare(st.largeDelaysUsed, 1);
        var dis = Machine.handle(st, { type: "disable" }, t0 + 52 * min);
        compare(dis.largeDelaysUsed, 0);
        var en = Machine.handle(Object.assign(dis, { largeDelaysUsed: 2 }), { type: "enable" }, t0 + 60 * min);
        compare(en.largeDelaysUsed, 0);
    }

    function test_largeBreak_workEndingPast1700_resetsCounter() {
        var st = Object.assign(startedAt(16, 30), { completedBlocks: 3, largeDelaysUsed: 2 });
        st = tickAt(st, 17, 20);                 // block crossed 17:00 → idle, no break
        compare(st.phase, "idle");
        compare(st.largeDelaysUsed, 0);
    }

    function test_largeBreak_breakEndingPast1700_resetsCounter() {
        var st = Object.assign(startedAt(15, 30), { completedBlocks: 3 });
        st = tickAt(st, 16, 21);                 // 4th block expired at 16:20 → large break (30)
        st = Object.assign(st, { largeDelaysUsed: 2, deadline: localAt(17, 10) });
        st = tickAt(st, 17, 11);
        compare(st.phase, "idle");
        compare(st.largeDelaysUsed, 0);
    }

    function test_largeDelaysUsed_persistenceRoundTrip() {
        var st = Machine.handle(largeBreakState(), { type: "delayBreak" }, t0 + 51 * min);
        st = Machine.handle(st, { type: "delayBreak" }, t0 + 52 * min);
        st = Machine.handle(st, { type: "tick" }, st.deadline);
        compare(st.largeDelaysUsed, 2);
        // The host persists the plain field and restores it through the sanitizer.
        var snap = JSON.parse(JSON.stringify({ largeDelaysUsed: st.largeDelaysUsed }));
        var restored = Machine.decorate(Object.assign({}, st, {
            largeDelaysUsed: Machine.saneLargeDelaysUsed(snap.largeDelaysUsed)
        }));
        compare(restored.largeDelaysUsed, 2);
        compare(restored.delaysLeft, 1);
        var d = Machine.handle(restored, { type: "delayBreak" }, restored.deadline - 1 * min);
        compare(d.largeDelaysUsed, 3);
        compare(Machine.handle(Machine.handle(d, { type: "tick" }, d.deadline),
                               { type: "delayBreak" }, d.deadline + 1 * min).largeDelaysUsed, 3);
    }

    function test_saneLargeDelaysUsed_sanitizes() {
        compare(Machine.saneLargeDelaysUsed(undefined), 0);   // old snapshot
        compare(Machine.saneLargeDelaysUsed(null), 0);
        compare(Machine.saneLargeDelaysUsed("2"), 0);
        compare(Machine.saneLargeDelaysUsed(NaN), 0);
        compare(Machine.saneLargeDelaysUsed(Infinity), 0);
        compare(Machine.saneLargeDelaysUsed(-1), 0);
        compare(Machine.saneLargeDelaysUsed(1.5), 0);
        compare(Machine.saneLargeDelaysUsed({}), 0);
        compare(Machine.saneLargeDelaysUsed(0), 0);
        compare(Machine.saneLargeDelaysUsed(2), 2);
        compare(Machine.saneLargeDelaysUsed(3), 3);
        compare(Machine.saneLargeDelaysUsed(99), 3);          // clamped: never grants extra delays
    }

    function test_oldSnapshotState_withoutField_defaultsToZero() {
        var raw = largeBreakState();
        delete raw.largeDelaysUsed;
        raw = Machine.decorate(raw);
        compare(raw.canDelay, true);
        compare(raw.delaysLeft, 3);
        var d = Machine.handle(raw, { type: "delayBreak" }, t0 + 51 * min);
        compare(d.largeDelaysUsed, 1);
        compare(freshState().largeDelaysUsed, 0);
    }

    function test_garbageCounterInState_isTreatedSanely() {
        var st = Machine.decorate(Object.assign(largeBreakState(), { largeDelaysUsed: -5 }));
        compare(st.delaysLeft, 3);
        st = Machine.decorate(Object.assign(largeBreakState(), { largeDelaysUsed: 40 }));
        compare(st.delaysLeft, 0);
        compare(st.canDelay, false);
        verify(Machine.handle(st, { type: "delayBreak" }, t0 + 51 * min) === st);
    }

    function test_flags_inWaitIdleDisabled_areNotDelayable() {
        var wait = Machine.handle(startBreak(), { type: "tick" }, t0 + 61 * min);
        var states = [freshState(), wait,
                      Machine.handle(start50x10(), { type: "disable" }, t0 + 10 * min)];
        for (let i = 0; i < states.length; i++)
            compare(states[i].canDelay, false);
    }

    // --- SPEC-006: restore while away (host restores raw, then ticks once) ---

    // A pendingBreak work block with 2 of 3 Large Break delays spent, as a
    // snapshot would restore it; its work deadline is t0+56.. and long past.
    function restoredDelayedLargeWork() {
        var st = Machine.handle(largeBreakState(), { type: "delayBreak" }, t0 + 51 * min);
        st = Machine.handle(st, { type: "delayBreak" }, t0 + 52 * min);
        compare(st.largeDelaysUsed, 2);
        return JSON.parse(JSON.stringify(Machine.decorate(Object.assign({}, st, { effects: [] }))));
    }

    function test_restoreWhileAway_delayedWorkExpired_reentersLargeBreakWithCount() {
        var raw = Machine.decorate(restoredDelayedLargeWork());
        var workEnd = raw.deadline;
        // Away past the work deadline but inside the re-entered Large Break (30 min).
        var st = Machine.handle(raw, { type: "tick" }, workEnd + 10 * min);
        compare(st.phase, "break");
        compare(st.largeBreak, true);
        compare(st.largeDelaysUsed, 2);
        compare(st.delaysLeft, 1);
        compare(st.canDelay, true);
        compare(st.deadline, workEnd + 30 * min);   // anchored at the original expiry
    }

    function test_restoreWhileAway_breakAlsoExpired_landsInWaitWithCountReset() {
        var raw = Machine.decorate(restoredDelayedLargeWork());
        var st = Machine.handle(raw, { type: "tick" }, raw.deadline + 45 * min);
        compare(st.phase, "wait");
        compare(st.largeDelaysUsed, 0);
        compare(st.canDelay, false);
        compare(st.delayLimited, false);
    }
}
