// Pomodoro state machine — the single test seam.
// Pure: intents + wall-clock epoch-ms time in; state (with emitted effects) out.
// No Qt/Plasma imports. The UI layer executes the emitted effects.
.pragma library

var MIN = 60000;

// Automatic Large Break rule; a preset's explicit largeBreakMin overrides it.
function largeBreakMinutes(breakMin) {
    if (breakMin <= 6) return 20;
    if (breakMin <= 12) return 30;
    return 40;
}

var CYCLE_LENGTH_DEFAULT = 4; // three normal breaks, then a large one

// Desk Clock (SPEC-006): sit/stand period lengths when the host supplies garbage.
var DESK_SIT_MINUTES_DEFAULT = 40;
var DESK_STAND_MINUTES_DEFAULT = 20;
var AUTO_START_MINUTES_DEFAULT = 5; // Presence window when the host supplies garbage

// Working hours (SPEC-004, amended by SPEC-007): Auto-start may fire from 06:00
// local time onward, every day, until the Work target of the current Work Day is
// reached. There is no end hour.
// The Work Day (SPEC-008) starts at this same 06:00 local time: the one constant.
var WORKING_HOURS_START_MIN = 6 * 60;  // 360 — 06:00 local, inclusive

// The rest day (SPEC-009): the Work Day whose start date is a Sunday, so it runs from
// Sunday 06:00 to Monday 06:00. Date.getDay() numbers Sunday 0.
var REST_DAY_WEEKDAY = 0;

// Work Minutes (SPEC-007): a minute counts toward the Work Day's work while a Work
// Block runs unpaused and the focused window is a Work App. The Work target is 8 h
// of Work Minutes per Work Day; the phase running when it is reached is the day's last.
var WORK_TARGET_MS = 8 * 60 * MIN;
var WORK_ACCRUE_MAX_STEP_MS = 120000; // one accrual step credits at most 2 min
var DEFAULT_WORK_APPS = "code, code-oss, codium, cursor, konsole, kitty, alacritty, ghostty, zen, firefox, dolphin, kate, okular, obsidian, libreoffice, vscode, libreoffice-writer, libreoffice-calc, libreoffice-impress, libreoffice-draw, libreoffice-math, libreoffice-base, libreoffice-startcenter";

// Work-block presets (SPEC-006): exactly three slots, all editable, no add or
// delete. These are the seeds: a garbage stored entry is replaced by the seed at
// its index. DEFAULT_PRESET is the star default (55/5).
var DEFAULT_PRESETS = [
    { label: "55/5", workMin: 55, breakMin: 5 },
    { label: "25/5", workMin: 25, breakMin: 5 },
    { label: "45/15", workMin: 45, breakMin: 15 }
];
var DEFAULT_PRESET = DEFAULT_PRESETS[0];

// Hostile-value guards: config JSON is user-editable and presets arrive from
// both the editor and (raw) from restored snapshots. A garbage minute value
// must degrade to a safe fallback, never to a hung timer or a skipped rest.
function saneMinutes(v, fallback) {
    var n = Math.round(Number(v));
    return (isFinite(n) && n > 0) ? n : fallback;
}

// UI naming contract: a preset's label IS its minutes ("W/B") — there is no
// custom name field anywhere, so every preset shows its minutes-derived identity.
function derivedLabel(workMin, breakMin) {
    return saneMinutes(workMin, 0) + "/" + saneMinutes(breakMin, 0);
}

// Returns a preset whose minute fields are guaranteed sane. largeBreakMin is
// kept only when strictly positive (0/negative/NaN = "derive automatically",
// matching the editor contract).
function normalizePreset(p) {
    var out = {
        label: p && p.label ? String(p.label) : DEFAULT_PRESET.label,
        workMin: saneMinutes(p && p.workMin, DEFAULT_PRESET.workMin),
        breakMin: saneMinutes(p && p.breakMin, DEFAULT_PRESET.breakMin)
    };
    var large = saneMinutes(p && p.largeBreakMin, 0);
    if (large > 0)
        out.largeBreakMin = large;
    return out;
}

function saneCycleLength(v) {
    var n = Math.round(Number(v));
    return (isFinite(n) && n >= 1) ? n : CYCLE_LENGTH_DEFAULT;
}

// Normalizes the stored work presets into exactly three sane entries (SPEC-006).
// Accepts a JSON string (config form) or an array; anything else yields the
// three seeds. An entry is garbage when it is not an object or its work or break
// minutes are not positive; garbage at index i becomes a copy of DEFAULT_PRESETS[i].
// Every entry's label is derivedLabel(workMin, breakMin). Duplicates are allowed.
function normalizePresets(raw) {
    var arr = null;
    try {
        var v = typeof raw === "string" ? JSON.parse(raw || "null") : raw;
        if (Array.isArray(v))
            arr = v;
    } catch (e) {
        arr = null;
    }
    var out = [];
    for (var i = 0; i < DEFAULT_PRESETS.length; i++) {
        var p = arr ? arr[i] : null;
        var garbage = !p || typeof p !== "object"
            || saneMinutes(p.workMin, 0) <= 0
            || saneMinutes(p.breakMin, 0) <= 0;
        if (garbage) {
            out.push(Object.assign({}, DEFAULT_PRESETS[i]));
            continue;
        }
        var entry = {
            label: derivedLabel(p.workMin, p.breakMin),
            workMin: saneMinutes(p.workMin, 0),
            breakMin: saneMinutes(p.breakMin, 0)
        };
        var large = saneMinutes(p.largeBreakMin, 0);
        if (large > 0)
            entry.largeBreakMin = large;
        out.push(entry);
    }
    return out;
}

