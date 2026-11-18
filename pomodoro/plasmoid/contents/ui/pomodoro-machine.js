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

// Forced breaks (SPEC-006): there is no Skip. A Large Break may be delayed at
// most this many times; a normal Break may be delayed without limit.
var LARGE_BREAK_DELAY_LIMIT = 3;

var DESK_MINUTES_DEFAULT = 30; // Desk Reminder interval when the host supplies garbage
var AUTO_START_MINUTES_DEFAULT = 5; // Presence window when the host supplies garbage

// Working hours (SPEC-004): the fixed daily span during which Auto-start may
// fire — 9:00 to 17:00 local time, every day, as minutes-of-day bounds.
var WORKING_HOURS_START_MIN = 9 * 60;  // 540 — 9:00 local, inclusive
var WORKING_HOURS_END_MIN = 17 * 60;   // 1020 — 17:00 local, exclusive

// End-of-day stop (SPEC-005): a phase that crosses the local 17:00 instant
// (WORKING_HOURS_END_MIN) is the day's last — when it ends the machine goes to
// idle instead of starting the next phase.

// Canonical Built-in presets — always occupy slots 0-2 of the six-slot preset
// storage (SPEC-002); a lost or garbled slot is re-seeded from here.
var BUILTIN_SLOTS = [
    { label: "50/10", workMin: 50, breakMin: 10 },
    { label: "25/5", workMin: 25, breakMin: 5 },
    { label: "45/15", workMin: 45, breakMin: 15 }
];

// Hostile-value guards: config JSON is user-editable and presets arrive from
// both the editor and (raw) from restored snapshots. A garbage minute value
// must degrade to a safe fallback, never to a hung timer or a skipped rest.
function saneMinutes(v, fallback) {
    var n = Math.round(Number(v));
    return (isFinite(n) && n > 0) ? n : fallback;
}

// UI naming contract: a preset's label IS its minutes ("W/B") — there is no
// custom name field anywhere. Built-ins keep their canonical labels; user
// presets are always relabeled through this, so the grid/star picker/rows all
// show the same minutes-derived identity with zero extra UI work.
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

// Delays used so far in the current Large Break, as a trustworthy integer in
// 0..LARGE_BREAK_DELAY_LIMIT. Anything that is not a non-negative integer
// number (missing in a pre-SPEC-006 snapshot, hand-edited, NaN, a string) is 0;
// an oversized value clamps to the limit so a corrupt snapshot can never grant
// extra delays. Public: main.qml restores the snapshot through it.
function saneLargeDelaysUsed(v) {
    if (typeof v !== "number" || !Number.isInteger(v) || v <= 0)
        return 0;
    return Math.min(v, LARGE_BREAK_DELAY_LIMIT);
}

// True when p is a preset object worth keeping: a real label and sane minutes.
function isSanePreset(p) {
    return !!(p && typeof p === "object"
        && typeof p.label === "string" && p.label.length > 0
        && saneMinutes(p.workMin, 0) > 0
        && saneMinutes(p.breakMin, 0) > 0);
}

// Slot index of the canonical Built-in equal to p, or -1. Equality is exact on
// label and minutes: a renamed or re-tuned entry is a user preset, not the built-in.
// Public: the card's editor reuses this to refuse writes that locked storage
// would silently drop.
function builtinIndex(p) {
    for (var i = 0; i < BUILTIN_SLOTS.length; i++) {
        var b = BUILTIN_SLOTS[i];
        if (p.label === b.label
            && saneMinutes(p.workMin, 0) === b.workMin
            && saneMinutes(p.breakMin, 0) === b.breakMin)
            return i;
    }
    return -1;
}

// Normalizes the stored presets into the fixed six-slot shape (SPEC-002):
// slots 0-2 are always the seeded Built-ins (re-seeded when a hand-edited or
// legacy config lost them), slots 3-5 are user presets or null when empty.
// Accepts a JSON string (config form) or an array. User presets are compacted
// into slots 3-5 in document order (card-written JSON is already contiguous,
// so that form is a fixed point); pre-SPEC-002 arrays could hold user presets
// in slots 0-2 (deleting a built-in shifted customs up) — those survive by the
// same compaction, capped at three, extras dropped, since the grid never grows.
// User-slot labels are FORCED to derivedLabel(workMin, breakMin) on every read:
// legacy hand-named entries ("custom", "Deep Work", …) migrate to the derived
// form, which is the preset's only identity under the no-name-field contract.
// (The exact-Built-in drop runs BEFORE the relabel, so a stored entry that
// matches a Built-in lock-seed canonically and is never duplicated.)
function normalizePresetSlots(raw) {
    var arr = null;
    try {
        var v = typeof raw === "string" ? JSON.parse(raw || "null") : raw;
        if (Array.isArray(v))
            arr = v;
    } catch (e) {
        arr = null;
    }
    var users = [];
    if (arr) {
        arr.forEach(function (p) {
            if (!isSanePreset(p))
                return;
            // Exact built-in matches are locked storage: they re-seed canonically
            // and are never duplicated into the user slots.
            if (builtinIndex(p) >= 0)
                return;
            if (users.length < 3)
                users.push(Object.assign({}, p, { label: derivedLabel(p.workMin, p.breakMin) }));
        });
    }
    var out = [];
    for (var b = 0; b < 3; b++)
        out.push(Object.assign({}, BUILTIN_SLOTS[b]));
    for (var u = 0; u < 3; u++)
        out.push(users[u] || null);
    return out;
}

