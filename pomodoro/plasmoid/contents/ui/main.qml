/*
 * Pomodoro plasmoid — Plasma 6 root component.
 *
 * The controller below owns the machine state (plasmoid/contents/ui/pomodoro-machine.js),
 * executes the machine's emitted effects (media pause, chime, notifications) and
 * persists a state snapshot on every change. The overlay window is derived from the
 * state (syncOverlay). All UI (compact + popup + overlay) binds to this controller.
 */
// Bound: the compact/full representation components below reference ids from this
// file (the controller); Qt 6 requires this pragma for that to be statically legal.
pragma ComponentBehavior: Bound

import QtQuick
import org.kde.plasma.plasmoid

import "pomodoro-machine.js" as Machine

PlasmoidItem {
    id: root

    compactRepresentation: CompactRepresentation { ctrl: controller }
    fullRepresentation: FullRepresentation {
        ctrl: controller
        presetsJson: root.cfgWorkPresets
        defaultPreset: root.defaultPresetIndex
        deskEnabled: root.cfgDeskReminderEnabled
        deskSitMinutes: root.cfgDeskSitMinutes
        deskStandMinutes: root.cfgDeskStandMinutes
        autoStartEnabled: root.cfgAutoStartEnabled
        autoStartMinutes: root.cfgAutoStartMinutes
        lockSourceAvailable: root.lockSourceAvailable
        workApps: root.cfgWorkApps
        focusAvailable: root.focusAvailable
        // Card writes persist straight into the kcfg database; the cfg* bindings
        // echo them back so the row re-renders from the stored truth.
        // qmllint disable missing-property
        onPresetsWritten: (json) => Plasmoid.configuration.workPresets = json
        onDefaultPresetWritten: (presetIndex) => Plasmoid.configuration.defaultWorkPreset = presetIndex
        onDeskEnabledWritten: (enabled) => Plasmoid.configuration.deskReminderEnabled = enabled
        onDeskSitMinutesWritten: (minutes) => Plasmoid.configuration.deskSitMinutes = minutes
        onDeskStandMinutesWritten: (minutes) => Plasmoid.configuration.deskStandMinutes = minutes
        onAutoStartEnabledWritten: (enabled) => Plasmoid.configuration.autoStartEnabled = enabled
        onAutoStartMinutesWritten: (minutes) => Plasmoid.configuration.autoStartMinutes = minutes
        onWorkAppsWritten: (apps) => Plasmoid.configuration.workApps = apps
        // qmllint enable missing-property
    }

    // ------------------------------------------------------------------ controller

    QtObject {
        id: controller

        property var state: Machine.initialState()
        property bool loaded: false
        // Work Minutes host bookkeeping (SPEC-007): when the snapshot and the state file
        // were last written for them, whether the total changed since, and a startup write.
        property double workFlushedAt: 0
        property bool workDirty: false
        property bool workWritePending: false
        // The clock the Desk Clock and Cycle bindings read. Refreshed on every tick
        // and intent, so the popup text follows the machine's instant.
        property double now: Date.now()

        property bool running: controller.state.phase === "work" || controller.state.phase === "break"
        property string phase: controller.state.phase
        property bool continueEnabled: controller.state.phase === "wait" && controller.state.continueEnabled === true
        property bool largeBreak: controller.state.largeBreak === true
        property bool pendingBreak: controller.state.pendingBreak === true
        property var preset: controller.state.preset
        // Desk Clock prompt (SPEC-006): the overlay shows it while due. Break and
        // wait content take the window first; a prompt already due when a break began
        // stays due and returns after it.
        property bool deskDue: controller.state.deskDue === true
        // The posture the operator is in now; the prompt asks for the other one.
        readonly property string deskPosture: controller.state.deskPosture === "stand" ? "stand" : "sit"
        // A Paused Work Block has frozen remaining time; its end-work controls
        // stay disabled until an unlock resumes it (SPEC-003).
        property bool paused: controller.state.paused === true

        // Remaining time of the active phase ("" when there is nothing to count down).
        readonly property string remainingText: {
            if (!controller.loaded || (controller.state.phase !== "work" && controller.state.phase !== "break"))
                return "";
            // A Paused Work Block has no active deadline: show the frozen time
            // so it reads as paused, never as expired (SPEC-003).
            if (controller.state.phase === "work" && controller.state.paused === true)
                return controller.formatMs(controller.state.pausedRemainingMs);
            return controller.formatMs(controller.state.remainingMs(Date.now()));
        }

        // The Desk Clock as the machine reports it (SPEC-006 Part B).
        readonly property var deskInfo: Machine.deskInfo(controller.state, controller.now)

        // The Desk Clock line for the popup ("" while the clock is off).
        readonly property string deskText: {
            // qmllint disable unqualified
            var d = controller.deskInfo;
            if (!controller.loaded || !d.enabled)
                return "";
            if (d.userPaused)
                return i18n("Desk clock paused");
            // A prompt due now is held until the break is over.
            if (controller.phase === "break" || controller.phase === "wait")
                return i18n("Desk clock waits for the break to end");
            if (d.due)
                return d.posture === "stand" ? i18n("Time to sit down") : i18n("Time to stand up");
            // Live mm:ss countdown, refreshed by the 1 s heartbeat (controller.now).
            var mins = controller.formatMs(d.remainingMs);
            return d.posture === "stand"
                ? i18n("Standing · sit in %1", mins)
                : i18n("Sitting · stand in %1", mins);
            // qmllint enable unqualified
        }

        // The Cycle caption: the block number counts within the cycle, so it reads
        // "Block 1 of 4" again after a Large Break (the machine's count keeps growing).
        readonly property string cycleText: {
            // qmllint disable unqualified
            if (!controller.loaded)
                return "";
            var c = Machine.cycleInfo(controller.state, controller.now);
            var n = c.cycleLength;
            // A Break with no counted block in this Work Day (blockNo 0) falls back to block 1.
            var pos = c.blockNo > 0 ? ((c.blockNo - 1) % n) + 1 : 1;
            if (controller.phase === "break") {
                return c.blockNo > 0
                    ? i18n("Break after block %1 of %2", pos, n)
                    : i18n("Block %1 of %2", pos, n);
            }
            // In the wait, blockNo already names the NEXT block.
            var text = i18n("Block %1 of %2", pos, n);
            if (c.largeNext && controller.phase !== "wait")
                text += i18n(" · large break next");
            return text;
            // qmllint enable unqualified
        }

        // The popup's Work Minutes line (SPEC-007 Part A), e.g. "Worked today 5:12 / 8:00".
        readonly property string workText: {
            // qmllint disable unqualified
            if (!controller.loaded)
                return "";
            var w = Machine.workInfo(controller.state, controller.now);
            return i18n("Worked today %1 / %2", Machine.formatHm(w.workedMs), Machine.formatHm(w.targetMs));
            // qmllint enable unqualified
        }

        // Work Minutes (SPEC-007 Parts A and B), run on every tick BEFORE the phase
        // machine: a Work target reached inside a block is recorded before that block's
        // expiry is judged. Accrual emits no effects.
        function accrueWork(now) {
            var before = controller.state;
            var focused = Machine.isWorkApp(root.activeAppMonitor.appId, root.workAppsList);
            var next = Machine.accrueWork(before, now, focused);
            if (next === before)
                return;
            var accruedNow = next.workedMs !== before.workedMs;
            // A Work Day change (06:00 local, SPEC-008) fires whether or not anything accrued,
            // so the first tick after 06:00 rewrites the snapshot and the file.
            var dayChanged = Machine.workDayChanged(before.workDay, now);
            var reachedNow = !(before.workTargetReachedAt > 0) && next.workTargetReachedAt > 0;
            controller.state = next;
            if (accruedNow)
                controller.workDirty = true;
            // The snapshot and the state file are written at startup, on a Work Day change, on
            // reaching the target, at most every 30 s while accruing, and once more when
            // accrual stops, so the file never trails the last Work Minute by more than that.
            if (controller.workWritePending || dayChanged || reachedNow
                    || (controller.workDirty && (!accruedNow || now - controller.workFlushedAt >= 30000)))
                controller.flushWork(now);
        }

        function flushWork(now) {
            controller.workFlushedAt = now;
            controller.workDirty = false;
            controller.workWritePending = false;
            controller.persist();
            var w = Machine.workInfo(controller.state, now);
            root.workStateWriter.writeJson(Machine.workStateJson(Machine.workDayKey(now), w.workedMs, now));
        }

        function formatMs(ms) {
            var totalSec = Math.max(0, Math.floor(ms / 1000));
            var m = Math.floor(totalSec / 60);
            var s = totalSec % 60;
            return (m < 10 ? "0" + m : m) + ":" + (s < 10 ? "0" + s : s);
        }

        // Central intent dispatch: handle → replace state → derive overlay → execute
        // effects → persist. Returns false only when the controller is not loaded
        // (the Presence monitor uses that to retry an observation instead of recording it).
        function dispatch(type, extra) {
            if (!controller.loaded)
                return false;
            var intent = extra || {};
            intent.type = type;
            var now = Date.now();
            controller.now = now;
            var next = Machine.handle(controller.state, intent, now);
            if (next === controller.state)
                return true;
            controller.state = Machine.decorate(next);
            controller.syncOverlay();
            executeEffects();
            persist();
            return true;
        }

        function tick() {
            if (!controller.loaded)
                return;
            var now = Date.now();
            controller.now = now;
            controller.accrueWork(now);
            var next = Machine.tick(controller.state, now);
            if (next === controller.state)
                return;
            // Machine.tick always returns a fresh clone; only boundaries are meaningful.
            var changed = next.phase !== controller.state.phase
                || next.deadline !== controller.state.deadline
                || next.completedBlocks !== controller.state.completedBlocks
                || next.pendingBreak !== controller.state.pendingBreak
                || next.phaseStartedAt !== controller.state.phaseStartedAt
                || next.continueEnabled !== controller.state.continueEnabled
                || next.cycleDay !== controller.state.cycleDay
                || next.deskDeadline !== controller.state.deskDeadline
                || next.deskDue !== controller.state.deskDue
                || next.deskPosture !== controller.state.deskPosture
                || next.deskRemainingMs !== controller.state.deskRemainingMs
                || next.deskUserPaused !== controller.state.deskUserPaused
                || next.paused !== controller.state.paused
                || next.pausedRemainingMs !== controller.state.pausedRemainingMs
                || next.autoStartArmed !== controller.state.autoStartArmed
                || next.restDayStopKey !== controller.state.restDayStopKey;
            controller.state = Machine.decorate(next);
            // The heartbeat is the desk prompt's clock: a period that ends shows it here.
            controller.syncOverlay();
            if (changed) {
                executeEffects();
                persist();
            }
        }

        // The overlay window is derived from the state (SPEC-006 Part B): break and
        // wait content, or a due Desk Clock prompt, hold the window; nothing else does.
        function syncOverlay() {
            var s = controller.state;
            if (s.phase === "break" || s.phase === "wait" || s.deskDue === true)
                overlayWindow.open();
            else
                overlayWindow.close();
        }

        // Popup control lives on the PlasmoidItem, not on the attached object;
        // representations call these instead of touching Plasmoid directly.
        function togglePopup() {
            root.expanded = !root.expanded;
        }

        function closePopup() {
            root.expanded = false;
        }

        function executeEffects() {
            // showOverlay/hideOverlay are not executed: the window follows syncOverlay().
            var effects = controller.state.effects || [];
            for (let i = 0; i < effects.length; i++) {
                switch (effects[i].type) {
                case "pauseMedia":
                    root.mprisBridge.pauseAll();
                    break;
                case "chime":
                    root.chimeBridge.chime();
                    break;
                case "notifyAutoStart":
                    root.notifierBridge.notifyAutoStart(effects[i].preset);
                    break;
                case "notifyEndOfDay":
                    root.notifierBridge.notifyEndOfDay();
                    break;
                case "notifyRestDay":
                    root.notifierBridge.notifyRestDay();
                    break;
                }
            }
        }

        function persist() {
            root.cfgStateSnapshot = JSON.stringify({
                phase: controller.state.phase,
                deadline: controller.state.deadline,
                preset: controller.state.preset,
                completedBlocks: controller.state.completedBlocks,
                // Work Day key of the last counted Break: the Cycle restarts at 06:00 (SPEC-006, SPEC-008).
                cycleDay: controller.state.cycleDay || "",
                cycleLength: controller.state.cycleLength,
                pendingBreak: controller.state.pendingBreak,
                // End-of-day rule (SPEC-005): when the running phase began.
                phaseStartedAt: controller.state.phaseStartedAt || 0,
                largeBreak: controller.state.largeBreak === true,
                // The Desk Clock restarts as a fresh sit period on load; only the
                // operator's meeting pause survives (SPEC-006 Part B).
                deskUserPaused: controller.state.deskUserPaused === true,
                // A Paused Work Block must survive plasmashell restart/logout/
                // reboot with its frozen remaining times (ADR-0003).
                paused: controller.state.paused === true,
                pausedRemainingMs: controller.state.pausedRemainingMs || 0,
                autoStartArmed: controller.state.autoStartArmed === true,
                // Work Minutes (SPEC-007): the Work Day's total and when the Work target was reached.
                workDay: controller.state.workDay || "",
                workedMs: controller.state.workedMs || 0,
                workTargetReachedAt: controller.state.workTargetReachedAt || 0,
                // Work Day key of the rest day already handled (SPEC-009).
                restDayStopKey: controller.state.restDayStopKey || ""
            });
        }

        // UI-facing intents (called by popup and overlay).

        function startPreset(preset) {
            dispatch("startPreset", { preset: preset });
        }

        function continueBreak() {
            dispatch("continue");
        }

        function skipBreakConfirmed() {
            dispatch("skipBreakConfirmed");
        }

        function delayBreak() {
            dispatch("delayBreak");
        }

        function startBreakNow() {
            dispatch("startBreakNow");
        }

        function disable() {
            dispatch("disable");
        }

        function enable() {
            dispatch("enable");
        }

        function deskAck() {
            dispatch("deskAck");
        }

        function deskPause() {
            dispatch("deskPause");
        }

        function deskResume() {
            dispatch("deskResume");
        }

        // Presence monitor intents (raw session lock state from the host).
        // The return value tells the monitor whether the intent was applied.
        function screenLocked() {
            return dispatch("screenLocked");
        }
        function screenUnlocked() {
            return dispatch("screenUnlocked");
        }

        // Restore the persisted snapshot and settle it with one wall-clock tick:
        // a deadline crossed while away transitions immediately (overlay returns
        // mid-break, or lands in enabled-continue wait) without stretching time.
        function restore() {
            var snap = null;
            try {
                // qmllint disable missing-property
                snap = JSON.parse(Plasmoid.configuration.stateSnapshot || "null");
                // qmllint enable missing-property
            } catch (e) {
                snap = null;
            }
            var validPreset = snap && snap.preset
                && typeof snap.preset.workMin === "number" && isFinite(snap.preset.workMin)
                && typeof snap.preset.breakMin === "number" && isFinite(snap.preset.breakMin);
            var validCycle = snap && Number.isInteger(snap.cycleLength) && snap.cycleLength > 0;
            var validPhaseStart = snap && typeof snap.phaseStartedAt === "number"
                && isFinite(snap.phaseStartedAt) && snap.phaseStartedAt > 0;
            var validPausedRem = snap && typeof snap.pausedRemainingMs === "number"
                && isFinite(snap.pausedRemainingMs) && snap.pausedRemainingMs >= 0;
            // Work Minutes (SPEC-007): the Work Day's total is trusted only with a valid day.
            var validWorkDay = !!snap && typeof snap.workDay === "string"
                && /^\d{4}-\d{2}-\d{2}$/.test(snap.workDay);
            var validWorkedMs = !!snap && typeof snap.workedMs === "number"
                && isFinite(snap.workedMs) && snap.workedMs >= 0;
            var validReachedAt = !!snap && typeof snap.workTargetReachedAt === "number"
                && isFinite(snap.workTargetReachedAt) && snap.workTargetReachedAt >= 0;
            // The rest day already handled (SPEC-009): a Work Day key, or none.
            var validRestDay = !!snap && typeof snap.restDayStopKey === "string"
                && /^\d{4}-\d{2}-\d{2}$/.test(snap.restDayStopKey);
            // Pause fields only restore onto a Work Block; a work phase with no
            // active deadline is legal only while paused (ADR-0003).
            var paused = !!(snap && snap.paused === true && snap.phase === "work" && validPausedRem);
            if (snap
                && typeof snap.phase === "string"
                && typeof snap.deadline === "number" && isFinite(snap.deadline)
                && (snap.phase !== "work" || snap.deadline > 0 || paused)
                && ((snap.phase === "idle" || snap.phase === "disabled") || validPreset)) {
                controller.state = Machine.decorate({
                    phase: snap.phase,
                    deadline: paused ? 0 : (snap.deadline || 0),
                    preset: validPreset ? snap.preset : null,
                    completedBlocks: snap.completedBlocks || 0,
                    cycleDay: typeof snap.cycleDay === "string" ? snap.cycleDay : "",
                    cycleLength: validCycle ? snap.cycleLength : (root.cfgCycleLength || Machine.CYCLE_LENGTH_DEFAULT),
                    pendingBreak: snap.pendingBreak === true,
                    // Legacy snapshots carry none: 0 = unknown, rule off (SPEC-005).
                    phaseStartedAt: validPhaseStart ? snap.phaseStartedAt : 0,
                    continueEnabled: snap.phase === "wait",
                    largeBreak: snap.largeBreak === true,
                    // Desk Clock: a fresh sit period; config rides the state; the
                    // meeting pause is the one desk fact that survives a restart.
                    deskEnabled: root.cfgDeskReminderEnabled,
                    deskSitMinutes: root.cfgDeskSitMinutes,
                    deskStandMinutes: root.cfgDeskStandMinutes,
                    deskPosture: "sit",
                    deskDeadline: 0,
                    deskRemainingMs: 0,
                    deskDue: false,
                    deskUserPaused: snap.deskUserPaused === true,
                    defaultPreset: root.defaultPresetObj,
                    // Config is rebuilt every snapshot; Presence/lock never persist.
                    autoStartEnabled: root.cfgAutoStartEnabled,
                    autoStartMinutes: root.cfgAutoStartMinutes,
                    autoStartArmed: snap.autoStartArmed === true,
                    presenceSince: 0,
                    locked: false,
                    paused: paused,
                    pausedRemainingMs: paused ? snap.pausedRemainingMs : 0,
                    // Work Minutes (SPEC-007): restored with a valid day. lastAccrueAt is never
                    // persisted, so the first tick only records the instant (no back-fill).
                    workDay: validWorkDay ? snap.workDay : "",
                    workedMs: validWorkDay && validWorkedMs ? snap.workedMs : 0,
                    workTargetReachedAt: validWorkDay && validReachedAt ? snap.workTargetReachedAt : 0,
                    lastAccrueAt: 0,
                    restDayStopKey: validRestDay ? snap.restDayStopKey : "",
                    effects: []
                });
            } else {
                controller.state = Machine.initialState();
                controller.state.cycleLength = root.cfgCycleLength || Machine.CYCLE_LENGTH_DEFAULT;
                controller.state.deskEnabled = root.cfgDeskReminderEnabled;
                controller.state.deskSitMinutes = root.cfgDeskSitMinutes;
                controller.state.deskStandMinutes = root.cfgDeskStandMinutes;
                controller.state.defaultPreset = root.defaultPresetObj;
                controller.state.autoStartEnabled = root.cfgAutoStartEnabled;
                controller.state.autoStartMinutes = root.cfgAutoStartMinutes;
                controller.state.autoStartArmed = false;
                controller.state.presenceSince = 0;
                controller.state.locked = false;
            }
            controller.loaded = true;
            tick();
            // Work Minutes: the snapshot and the state file are written on the next tick,
            // when every host adapter is loaded.
            controller.workWritePending = true;
            // A plasmashell restart mid-break, mid-wait or with a due desk prompt must
            // show the window again: the overlay follows the restored state.
            controller.syncOverlay();
        }
    }

    // --------------------------------------------------------------- config access

    // kcfg-backed config; writes go through these so snapshots are durable immediately.
    // qmllint disable missing-property
    property string cfgStateSnapshot
    onCfgStateSnapshotChanged: Plasmoid.configuration.stateSnapshot = cfgStateSnapshot

    property int cfgCycleLength: {
        var v = Plasmoid.configuration.cycleLength;
        return (Number.isInteger(v) && v > 0) ? v : Machine.CYCLE_LENGTH_DEFAULT;
    }
    onCfgCycleLengthChanged: {
        // Take effect for the next breaks; keep the machine carrying the current value.
        controller.state.cycleLength = cfgCycleLength;
    }

    // ------------------------------------------------- work presets & desk config

    readonly property string cfgWorkPresets: Plasmoid.configuration.workPresets
    readonly property int cfgDefaultWorkPreset: Plasmoid.configuration.defaultWorkPreset
    readonly property bool cfgDeskReminderEnabled: Plasmoid.configuration.deskReminderEnabled
    readonly property int cfgDeskSitMinutes: Plasmoid.configuration.deskSitMinutes
    readonly property int cfgDeskStandMinutes: Plasmoid.configuration.deskStandMinutes
    readonly property bool cfgAutoStartEnabled: Plasmoid.configuration.autoStartEnabled
    readonly property int cfgAutoStartMinutes: Machine.autoStartWindowMinutes(Plasmoid.configuration.autoStartMinutes)
    // Work Apps (SPEC-007): the configured list, parsed once per change.
    readonly property string cfgWorkApps: Plasmoid.configuration.workApps
    readonly property var workAppsList: Machine.parseWorkApps(cfgWorkApps)
    // qmllint enable missing-property

    // The three work presets as stored, normalized: a garbage entry re-seeds at its index.
    readonly property var presetSlots: Machine.normalizePresets(cfgWorkPresets)

    // The starred preset index, clamped to the three slots (0-2).
    readonly property int defaultPresetIndex: Math.max(0, Math.min(2, Math.round(Number(cfgDefaultWorkPreset)) || 0))

    // The starred preset resolved to an object for the machine's enable intent.
    readonly property var defaultPresetObj: presetSlots[defaultPresetIndex]

    // Push the resolved star into the machine so Enable starts the chosen preset.
    function syncDefaultPreset() {
        if (!controller.loaded)
            return;
        controller.state.defaultPreset = root.defaultPresetObj;
    }
    onCfgWorkPresetsChanged: root.syncDefaultPreset()
    onCfgDefaultWorkPresetChanged: root.syncDefaultPreset()

    onCfgDeskReminderEnabledChanged: {
        if (!controller.loaded)
            return;
        controller.state.deskEnabled = cfgDeskReminderEnabled;
        // Apply now: switching the Desk Clock off clears its prompt on this tick.
        controller.tick();
    }
    // A new period length applies from the next Desk Clock period; the running one keeps its end.
    onCfgDeskSitMinutesChanged: {
        if (controller.loaded)
            controller.state.deskSitMinutes = cfgDeskSitMinutes;
    }
    onCfgDeskStandMinutesChanged: {
        if (controller.loaded)
            controller.state.deskStandMinutes = cfgDeskStandMinutes;
    }
    onCfgAutoStartEnabledChanged: {
        if (controller.loaded)
            controller.state.autoStartEnabled = cfgAutoStartEnabled;
    }
    onCfgAutoStartMinutesChanged: {
        if (controller.loaded)
            controller.state.autoStartMinutes = cfgAutoStartMinutes;
    }

    // Losing the lock source must stop auto-start immediately: close the
    // Presence window and treat the session as away until a fresh observation.
    onLockSourceAvailableChanged: {
        if (!controller.loaded)
            return;
        if (!lockSourceAvailable)
            controller.dispatch("presenceUnavailable");
    }

    Component.onCompleted: controller.restore()

    // ------------------------------------------------------------------- heartbeat

    // Runs whenever the widget is loaded, Disabled included: the Desk Clock runs
    // in Disabled, and the Desk prompt and overlay follow this tick.
    Timer {
        interval: 1000
        repeat: true
        running: controller.loaded
        onTriggered: controller.tick()
    }

    // Dedicated Presence heartbeat: auto-start is checked only from idle or
    // Disabled, so the phase heartbeat above stays Disabled-free as before.
    Timer {
        interval: 1000
        repeat: true
        running: controller.loaded && (controller.phase === "idle" || controller.phase === "disabled")
                 && root.lockSourceAvailable
        onTriggered: controller.dispatch("presenceTick")
    }

    // ---------------------------------------------------------- effect adapters

    // Media pause behind a Loader; the kmpris QML module ships with plasma-workspace;
    // if the import fails on some setup, the plasmoid degrades gracefully (logged).
    Loader {
        id: mprisLoader
        source: "MprisPauser.qml"
    }
    QtObject {
        id: mprisBridgeFallback
        function pauseAll() {
            console.warn("pomodoro: MPRIS module unavailable, media pause skipped");
        }
    }
    readonly property var mprisBridge: mprisLoader.status === Loader.Ready && mprisLoader.item ? mprisLoader.item : mprisBridgeFallback

    // Chime behind a Loader for the same graceful-degradation reason (QtMultimedia).
    Loader {
        id: chimeLoader
        source: "Chimer.qml"
    }
    QtObject {
        id: chimeBridgeFallback
        function chime() {
            console.warn("pomodoro: audio module unavailable, chime skipped");
        }
    }
    readonly property var chimeBridge: chimeLoader.status === Loader.Ready && chimeLoader.item ? chimeLoader.item : chimeBridgeFallback

    // Presence monitor behind a Loader (SPEC-003): the session-bus screen saver
    // signal plus a one-second poll. A missing module leaves the monitor
    // unavailable and never touches manual behavior.
    Loader {
        id: presenceLoader
        source: "PresenceMonitor.qml"
        // qmllint disable missing-property
        onLoaded: item.ctrl = controller
        // qmllint enable missing-property
        onStatusChanged: {
            if (status === Loader.Error)
                console.warn("pomodoro: presence monitor unavailable, auto-start and lock pause are off");
        }
    }
    QtObject {
        id: presenceMonitorFallback
        readonly property bool lockSourceAvailable: false
    }
    readonly property var presenceMonitor: presenceLoader.status === Loader.Ready && presenceLoader.item
        ? presenceLoader.item : presenceMonitorFallback
    readonly property bool lockSourceAvailable: presenceMonitor.lockSourceAvailable === true

    // Auto-start notification behind a Loader (SPEC-003): one informational
    // desktop notification, no actions and no sound.
    Loader {
        id: notifierLoader
        source: "Notifier.qml"
    }
    QtObject {
        id: notifierFallback
        function notifyAutoStart(presetLabel) {
            console.warn("pomodoro: notification module unavailable, auto-start notice skipped");
        }
        function notifyEndOfDay() {
            console.warn("pomodoro: notification module unavailable, end-of-day notice skipped");
        }
        function notifyRestDay() {
            console.warn("pomodoro: notification module unavailable, rest-day notice skipped");
        }
    }
    readonly property var notifierBridge: notifierLoader.status === Loader.Ready && notifierLoader.item
        ? notifierLoader.item : notifierFallback

    // Focused-app monitor behind a Loader (SPEC-007 Part A): the focused window's app id
    // from the task manager. Without it no focused app is known, so no Work Minutes count.
    Loader {
        id: activeAppLoader
        source: "ActiveAppMonitor.qml"
        onStatusChanged: {
            if (status === Loader.Error)
                console.warn("pomodoro: focused-app monitor unavailable, no Work Minutes are counted");
        }
    }
    QtObject {
        id: activeAppFallback
        readonly property string appId: ""
        readonly property bool available: false
    }
    readonly property var activeAppMonitor: activeAppLoader.status === Loader.Ready && activeAppLoader.item
        ? activeAppLoader.item : activeAppFallback
    readonly property bool focusAvailable: activeAppMonitor.available === true

    // Work-state file writer behind a Loader (SPEC-007 Part B):
    // ~/.local/state/pomodoro/work-today.json. Without it the file is simply not written.
    Loader {
        id: workStateLoader
        source: "WorkStateWriter.qml"
        onStatusChanged: {
            if (status === Loader.Error)
                console.warn("pomodoro: work-state writer unavailable, work-today.json is not written");
        }
    }
    QtObject {
        id: workStateFallback
        function writeJson(json) {
            // The writer is unavailable: there is nothing to write.
        }
    }
    readonly property var workStateWriter: workStateLoader.status === Loader.Ready && workStateLoader.item
        ? workStateLoader.item : workStateFallback

    // The overlay lives in this process (LayerShellQt overlay surface); its buttons
    // call the controller directly — no IPC anywhere. Its visibility is derived
    // from the state by controller.syncOverlay().
    Overlay {
        id: overlayWindow
        ctrl: controller

        function open() {
            if (!visible)
                visible = true;
        }
        function close() {
            if (visible) {
                visible = false;
                disarm();
            }
        }
    }
}