function pad2(n) {
    return (n < 10 ? "0" : "") + n;
}

// Local calendar date key "YYYY-MM-DD" of an epoch-ms instant. A plain calendar
// date: the day rules use workDayKey (SPEC-008); dayKey only formats it.
function dayKey(ms) {
    var d = new Date(ms);
    return d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate());
}

// The Work Day (SPEC-008) runs from 06:00 local time to the next 06:00. Work Minutes,
// the Work target, the Cycle count and the state file's dayKey all belong to a Work
// Day. Built with the Date constructor, so a DST day still starts at local 06:00.
function workDayBoundary(year, month, day) {
    return new Date(year, month, day, Math.floor(WORKING_HOURS_START_MIN / 60),
                    WORKING_HOURS_START_MIN % 60, 0, 0).getTime();
}

// Epoch ms of the latest local 06:00 at or before the instant: when its Work Day began.
function workDayStart(ms) {
    var d = new Date(ms);
    var year = d.getFullYear();
    var month = d.getMonth();
    var day = d.getDate();
    var today = workDayBoundary(year, month, day);
    return ms >= today ? today : workDayBoundary(year, month, day - 1);
}

// The Work Day key "YYYY-MM-DD": the calendar date on which the instant's Work Day
// started. 05:59 on 12 Dec is "2026-12-11"; 06:00 on 12 Dec is "2026-12-12".
function workDayKey(ms) {
    return dayKey(workDayStart(ms));
}

// True when the instant falls in a different Work Day than prevKey. This is the
// day change that rewrites the snapshot and the state file (SPEC-008).
function workDayChanged(prevKey, ms) {
    return workDayKey(ms) !== prevKey;
}

// True inside the rest day (SPEC-009): the Work Day that started on a Sunday. Auto-start
// never fires in it, and the first tick of it stops any running phase.
function isRestDay(ms) {
    return new Date(workDayStart(ms)).getDay() === REST_DAY_WEEKDAY;
}

// The Cycle as the popup shows it (SPEC-006 Part A, SPEC-008). blockNo is the Work
// Block that is running or runs next in this Work Day: its effective completed count
// + 1, where the count is 0 when cycleDay is not this Work Day's key. During a Break
// it is the block that just finished (the Work Day's completedBlocks). largeNext: the
// Break after blockNo is Large.
function cycleInfo(state, now) {
    var done = Number(state.completedBlocks);
    var today = (state.cycleDay === workDayKey(now) && isFinite(done) && done > 0)
        ? Math.floor(done)
        : 0;
    var cycleLength = saneCycleLength(state.cycleLength);
    var blockNo = state.phase === "break" ? today : today + 1;
    return {
        blockNo: blockNo,
        cycleLength: cycleLength,
        largeNext: blockNo > 0 && blockNo % cycleLength === 0
    };
}

// A non-negative finite epoch-ms or duration value; anything else reads as 0.
function nonNegativeMs(v) {
    var n = Number(v);
    return (isFinite(n) && n > 0) ? n : 0;
}

function initialState() {
    return decorate({
        phase: "idle",
        deadline: 0,
        preset: null,
        completedBlocks: 0,   // counts Work Blocks whose break actually started
        // Work Day key ("YYYY-MM-DD") of the last counted Break; "" = unknown.
        // A Break in another Work Day restarts the Cycle count (SPEC-006 Part A, SPEC-008).
        cycleDay: "",
        cycleLength: CYCLE_LENGTH_DEFAULT,
        pendingBreak: false,  // true while working through a delayed break
        // Epoch ms the current Work/Break phase began (SPEC-005); 0 = unknown
        // (idle/wait/disabled, or a legacy snapshot) — the end-of-day rule is off.
        phaseStartedAt: 0,
        continueEnabled: false,
        largeBreak: false,
        // Desk Clock (SPEC-006): an independent sit/stand posture clock. Config
        // rides the state like cycleLength; deskDeadline is epoch ms while the
        // clock runs (0 while frozen), deskRemainingMs the frozen time (0 = a
        // full period of the current posture), deskDue the switch prompt.
        deskEnabled: true,
        deskSitMinutes: DESK_SIT_MINUTES_DEFAULT,
        deskStandMinutes: DESK_STAND_MINUTES_DEFAULT,
        deskPosture: "sit",
        deskDeadline: 0,
        deskRemainingMs: 0,
        deskDue: false,
        deskUserPaused: false,  // the operator's meeting pause (persisted)
        defaultPreset: null,  // host-resolved star preset; null = built-in default
        // Presence (SPEC-003): host-supplied config, machine-owned window/pause.
        // presenceSince 0 = no window; only the lock/unlock intents touch it.
        autoStartEnabled: false,
        autoStartMinutes: 5,
        autoStartArmed: false,
        presenceSince: 0,
        locked: false,
        paused: false,
        pausedRemainingMs: 0,
        // Work Minutes (SPEC-007): the Work Day key of the total, the Work Day's total,
        // the instant the Work target was reached (0 = not yet) and the last accrual
        // instant (host-only, never persisted).
        workDay: "",
        workedMs: 0,
        workTargetReachedAt: 0,
        lastAccrueAt: 0,
        // Work Day key of the rest day already handled (SPEC-009); "" = none yet.
        restDayStopKey: "",
        effects: []
    });
}