function initialState() {
    return decorate({
        phase: "idle",
        deadline: 0,
        preset: null,
        completedBlocks: 0,   // counts Work Blocks whose break actually started
        cycleLength: CYCLE_LENGTH_DEFAULT,
        pendingBreak: false,  // true while working through a delayed break
        // Delays spent on the current Large Break (SPEC-006). Survives the delayed
        // work and the re-entered break; reset when the Large Break completes or
        // a fresh Work Block / disable / end-of-day stop begins.
        largeDelaysUsed: 0,
        // Epoch ms the current Work/Break phase began (SPEC-005); 0 = unknown
        // (idle/wait/disabled, or a legacy snapshot) — the end-of-day rule is off.
        phaseStartedAt: 0,
        continueEnabled: false,
        largeBreak: false,
        // Desk Reminder (SPEC-002): independent auxiliary countdown. Host-supplied
        // config rides the state like cycleLength; deskDeadline is epoch ms with
        // 0 = not armed, deskDue = the prompt is up awaiting acknowledgement.
        deskDeadline: 0,
        deskDue: false,
        deskEnabled: false,
        deskMinutes: DESK_MINUTES_DEFAULT,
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
        deskPausedRemainingMs: 0,
        effects: []
    });
}

// True when the Break this state is in, or is delaying toward, is a Large Break.
function breakIsLarge(st) {
    if (st.phase === "break")
        return st.largeBreak === true;
    if (st.phase === "work" && st.pendingBreak === true)
        // delayWork un-counted the aborted break, so the due break is the next one.
        return (st.completedBlocks + 1) % saneCycleLength(st.cycleLength) === 0;
    return false;
}

// The delay rule (SPEC-006), computed from the raw fields so a state that was
// edited or restored without decorate() is still judged correctly:
//   delayable  a delay press means something (a Break, or work toward a due one)
//   limited    the break being delayed is a Large Break (capped)
//   left       delays remaining before the cap
//   can        delayBreak would be accepted (ignoring a lock pause)
function delayRule(st) {
    var delayable = st.phase === "break" || (st.phase === "work" && st.pendingBreak === true);
    var limited = delayable && breakIsLarge(st);
    var left = LARGE_BREAK_DELAY_LIMIT - saneLargeDelaysUsed(st.largeDelaysUsed);
    return { limited: limited, left: left, can: delayable && (!limited || left > 0) };
}

// Derived flags the UI binds to and never re-implements:
//   delayLimited  the break being delayed is a Large Break
//   delaysLeft    remaining delays for a Large Break, null when uncapped/n.a.
//   canDelay      delayBreak would be accepted
function decorate(st) {
    st.remainingMs = function (now) { return Math.max(0, this.deadline - now); };
    var rule = delayRule(st);
    st.delayLimited = rule.limited;
    st.delaysLeft = rule.limited ? rule.left : null;
    st.canDelay = rule.can;
    return st;
}

