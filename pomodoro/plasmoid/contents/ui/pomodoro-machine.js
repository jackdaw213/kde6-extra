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

// Working hours (SPEC-004): the fixed daily span during which Auto-start may
// fire — 9:00 to 17:00 local time, every day, as minutes-of-day bounds.
var WORKING_HOURS_START_MIN = 9 * 60;  // 540 — 9:00 local, inclusive
var WORKING_HOURS_END_MIN = 17 * 60;   // 1020 — 17:00 local, exclusive

// End-of-day stop (SPEC-005): a phase that crosses the local 17:00 instant
// (WORKING_HOURS_END_MIN) is the day's last — when it ends the machine goes to
// idle instead of starting the next phase.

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

// Local calendar date key "YYYY-MM-DD" of an epoch-ms instant (SPEC-006 Part A).
function pad2(n) {
    return (n < 10 ? "0" : "") + n;
}

function dayKey(ms) {
    var d = new Date(ms);
    return d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate());
}

// The Cycle as the popup shows it (SPEC-006 Part A). blockNo is the Work Block
// that is running or runs next today: today's effective completed count + 1,
// where the count is 0 when cycleDay is not today. During a Break it is the
// block that just finished (today's completedBlocks). largeNext: the Break
// after blockNo is Large.
function cycleInfo(state, now) {
    var done = Number(state.completedBlocks);
    var today = (state.cycleDay === dayKey(now) && isFinite(done) && done > 0)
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
        // Local date key ("YYYY-MM-DD") of the last counted Break; "" = unknown.
        // A Break on another day restarts the Cycle count (SPEC-006 Part A).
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
        // A block that already crossed 17:00 ends the day when the user ends
        // it, exactly as if it had expired (SPEC-005).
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

// True when the epoch-ms instant lies inside Working hours (SPEC-004), judged
// on the local wall clock of that instant: [9:00, 17:00). No host dependency
// beyond the standard date API; no config field — the hours are constants.
function inWorkingHours(now) {
    var d = new Date(now);
    var minutesOfDay = d.getHours() * 60 + d.getMinutes();
    return minutesOfDay >= WORKING_HOURS_START_MIN && minutesOfDay < WORKING_HOURS_END_MIN;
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
    // Working hours (SPEC-004): Auto-start fires only inside 9:00-17:00 local.
    // A rejected tick leaves the Presence window open — presence accrued
    // outside hours keeps counting, and a block started in-hours is never
    // clipped by the hours' end.
    if (!inWorkingHours(now))
        return state;
    var preset = normalizePreset(state.defaultPreset || DEFAULT_PRESET);
    var effects = [{ type: "notifyAutoStart",
                     preset: derivedLabel(preset.workMin, preset.breakMin) }];
    return enterWork(state, preset, now, effects);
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
        // The resumed block is a fresh phase for the end-of-day rule (SPEC-005):
        // only what runs from the resume instant can cross 17:00.
        st.phaseStartedAt = now;
        st.deadline = now + Math.max(0, st.pausedRemainingMs);
        st.pausedRemainingMs = 0;
    }
    return decorate(st);
}

function tick(state, now) {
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
        if (st.phase === "work" && now >= st.deadline) {
            var end = st.deadline;
            var before = deskSync(withEffects(st, []), end);
            // End-of-day stop (SPEC-005): the block that crossed 17:00 ends the
            // day — no Break starts, the machine goes idle.
            var afterWork = crossedEndOfDay(before, end)
                ? endOfDayFromWork(before)
                : enterBreak(before, end);
            st = deskSync(afterWork, end);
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

// First local 17:00 (WORKING_HOURS_END_MIN) strictly after the epoch-ms instant.
function nextEndOfDay(after) {
    var d = new Date(after);
    var h = Math.floor(WORKING_HOURS_END_MIN / 60);
    var m = WORKING_HOURS_END_MIN % 60;
    var e = new Date(d.getFullYear(), d.getMonth(), d.getDate(), h, m, 0, 0).getTime();
    if (e <= after)
        e = new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1, h, m, 0, 0).getTime();
    return e;
}

// A genuine phase never outlasts this; a start further back is corrupt state.
var PHASE_START_MAX_AGE_MS = 48 * 60 * MIN;

// True when the current phase began before a local 17:00 that is at or before
// the instant `at` (its expiry, or "now" for a manual end). Only a phase that
// CROSSES 17:00 qualifies: a phase begun after 17:00 reaches the next day's
// 17:00 only if it runs past it. A start that is not a finite positive number,
// lies after `at`, or is more than 48 h before it is unknown/corrupt → false.
function crossedEndOfDay(state, at) {
    var since = state.phaseStartedAt;
    if (typeof since !== "number" || !isFinite(since) || since <= 0)
        return false;
    if (since > at || at - since > PHASE_START_MAX_AGE_MS)
        return false;
    return nextEndOfDay(since) <= at;
}

// Common idle landing of the end-of-day stop: nothing timing, nothing pending,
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

// The Work Block that crossed 17:00 ended: no Break starts; the chime marks the block's end.
function endOfDayFromWork(state) {
    return endOfDay(state, [{ type: "chime" }, { type: "notifyEndOfDay" }]);
}

// The Break that crossed 17:00 finished: skip the wait (and its Continue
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
    // A phase already past 17:00 keeps its start, so the delayed work still
    // counts as having crossed the day's end (SPEC-005); otherwise it starts now.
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
    // The Cycle counts per local calendar day (SPEC-006 Part A): a Break on a
    // new day starts the count from zero, so it is Break 1 and never Large.
    var day = dayKey(atInstant);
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