function decorate(st) {
    st.remainingMs = function (now) { return Math.max(0, this.deadline - now); };
    return st;
}

// Every intent's result passes through deskSync: no intent carries desk code of
// its own. The Desk Clock counts up to `now` before a non-tick intent applies, so
// a period that ended before the intent is due (its chime kept), not frozen at
// 1 ms. A tick syncs the clock at each phase boundary itself. An intent that
// changes nothing returns the same state object, which the host treats as
// "nothing happened".
function handle(state, intent, now) {
    if (intent.type === "tick")
        return tick(state, now);
    var pre = deskSync(state, now);
    var before = state.effects || [];
    var raised = (pre.effects || []).slice(before.length); // desk chimes of this call
    var next = applyIntent(pre, intent, now);
    if (next === pre)
        return pre === state ? state : withEffects(pre, raised);
    var out = deskSync(next, now);
    return raised.length === 0 ? out : withEffects(out, raised.concat(out.effects));
}

function applyIntent(state, intent, now) {
    switch (intent.type) {
    case "startPreset":
        // Presets start a fresh Work Block: allowed from any non-timing state
        // (idle, finished-break wait, meeting mode). Refused only while timing.
        if (state.phase === "work" || state.phase === "break")
            return state;
        return enterWork(state, intent.preset, now,
                         state.phase === "wait" ? [{ type: "hideOverlay" }] : []);
    case "tick":
        return tick(state, now);
    case "continue":
        if (state.phase !== "wait")
            return state; // button disabled; defensive
        return withEffects(enterWork(state, state.preset, now, []), [{ type: "hideOverlay" }]);
    case "skipBreakConfirmed":
        if (state.phase !== "break")
            return state;
        return withEffects(enterWork(state, state.preset, now, []), [{ type: "hideOverlay" }]);
    case "delayBreak":
        if (state.phase === "break")
            return withEffects(delayWork(state, now, 5 * MIN), [{ type: "hideOverlay" }]);
        if (state.phase === "work" && state.pendingBreak)
            return withEffects(delayWork(state, now, 5 * MIN), []); // extend again; no rollback
        return state;
    case "startBreakNow":
        // A Paused Work Block is not running: ending it would discard the frozen
        // work the user still owes. Resume it first (unlock), then end it.
        if (state.phase !== "work" || state.paused === true)
            return state;
        // A block in which the Work target was reached ends the day when the user
        // ends it, exactly as if it had expired (SPEC-005, judged by SPEC-007).
        if (crossedEndOfDay(state, now))
            return endOfDayFromWork(state);
        return enterBreak(state, now);
    case "deskAck":
        // "Done — I switched": the prompt is answered and the other posture
        // starts; deskSync starts its period while the clock runs.
        if (state.deskDue !== true)
            return state;
        var acked = Object.assign({}, state);
        acked.deskDue = false;
        acked.deskPosture = state.deskPosture === "stand" ? "sit" : "stand";
        acked.deskDeadline = 0;
        acked.deskRemainingMs = 0;
        acked.effects = [];
        return decorate(acked);
    case "deskPause":
        // Meeting pause: deskSync freezes the clock and keeps its remaining time.
        // A due prompt is withdrawn (no prompt during a meeting); the posture stays.
        if (state.deskUserPaused === true && state.deskDue !== true)
            return state;
        var pausedDesk = Object.assign({}, state);
        pausedDesk.deskUserPaused = true;
        pausedDesk.deskDue = false;
        pausedDesk.effects = [];
        return decorate(pausedDesk);
    case "deskResume":
        if (state.deskUserPaused !== true)
            return state;
        var resumedDesk = Object.assign({}, state);
        resumedDesk.deskUserPaused = false;
        resumedDesk.effects = [];
        return decorate(resumedDesk);
    case "disable":
        if (state.phase === "disabled")
            return state;
        // The overlay can only be up for break/wait content. The Desk Clock keeps
        // running in Disabled, and a due prompt stays until it is acknowledged.
        var hid = (state.phase === "break" || state.phase === "wait")
            ? [{ type: "hideOverlay" }] : [];
        return withEffects(disable(state), hid);
    case "enable":
        if (state.phase !== "disabled")
            return state;
        // SPEC-002/006: the host resolves the star preset (one of three slots);
        // null/garbage falls back to the built-in default via normalization.
        return enterWork(state, state.defaultPreset || DEFAULT_PRESET, now, []);
    case "screenLocked":
        return screenLocked(state, now);
    case "screenUnlocked":
        return screenUnlocked(state, now);
    case "presenceTick":
        return presenceTick(state, now);
    case "presenceUnavailable":
        return presenceUnavailable(state);
    default:
        return state;
    }
}