function handle(state, intent, now) {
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
        // SPEC-006: breaks are forced. Skip no longer exists; a stale caller
        // gets the state back unchanged in every phase.
        return state;
    case "delayBreak":
        // The Large Break cap is part of the machine, not the UI (SPEC-006).
        if (!delayRule(state).can)
            return state;
        if (state.phase === "break")
            return withEffects(delayWork(state, now, 5 * MIN), [{ type: "hideOverlay" }]);
        return withEffects(delayWork(state, now, 5 * MIN), []); // extend again; no rollback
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
        // "Done — I switched": dismiss the Desk Overlay and start a fresh posture
        // interval — but only while work keeps running; otherwise nothing to arm.
        if (state.deskDue !== true)
            return state;
        var acked = Object.assign({}, state);
        acked.deskDue = false;
        acked.deskDeadline = (acked.phase === "work" && acked.deskEnabled === true)
            ? now + saneMinutes(acked.deskMinutes, DESK_MINUTES_DEFAULT) * MIN
            : 0;
        return withEffects(acked, [{ type: "hideOverlay" }]);
    case "disable":
        if (state.phase === "disabled")
            return state;
        // hideOverlay for any overlay that could be up: break/wait content, or
        // defensively the desk prompt (unreachable via the fullscreen UI, but the
        // machine must not assume the UI).
        var hid = (state.phase === "break" || state.phase === "wait" || state.deskDue)
            ? [{ type: "hideOverlay" }] : [];
        return withEffects(disable(state), hid);
    case "enable":
        if (state.phase !== "disabled")
            return state;
        // SPEC-002: the Default Preset is chosen in the card (any of the six
        // slots); the host resolves the config index and supplies the preset —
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
// and desk times are frozen and both deadlines stop (SPEC-003 / ADR-0003).
// A Break keeps its wall-clock deadline; the wait has none to keep.
function screenLocked(state, now) {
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
        // A due desk prompt has already stopped its countdown; keep the prompt
        // and freeze nothing for it. A deadline reached at the lock instant but
        // not yet observed by a tick freezes as 1 ms, so the prompt still fires
        // on the first resume tick instead of becoming a fresh full interval.
        st.deskPausedRemainingMs = (st.deskDue === true || st.deskEnabled !== true || !st.deskDeadline)
            ? 0
            : Math.max(1, st.deskDeadline - now);
        st.deadline = 0;
        st.deskDeadline = 0;
    }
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
    var effects = [];
    // Defensive: a restored idle state can still carry a due desk prompt.
    if (state.deskDue === true)
        effects.push({ type: "hideOverlay" });
    effects.push({ type: "notifyAutoStart",
                   preset: derivedLabel(preset.workMin, preset.breakMin) });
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
// frozen remaining times. Repeated observations are identity no-ops (a monitor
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
        var deskRemaining = (st.deskPausedRemainingMs > 0)
            ? st.deskPausedRemainingMs
            : saneMinutes(st.deskMinutes, DESK_MINUTES_DEFAULT) * MIN;
        st.paused = false;
        // The resumed block is a fresh phase for the end-of-day rule (SPEC-005):
        // only what runs from the resume instant can cross 17:00.
        st.phaseStartedAt = now;
        st.deadline = now + Math.max(0, st.pausedRemainingMs);
        // A restored due prompt stays due; otherwise the desk countdown resumes
        // from its frozen time (or a full interval when none was frozen).
        st.deskDeadline = (st.deskDue === true || st.deskEnabled !== true)
            ? 0
            : now + deskRemaining;
        st.pausedRemainingMs = 0;
        st.deskPausedRemainingMs = 0;
    }
    return decorate(st);
}

function tick(state, now) {
    // Cascade: one tick may cross several phase boundaries (e.g. everything
    // expired while the session was away). Anchors stay at the original
    // expiry instants; effects accumulate across the crossed boundaries.
    var st = state;
    var acc = [];
    for (var guard = 0; guard < 10; guard++) {
        if (st.phase === "disabled" || st.phase === "idle") break;
        // A Paused Work Block has no active deadline; it must never expire or
        // step the desk countdown behind the lock screen (SPEC-003).
        if (st.phase === "work" && st.paused === true) break;
        if (st.phase === "work" && now >= st.deadline) {
            // End-of-day stop (SPEC-005): the block that crossed 17:00 ends the
            // day — no Break starts, the machine goes idle.
            st = crossedEndOfDay(st, st.deadline)
                ? endOfDayFromWork(st)
                : enterBreak(st, st.deadline); // anchored at the expiry instant
            acc = acc.concat(st.effects);
            continue;
        }
        if (st.phase === "break" && now >= st.deadline) {
            st = crossedEndOfDay(st, st.deadline) ? endOfDayFromBreak(st) : enterWait(st);
            acc = acc.concat(st.effects);
            continue;
        }
        if (st.phase === "work") {
            var desky = deskStep(st, now);
            if (desky !== st) {
                st = desky;
                acc = acc.concat(st.effects);
                continue;
            }
        }
        break;
    }
    return withEffects(st, acc);
}