// Screen lock pauses only a running, unpaused Work Block: its remaining work
// time is frozen and its deadline stops (SPEC-003 / ADR-0003).
// A Break keeps its wall-clock deadline; the wait has none to keep.
function screenLocked(state, now) {
    return deskOnLock(lockWork(state, now));
}

function lockWork(state, now) {
    // A Disabled phase arms from a real lock even when an earlier source outage
    // already marked the machine locked. Do this before the identity guard, or
    // the first real lock after the outage would never re-arm Auto-start.
    if (state.phase === "disabled" && state.autoStartArmed !== true) {
        var armed = Object.assign({}, state);
        armed.locked = true;
        armed.presenceSince = 0;
        armed.autoStartArmed = true;
        armed.effects = [];
        return decorate(armed);
    }
    if (state.locked === true) {
        // A source outage marks the session locked but leaves a running Work
        // Block running (pause is off while the source is unreadable). The
        // first real observation after recovery must still freeze it.
        if (state.phase !== "work" || state.paused === true || state.deadline <= now)
            return state;
    }
    var st = Object.assign({}, state);
    st.locked = true;
    st.presenceSince = 0;
    st.effects = [];
    // A block whose deadline already passed is finished, not paused: leave the
    // deadline alone so the next tick starts the Break at the original expiry,
    // and the locked time counts as Break time (SPEC-003).
    if (st.phase === "work" && st.paused !== true && st.deadline > now) {
        st.paused = true;
        st.pausedRemainingMs = Math.max(0, st.deadline - now);
        st.deadline = 0;
    }
    return decorate(st);
}

// Locking resets the Desk Clock to a fresh sitting period (operator choice),
// whether or not a Work Block was running: the posture returns to "sit" and any
// prompt or frozen time is dropped. Identity when it is already reset.
function deskOnLock(state) {
    if (state.deskPosture === "sit" && state.deskDue !== true
        && !state.deskDeadline && !state.deskRemainingMs)
        return state;
    var st = Object.assign({}, state);
    st.deskPosture = "sit";
    st.deskDue = false;
    st.deskDeadline = 0;
    st.deskRemainingMs = 0;
    return decorate(st);
}

// The Presence window is config: a hostile value rounds, clamps 1-60, and
// falls back to 5. It never yields a non-positive or unbounded window.
function autoStartWindowMinutes(v) {
    var n = Math.round(Number(v));
    if (!isFinite(n))
        return AUTO_START_MINUTES_DEFAULT;
    return Math.min(60, Math.max(1, n));
}

// True when Auto-start may fire at the epoch-ms instant (SPEC-004 as amended by
// SPEC-007, SPEC-008, SPEC-009): the local wall clock is at or after 06:00, the instant
// is not in the rest day, and the Work target of the current Work Day is not reached
// yet. There is no end hour. Standard date API only; no config.
function inWorkingHours(state, now) {
    var d = new Date(now);
    var minutesOfDay = d.getHours() * 60 + d.getMinutes();
    return minutesOfDay >= WORKING_HOURS_START_MIN && !isRestDay(now)
        && !workTargetReached(state, now);
}

// The only automatic-start path (SPEC-003): sustained Presence from idle or
// Disabled, gated to Working hours (SPEC-004). Timing phases and the
// finished-break wait are never interrupted; Disabled additionally requires a
// screen lock to have re-armed auto-start. A tick rejected by any guard —
// including the Working-hours gate — returns the state unchanged, so the open
// Presence window survives and the first in-hours tick fires.
function presenceTick(state, now) {
    if (state.autoStartEnabled !== true || state.locked === true)
        return state;
    if (state.phase !== "idle" && state.phase !== "disabled")
        return state;
    if (state.phase === "disabled" && state.autoStartArmed !== true)
        return state;
    var since = Number(state.presenceSince);
    if (!isFinite(since) || since <= 0 || since > now)
        return state;
    if (now - since < autoStartWindowMinutes(state.autoStartMinutes) * MIN)
        return state;
    // Working hours (SPEC-004, SPEC-007): Auto-start fires only from 06:00 local
    // and only while the Work Day's Work target is unmet. A rejected tick leaves the
    // Presence window open, so the first admissible tick fires.
    if (!inWorkingHours(state, now))
        return state;
    var preset = normalizePreset(state.defaultPreset || DEFAULT_PRESET);
    var effects = [{ type: "notifyAutoStart",
                     preset: derivedLabel(preset.workMin, preset.breakMin) }];
    // SPEC-008 Part B: an automatic start ends the operator's meeting pause, so the
    // Desk Clock runs with the new Work Block (deskSync starts its period). deskEnabled
    // and a due prompt are left alone. A manual start (startPreset) keeps the pause.
    var started = enterWork(state, preset, now, effects);
    started.deskUserPaused = false;
    return started;
}

// The lock source failed while the machine was loaded: close the Presence
// window and treat the session as away until a fresh observation arrives, so a
// stale window cannot auto-start after an outage. Host-driven.
function presenceUnavailable(state) {
    if (state.locked === true && state.presenceSince === 0)
        return state;
    var st = Object.assign({}, state);
    st.locked = true;
    st.presenceSince = 0;
    st.effects = [];
    return decorate(st);
}

// Unlock opens a fresh Presence window and resumes a Paused Work Block from the
// frozen remaining time. Repeated observations are identity no-ops (a monitor
// poll must never restart the window); the first observation after a restore is
// the one that opens it.
function screenUnlocked(state, now) {
    if (state.locked !== true && state.presenceSince > 0)
        return state;
    var st = Object.assign({}, state);
    st.locked = false;
    st.presenceSince = now;
    st.effects = [];
    if (st.phase === "work" && st.paused === true) {
        st.paused = false;
        // The resumed block keeps its start: the Work target is judged on the block
        // that reached it, paused or not (SPEC-007 Part D).
        st.deadline = now + Math.max(0, st.pausedRemainingMs);
        st.pausedRemainingMs = 0;
    }
    return decorate(st);
}

// The rest day begins (SPEC-009) at the first tick of a Sunday Work Day. Each rest day
// is handled once: restDayStopKey holds its Work Day key. A running Work Block, Break or
// finished-break wait lands on Idle exactly as endOfDay does; the old cascade does not
// run for it. Idle and Disabled only record the day. The Desk Clock is synced to now.
function restDayStart(state, now) {
    // The Desk Clock counts up to now first, so a period that ended meanwhile keeps its chime.
    var synced = deskSync(withEffects(state, []), now);
    var out;
    if (synced.phase === "work" || synced.phase === "break" || synced.phase === "wait") {
        var notice = [{ type: "notifyRestDay" }];
        var stopEffects = synced.phase === "work"
            ? notice
            : [{ type: "hideOverlay" }].concat(notice);
        out = endOfDay(synced, (synced.effects || []).concat(stopEffects));
    } else {
        out = Object.assign({}, synced);
    }
    out.restDayStopKey = workDayKey(now);
    return deskSync(out, now);
}

function tick(state, now) {
    // The rest day (SPEC-009): handled once per Sunday Work Day, before the cascade.
    if (isRestDay(now) && state.restDayStopKey !== workDayKey(now))
        return restDayStart(state, now);
    // Cascade: one tick may cross several phase boundaries (e.g. everything
    // expired while the session was away). Anchors stay at the original
    // expiry instants; effects accumulate across the crossed boundaries.
    // The Desk Clock is synced at each boundary too, so it counts up to the
    // boundary instant (not to the tick's) and freezes there.
    var st = state;
    var acc = [];
    for (var guard = 0; guard < 10; guard++) {
        if (st.phase === "disabled" || st.phase === "idle") break;
        // A Paused Work Block has no active deadline; it must never expire
        // behind the lock screen (SPEC-003).
        if (st.phase === "work" && st.paused === true) break;
        // End-of-day stop (SPEC-005, judged by SPEC-007, immediate under SPEC-009): the
        // Work Block in which the Work target was reached stops on this tick, at the
        // earlier of now and its own deadline. No Break starts; the day goes idle.
        if (st.phase === "work" && crossedEndOfDay(st, Math.min(now, st.deadline))) {
            var stopAt = Math.min(now, st.deadline);
            var stopped = deskSync(withEffects(st, []), stopAt);
            st = deskSync(endOfDayFromWork(stopped), stopAt);
            acc = acc.concat(stopped.effects, st.effects);
            continue;
        }
        if (st.phase === "work" && now >= st.deadline) {
            var end = st.deadline;
            var before = deskSync(withEffects(st, []), end);
            st = deskSync(enterBreak(before, end), end);
            acc = acc.concat(before.effects, st.effects);
            continue;
        }
        if (st.phase === "break" && now >= st.deadline) {
            var stop = st.deadline;
            var afterBreak = crossedEndOfDay(st, stop) ? endOfDayFromBreak(st) : enterWait(st);
            st = deskSync(afterBreak, stop);
            acc = acc.concat(st.effects);
            continue;
        }
        break;
    }
    return deskSync(withEffects(st, acc), now);
}

// The posture period length in ms for "sit" or "stand"; hostile minutes fall
// back to the defaults.
function deskPeriodMs(state, posture) {
    return posture === "stand"
        ? saneMinutes(state.deskStandMinutes, DESK_STAND_MINUTES_DEFAULT) * MIN
        : saneMinutes(state.deskSitMinutes, DESK_SIT_MINUTES_DEFAULT) * MIN;
}