// One Desk Reminder step while a Work Block is timing (spec: counts only during
// work, ticks like the work deadline). Arms lazily when the host enables it
// mid-block or a legacy snapshot carries no desk deadline; fires exactly once
// into the desk-due state; clears itself when the toggle is off.
function deskStep(state, now) {
    if (state.deskEnabled !== true) {
        if (!state.deskDeadline && !state.deskDue)
            return state;
        var off = Object.assign({}, state);
        off.deskDeadline = 0;
        off.deskDue = false;
        return decorate(off);
    }
    if (state.deskDue === true)
        return state;
    var dm = saneMinutes(state.deskMinutes, DESK_MINUTES_DEFAULT);
    if (!state.deskDeadline) {
        var armed = Object.assign({}, state);
        armed.deskDeadline = now + dm * MIN;  // full interval from now
        return decorate(armed);
    }
    if (now >= state.deskDeadline) {
        var due = Object.assign({}, state);
        due.deskDue = true;
        due.deskDeadline = 0;  // countdown stops; the prompt persists until ack/supersede
        return withEffects(due, [{ type: "showDeskOverlay" }, { type: "chime" }]);
    }
    return state;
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
// no desk countdown or prompt, no pause. The Cycle restarts (completedBlocks 0)
// so the next day begins with a fresh cycle.
function endOfDay(state, effects) {
    var st = Object.assign({}, state);
    st.phase = "idle";
    st.deadline = 0;
    st.phaseStartedAt = 0;
    st.completedBlocks = 0;
    st.pendingBreak = false;
    st.largeDelaysUsed = 0;
    st.continueEnabled = false;
    st.largeBreak = false;
    st.deskDeadline = 0;
    st.deskDue = false;
    st.paused = false;
    st.pausedRemainingMs = 0;
    st.deskPausedRemainingMs = 0;
    st.effects = effects;
    return decorate(st);
}

// The Work Block that crossed 17:00 ended: no Break starts. A due Desk Overlay is dismissed; the chime marks the block's end.
function endOfDayFromWork(state) {
    var effects = [];
    if (state.deskDue === true)
        effects.push({ type: "hideOverlay" });
    effects.push({ type: "chime" });
    effects.push({ type: "notifyEndOfDay" });
    return endOfDay(state, effects);
}

// The Break that crossed 17:00 finished: skip the wait (and its Continue
// button) and take the overlay down.
function endOfDayFromBreak(state) {
    return endOfDay(state, [{ type: "hideOverlay" }, { type: "notifyEndOfDay" }]);
}

function enterWait(state) {
    var st = Object.assign({}, state);
    st.phase = "wait";
    st.largeDelaysUsed = 0;   // the Large Break really completed (SPEC-006)
    st.phaseStartedAt = 0;
    st.deadline = 0;
    st.continueEnabled = true;
    st.paused = false;
    st.pausedRemainingMs = 0;
    st.deskPausedRemainingMs = 0;
    st.effects = [];
    return decorate(st);
}

function withEffects(state, effects) {
    var st = Object.assign({}, state);
    st.effects = effects;
    return decorate(st);
}

// "Disable for now" (meeting mode): suspend everything — no deadline, no desk
// countdown, no desk prompt.
function disable(state) {
    var st = Object.assign({}, state);
    st.phase = "disabled";
    st.deadline = 0;
    st.pendingBreak = false;
    st.largeDelaysUsed = 0;
    st.continueEnabled = false;
    st.largeBreak = false;
    st.phaseStartedAt = 0;
    st.deskDeadline = 0;
    st.deskDue = false;
    st.paused = false;
    st.pausedRemainingMs = 0;
    st.deskPausedRemainingMs = 0;
    st.autoStartArmed = false;
    return decorate(st);
}

var DEFAULT_PRESET = BUILTIN_SLOTS[0];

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
    // A delay of a Large Break spends one of its allowance (both paths).
    if (breakIsLarge(state))
        st.largeDelaysUsed = saneLargeDelaysUsed(state.largeDelaysUsed) + 1;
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
    var breakNo = state.completedBlocks + 1;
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
    st.largeBreak = isLarge;
    st.continueEnabled = false;
    // A due Break unconditionally outranks a pending Desk Overlay (spec): the
    // prompt is superseded and the countdown restarts with the next work phase.
    st.deskDue = false;
    st.deskDeadline = 0;
    st.paused = false;
    st.pausedRemainingMs = 0;
    st.deskPausedRemainingMs = 0;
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
    st.largeDelaysUsed = 0;   // every enterWork is a fresh Work Block (SPEC-006)
    st.largeBreak = false;
    st.continueEnabled = false;
    // Every fresh Work Block starts a new posture interval (only when the Desk
    // Reminder is on; otherwise no countdown may exist at all).
    st.deskDue = false;
    st.deskDeadline = st.deskEnabled === true
        ? now + saneMinutes(st.deskMinutes, DESK_MINUTES_DEFAULT) * MIN
        : 0;
    // A new Work Block ends any pause and consumes the Presence window.
    st.paused = false;
    st.pausedRemainingMs = 0;
    st.deskPausedRemainingMs = 0;
    st.presenceSince = 0;
    st.effects = effects;
    return decorate(st);
}