// The Desk Clock runs whenever the operator is at the computer and it is not
// paused by hand: enabled, not user-paused, not locked, and the Pomodoro phase
// is idle, work or disabled. A Break and the finished-break wait freeze it.
function deskRunning(state) {
    return state.deskEnabled === true
        && state.deskUserPaused !== true
        && state.locked !== true
        && (state.phase === "idle" || state.phase === "work" || state.phase === "disabled");
}

// The single desk rule set (SPEC-006 Part B), applied to every handle() and
// tick() result. It returns the SAME object when nothing changes. The only
// effect it can add is a chime, appended to the incoming effects.
function deskSync(state, now) {
    var deadline = nonNegativeMs(state.deskDeadline);
    var remaining = nonNegativeMs(state.deskRemainingMs);
    var due = state.deskDue === true;
    var posture = state.deskPosture === "stand" ? "stand" : "sit";
    var chime = false;
    if (state.deskEnabled !== true) {
        // 1: not enabled — nothing counts, no prompt, back to sitting.
        deadline = 0;
        remaining = 0;
        due = false;
        posture = "sit";
    } else {
        var running = deskRunning(state);
        if (due) {
            // 2: a due prompt stops the countdown until it is acknowledged.
            deadline = 0;
        } else if (running && deadline === 0) {
            // 3: start the period: the frozen remainder, else a full period.
            deadline = now + (remaining > 0 ? remaining : deskPeriodMs(state, posture));
            remaining = 0;
        } else if (!running && deadline > 0) {
            // 4: freeze the remaining time (at least 1 ms, so a just-reached
            // deadline still fires on resume).
            remaining = Math.max(1, deadline - now);
            deadline = 0;
        }
        if (running && deadline > 0 && now >= deadline) {
            // 5: the period ended — the switch prompt is due.
            due = true;
            deadline = 0;
            chime = true;
        }
    }
    var changed = deadline !== state.deskDeadline
        || remaining !== state.deskRemainingMs
        || due !== state.deskDue
        || posture !== state.deskPosture;
    if (!changed)
        return state;
    var st = Object.assign({}, state);
    st.deskDeadline = deadline;
    st.deskRemainingMs = remaining;
    st.deskDue = due;
    st.deskPosture = posture;
    if (chime)
        st.effects = (state.effects || []).concat([{ type: "chime" }]);
    return decorate(st);
}

// The Desk Clock as the UI shows it. remainingMs is the live time while the
// clock runs, the frozen time while it does not, and a full period when neither
// is recorded.
function deskInfo(state, now) {
    var running = deskRunning(state);
    var remainingMs;
    if (running && state.deskDeadline > 0)
        remainingMs = Math.max(0, state.deskDeadline - now);
    else if (state.deskRemainingMs > 0)
        remainingMs = state.deskRemainingMs;
    else
        remainingMs = deskPeriodMs(state, state.deskPosture);
    return {
        enabled: state.deskEnabled === true,
        posture: state.deskPosture === "stand" ? "stand" : "sit",
        running: running,
        userPaused: state.deskUserPaused === true,
        due: state.deskDue === true,
        remainingMs: remainingMs
    };
}

// Work Minutes (SPEC-007 Part A). A Work Minute is a minute of a Work Block that
// runs unpaused while the focused window is a Work App. Pure: the host feeds the
// focus answer on every tick.

// Work App names: comma-separated, trimmed, lowercase; empty entries dropped.
function parseWorkApps(str) {
    var raw = (str === null || str === undefined) ? "" : String(str);
    var out = [];
    raw.split(",").forEach(function (part) {
        var name = part.trim().toLowerCase();
        if (name.length > 0)
            out.push(name);
    });
    return out;
}

// True when the focused window's app id is a Work App: the lowercase id, minus a
// trailing ".desktop", equals an entry, or its part after the last "." does
// (org.kde.konsole → konsole, app.zen_browser.zen → zen). Unknown id → false.
function isWorkApp(appId, list) {
    if (typeof appId !== "string" || !Array.isArray(list))
        return false;
    var id = appId.trim().toLowerCase();
    if (id.length > 8 && id.slice(-8) === ".desktop")
        id = id.slice(0, -8);
    if (id.length === 0)
        return false;
    var tail = id.slice(id.lastIndexOf(".") + 1);
    for (var i = 0; i < list.length; i++) {
        var entry = String(list[i]).trim().toLowerCase();
        if (entry.length > 0 && (entry === id || entry === tail))
            return true;
    }
    return false;
}

// Work Minutes accrual. Returns a NEW state (the input is not mutated). The host
// calls it on every 1 s tick BEFORE tick(), so a Work target reached during a
// block is recorded before that block's expiry is judged. It credits the interval
// since the last accrual, but only the part inside a Work Block that runs unpaused
// while the focused app is a Work App:
//   - it starts at the latest of the last accrual, the block's start and the Work
//     Day's 06:00 start (workDayStart), and ends at the earlier of now and the
//     block's own deadline, so a Break never counts and a block that runs across
//     06:00 credits its later part to the new Work Day;
//   - one call credits at most WORK_ACCRUE_MAX_STEP_MS, so a resume after sleep
//     never back-fills the downtime.
// A new Work Day (workDayChanged) resets the total and the target instant first,
// whether or not a Work Block runs. The first call after a restart (lastAccrueAt 0)
// only records the instant. A non-finite or non-positive `now` changes nothing.
function accrueWork(state, now, focusedIsWorkApp) {
    var t = Number(now);
    if (!isFinite(t) || t <= 0)
        return state;
    var st = Object.assign({}, state);
    if (workDayChanged(st.workDay, t)) {
        st.workDay = workDayKey(t);
        st.workedMs = 0;
        st.workTargetReachedAt = 0;
    }
    var last = nonNegativeMs(state.lastAccrueAt);
    if (st.phase === "work" && st.paused !== true && focusedIsWorkApp === true && last > 0 && t > last) {
        var from = Math.max(last, nonNegativeMs(st.phaseStartedAt), workDayStart(t));
        var to = nonNegativeMs(st.deadline) > 0 ? Math.min(t, st.deadline) : t;
        var step = Math.min(to - from, WORK_ACCRUE_MAX_STEP_MS);
        if (step > 0) {
            var before = nonNegativeMs(st.workedMs);
            st.workedMs = before + step;
            // The Work target is recorded at its crossing instant inside this step,
            // never later than the step's end, so it falls within the block that
            // reached it (see crossedEndOfDay).
            if (st.workedMs >= WORK_TARGET_MS && !(nonNegativeMs(st.workTargetReachedAt) > 0))
                st.workTargetReachedAt = from + Math.max(0, Math.min(WORK_TARGET_MS - before, step));
        }
    }
    st.lastAccrueAt = t;
    st.effects = [];
    return decorate(st);
}

// The Work target has been reached in the current Work Day (SPEC-007, SPEC-008): the
// Work Day's total is at least 8 h. A total of an earlier Work Day never counts.
function workTargetReached(state, now) {
    return state.workDay === workDayKey(now) && nonNegativeMs(state.workedMs) >= WORK_TARGET_MS;
}

// The current Work Day's Work Minutes for the popup and the state file: 0 on any other
// Work Day, so a snapshot from yesterday reads zero before any accrual.
function workInfo(state, now) {
    var today = state.workDay === workDayKey(now);
    return {
        workedMs: today ? nonNegativeMs(state.workedMs) : 0,
        targetMs: WORK_TARGET_MS,
        reached: today && nonNegativeMs(state.workTargetReachedAt) > 0
    };
}

// "h:mm" of a duration in ms, whole minutes floored: 312.5 min → "5:12".
function formatHm(ms) {
    var n = Number(ms);
    var totalMin = (isFinite(n) && n > 0) ? Math.floor(n / MIN) : 0;
    return Math.floor(totalMin / 60) + ":" + pad2(totalMin % 60);
}

// The state-file JSON (SPEC-007 Part B, SPEC-008): {"dayKey","workedMinutes","updatedAt"}.
// dayKey is the Work Day key (workDayKey): the date the Work Day started on.
// with workedMinutes = workedMs / 60000 rounded to 2 decimals. Returns "" unless
// every value is valid. The strict pattern below is the last gate: only digits,
// '.', the date and the fixed keys can ever reach the shell.
var WORK_STATE_JSON_RE = /^\{"dayKey":"\d{4}-\d{2}-\d{2}","workedMinutes":\d+(\.\d+)?,"updatedAt":\d+\}$/;
function workStateJson(day, workedMs, now) {
    var ms = Number(workedMs);
    var at = Number(now);
    if (typeof day !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(day))
        return "";
    if (!isFinite(ms) || ms < 0 || !isFinite(at) || at < 0)
        return "";
    var minutes = Math.round(ms / 600) / 100;
    var json = '{"dayKey":"' + day + '","workedMinutes":' + minutes
        + ',"updatedAt":' + Math.floor(at) + '}';
    return WORK_STATE_JSON_RE.test(json) ? json : "";
}

// End-of-day stop (SPEC-005, judged by SPEC-007 Part D; it stops at once under SPEC-009):
// the phase running when the Work target is reached is the day's last. True when the
// target instant lies inside the phase: phaseStartedAt <= workTargetReachedAt <= at,
// where `at` is the phase's expiry, the tick's now when it stops early, or "now" for a
// manual end. A missing, non-finite or non-positive instant is unknown → false, so a
// legacy snapshot keeps the old behavior.
function crossedEndOfDay(state, at) {
    var since = nonNegativeMs(state.phaseStartedAt);
    var reached = nonNegativeMs(state.workTargetReachedAt);
    if (since <= 0 || reached <= 0)
        return false;
    return reached >= since && reached <= at;
}

// Common idle landing of the end-of-day stop and the rest day: nothing timing, nothing pending,
// no pause. The Cycle restarts (completedBlocks 0) so the next day begins with
// a fresh cycle. The Desk Clock is untouched here.
function endOfDay(state, effects) {
    var st = Object.assign({}, state);
    st.phase = "idle";
    st.deadline = 0;
    st.phaseStartedAt = 0;
    st.completedBlocks = 0;
    st.pendingBreak = false;
    st.continueEnabled = false;
    st.largeBreak = false;
    st.paused = false;
    st.pausedRemainingMs = 0;
    st.effects = effects;
    return decorate(st);
}

// The Work Block in which the target was reached stopped: no Break starts; the chime marks its end.
function endOfDayFromWork(state) {
    return endOfDay(state, [{ type: "chime" }, { type: "notifyEndOfDay" }]);
}

// The Break that ended the day finished: skip the wait (and its Continue
// button) and take the overlay down.
function endOfDayFromBreak(state) {
    return endOfDay(state, [{ type: "hideOverlay" }, { type: "notifyEndOfDay" }]);
}

function enterWait(state) {
    var st = Object.assign({}, state);
    st.phase = "wait";
    st.phaseStartedAt = 0;
    st.deadline = 0;
    st.continueEnabled = true;
    st.paused = false;
    st.pausedRemainingMs = 0;
    st.effects = [];
    return decorate(st);
}

function withEffects(state, effects) {
    var st = Object.assign({}, state);
    st.effects = effects;
    return decorate(st);
}

// "Disable for now" (meeting mode): suspend the Pomodoro — no deadline, no pause,
// no break. The Desk Clock is not touched (it runs while Disabled).
function disable(state) {
    var st = Object.assign({}, state);
    st.phase = "disabled";
    st.deadline = 0;
    st.pendingBreak = false;
    st.continueEnabled = false;
    st.largeBreak = false;
    st.phaseStartedAt = 0;
    st.paused = false;
    st.pausedRemainingMs = 0;
    st.autoStartArmed = false;
    return decorate(st);
}

// Resume working through a break: extend the deadline, un-count the aborted break
// (when coming from break; already-un-counted when extending an active delay).
function delayWork(state, now, extensionMs) {
    var st = Object.assign({}, state);
    st.phase = "work";
    // A paused block has no live deadline: the extension joins the frozen
    // remaining time and waits with it for the unlock (SPEC-003).
    st.deadline = st.paused === true ? 0 : now + extensionMs;
    if (st.paused === true)
        st.pausedRemainingMs = Math.max(0, st.pausedRemainingMs) + extensionMs;
    st.pendingBreak = true;
    // A phase in which the Work target was reached keeps its start, so the delayed
    // work still ends the day (SPEC-005/007); otherwise it starts now.
    st.phaseStartedAt = crossedEndOfDay(state, now) ? state.phaseStartedAt : now;
    st.completedBlocks = state.phase === "break"
        ? state.completedBlocks - 1   // the break never happened
        : state.completedBlocks;
    st.continueEnabled = false;
    st.effects = [];
    return decorate(st);
}

function enterBreak(state, atInstant) {
    // Normalize defensively: presets can arrive raw from restored snapshots.
    var src = normalizePreset(state.preset);
    // The Cycle counts per Work Day (SPEC-006 Part A, SPEC-008): a Break in a new Work
    // Day (from 06:00) starts the count from zero, so it is Break 1 and never Large.
    var day = workDayKey(atInstant);
    var counted = state.cycleDay === day ? state.completedBlocks : 0;
    var breakNo = counted + 1;
    var isLarge = breakNo % saneCycleLength(state.cycleLength) === 0;
    var breakMin = isLarge
        ? (src.largeBreakMin !== undefined && src.largeBreakMin !== null
            ? src.largeBreakMin
            : largeBreakMinutes(src.breakMin))
        : src.breakMin;
    var effects = [
        { type: "showOverlay" },
        { type: "pauseMedia" },
        { type: "chime" }
    ];
    var st = Object.assign({}, state);
    st.phase = "break";
    st.deadline = atInstant + breakMin * MIN;
    st.phaseStartedAt = atInstant;
    st.completedBlocks = breakNo;
    st.cycleDay = day;
    st.largeBreak = isLarge;
    st.continueEnabled = false;
    st.paused = false;
    st.pausedRemainingMs = 0;
    st.effects = effects;
    return decorate(st);
}

function enterWork(state, preset, now, effects) {
    var st = Object.assign({}, state);
    st.phase = "work";
    st.preset = normalizePreset(preset); // store sane values for later breaks/continues
    st.deadline = now + st.preset.workMin * MIN;
    st.phaseStartedAt = now;
    st.pendingBreak = false;
    st.largeBreak = false;
    st.continueEnabled = false;
    // A new Work Block ends any pause and consumes the Presence window.
    st.paused = false;
    st.pausedRemainingMs = 0;
    st.presenceSince = 0;
    st.effects = effects;
    return decorate(st);
}
