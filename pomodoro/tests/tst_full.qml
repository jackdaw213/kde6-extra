// Headless test of the FullRepresentation popup (SPEC-006 Part C/D).
// MAIN page: status heading + gear, cycle caption, ONE row of three preset
// buttons (★ on the default, disabled while a Work Block or Break runs), the
// running actions, Disable/Enable and the Desk Clock row (only when the desk
// clock is enabled). SETTINGS page: default picker, three preset editors
// (Work/Break/Large), Desk Clock section, Auto-start section. Each page has
// its own height; the card follows the visible page, and every main-page
// control stays inside the card in every machine phase.
// The card is hosted in a plain shown Window (offscreen) and its height is
// bound to implicitHeight exactly as Plasma's popup dialog does. Config writes
// are captured through the *Written signals.
import QtTest
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

TestCase {
    id: suite

    // captured config writes
    property string writtenPresets: ""
    property int writtenDefault: -1
    property var writtenDeskEnabled: null
    property var writtenDeskSit: null
    property var writtenDeskStand: null
    property var writtenAutoStartEnabled: null
    property var writtenAutoStartMinutes: null
    property var writtenWorkApps: null

    // One shared host Window (theme loading per window is the expensive part).
    property var hostWindow: null

    property var mockCtrl: QtObject {
        property string phase: "idle"
        property string remainingText: "42:13"
        property string cycleText: "Block 2 of 4 · large break next"
        property bool pendingBreak: false
        property bool paused: false
        property string deskText: "Sitting · stand in 23 min"
        property string workText: "Worked today 5:12 / 8:00"
        property var deskInfo: ({ enabled: true, posture: "sit", running: true,
                                  userPaused: false, due: false, remainingMs: 1380000 })
        property var calls: []
        property var startedPreset: null
        function closePopup() { suite.mockCtrl.calls.push("closePopup"); }
        function startPreset(p) {
            suite.mockCtrl.calls.push("startPreset");
            suite.mockCtrl.startedPreset = p;
        }
        function startBreakNow() { suite.mockCtrl.calls.push("startBreakNow"); }
        function delayBreak() { suite.mockCtrl.calls.push("delayBreak"); }
        function disable() { suite.mockCtrl.calls.push("disable"); }
        function enable() { suite.mockCtrl.calls.push("enable"); }
        function deskPause() { suite.mockCtrl.calls.push("deskPause"); }
        function deskResume() { suite.mockCtrl.calls.push("deskResume"); }
    }

    readonly property string seedJson: JSON.stringify([
        { workMin: 55, breakMin: 5 },
        { workMin: 25, breakMin: 5 },
        { workMin: 45, breakMin: 15 }
    ])

    readonly property string customJson: JSON.stringify([
        { workMin: 50, breakMin: 10, largeBreakMin: 30 },
        { workMin: 60, breakMin: 9 },
        { workMin: 45, breakMin: 15 }
    ])

    function makeFull(json, defaultIdx, extra) {
        suite.writtenPresets = "";
        suite.writtenDefault = -1;
        suite.writtenDeskEnabled = null;
        suite.writtenDeskSit = null;
        suite.writtenDeskStand = null;
        suite.writtenAutoStartEnabled = null;
        suite.writtenAutoStartMinutes = null;
        suite.writtenWorkApps = null;
        mockCtrl.phase = "idle";
        mockCtrl.pendingBreak = false;
        mockCtrl.paused = false;
        mockCtrl.calls = [];
        mockCtrl.startedPreset = null;
        mockCtrl.cycleText = "Block 2 of 4 · large break next";
        mockCtrl.deskText = "Sitting · stand in 23 min";
        mockCtrl.workText = "Worked today 5:12 / 8:00";
        mockCtrl.deskInfo = { enabled: true, posture: "sit", running: true,
                              userPaused: false, due: false, remainingMs: 1380000 };
        if (!suite.hostWindow)
            suite.hostWindow = Qt.createQmlObject(
                'import QtQuick; import QtQuick.Window; Window { width: 400; height: 900; visible: true }',
                suite, "tstFullHost");
        suite.hostWindow.height = 900;
        let comp = Qt.createComponent("../plasmoid/contents/ui/FullRepresentation.qml");
        let props = {
            ctrl: mockCtrl,
            presetsJson: json,
            defaultPreset: defaultIdx,
            deskEnabled: true,
            deskSitMinutes: 40,
            deskStandMinutes: 20,
            autoStartEnabled: true,
            autoStartMinutes: 5,
            lockSourceAvailable: true,
            workApps: "code, zen",
            focusAvailable: true
        };
        if (extra)
            for (let k in extra)
                props[k] = extra[k];
        let obj = comp.createObject(suite.hostWindow, props);
        verify(obj !== null, "create failed: " + (comp ? comp.errorString() : "?"));
        // Plasma sizes the card from its implicit size in both axes.
        obj.width = Qt.binding(function () { return obj.implicitWidth; });
        obj.height = Qt.binding(function () { return obj.implicitHeight; });
        // qmllint disable missing-property
        obj.presetsWritten.connect(function (j) { suite.writtenPresets = j; });
        obj.defaultPresetWritten.connect(function (i) { suite.writtenDefault = i; });
        obj.deskEnabledWritten.connect(function (e) { suite.writtenDeskEnabled = e; });
        obj.deskSitMinutesWritten.connect(function (m) { suite.writtenDeskSit = m; });
        obj.deskStandMinutesWritten.connect(function (m) { suite.writtenDeskStand = m; });
        obj.autoStartEnabledWritten.connect(function (e) { suite.writtenAutoStartEnabled = e; });
        obj.autoStartMinutesWritten.connect(function (m) { suite.writtenAutoStartMinutes = m; });
        obj.workAppsWritten.connect(function (a) { suite.writtenWorkApps = a; });
        // qmllint enable missing-property
        wait(200);                    // settle layout polish before any geometry read
        return obj;
    }

    function parseWritten() {
        return JSON.parse(suite.writtenPresets || "null");
    }

    function gear(card) {
        findChild(card, "settingsGear").clicked();
        wait(60);
    }

    function setPhase(card, phase, pendingBreak) {
        suite.mockCtrl.phase = phase;
        suite.mockCtrl.pendingBreak = pendingBreak === true;
        wait(60);
    }

    // True when the item and all its ancestors up to the card are visible.
    function shown(card, it) {
        let p = it;
        while (p && p !== card) {
            if (!p.visible)
                return false;
            p = p.parent;
        }
        return p === card;
    }

    // The item's whole box lies inside the card (and so inside its window).
    function assertInside(card, it, label) {
        verify(it !== null, label + " must exist");
        let tl = it.mapToItem(card, 0, 0);
        let br = it.mapToItem(card, it.width, it.height);
        verify(tl.x >= -0.5 && tl.y >= -0.5
               && br.x <= card.width + 0.5 && br.y <= card.height + 0.5,
               label + " paints outside the card: (" + tl.x + "," + tl.y + ") to ("
               + br.x + "," + br.y + ") in " + card.width + "x" + card.height);
    }

    function cell(card, i) {
        return findChild(card, "presetCell" + i);
    }

    function cleanupTestCase() {
        if (suite.hostWindow)
            suite.hostWindow.destroy();
    }

    // --- Work Minutes (SPEC-007): the popup line and the Work apps setting ---

    function test_workLine_rendersWorkedTodayAgainstTheTarget() {
        let f = makeFull(seedJson, 0);
        let line = findChild(f, "workLine");
        verify(line !== null, "the Work Minutes line must exist");
        compare(line.text, "Worked today 5:12 / 8:00");
        verify(line.font.pixelSize <= Kirigami.Theme.defaultFont.pixelSize,
               "the line is small text like the caption");
        suite.mockCtrl.workText = "Worked today 0:00 / 8:00";
        wait(30);
        compare(line.text, "Worked today 0:00 / 8:00", "the line follows the controller");
        f.destroy();
    }

    function test_workApps_fieldShowsTheStoredListAndCommitsOnEditingFinished() {
        let f = makeFull(seedJson, 0);
        gear(f);
        let field = findChild(f, "workAppsField");
        verify(field !== null, "the Work apps field must exist");
        compare(field.text, "code, zen", "the field shows the stored list");
        field.text = "  konsole, kate  ";
        field.editingFinished();
        compare(suite.writtenWorkApps, "konsole, kate", "the trimmed text is written");
        f.destroy();
    }

    function test_workApps_hintSaysWhatCountsAndWhenDetectionIsUnavailable() {
        let f = makeFull(seedJson, 0);
        gear(f);
        let hint = findChild(f, "workAppsHint");
        compare(hint.text, "Comma-separated app ids. Only time in these apps during a Work Block counts.");
        f.focusAvailable = false;
        wait(30);
        compare(hint.text, "Focused-app detection unavailable: no Work Minutes are counted.");
        f.destroy();
    }

    // --- main page: structure and labels ---

    function test_presetRow_threeCellsOneRowWithDerivedLabels() {
        let f = makeFull(seedJson, 0);
        let row = findChild(f, "presetRow");
        verify(row !== null, "the preset row must exist");
        compare(cell(f, 0).parent, row, "the three presets live in ONE RowLayout");
        compare(cell(f, 2).parent, row);
        for (let i = 0; i < 3; i++)
            verify(cell(f, i) !== null, "presetCell" + i + " must exist");
        verify(findChild(f, "presetCell3") === null, "exactly three preset cells");
        compare(cell(f, 0).text, "★ 55/5", "the default carries the star");
        compare(cell(f, 1).text, "25/5");
        compare(cell(f, 2).text, "45/15");
        f.destroy();
    }

    function test_presetRow_starFollowsDefaultNotPosition() {
        let f = makeFull(seedJson, 2);
        compare(cell(f, 0).text, "55/5");
        compare(cell(f, 1).text, "25/5");
        compare(cell(f, 2).text, "★ 45/15");
        f.destroy();
    }

    function test_presetRow_threeEqualWidthsOnOneLine() {
        let f = makeFull(seedJson, 0);
        let row = findChild(f, "presetRow");
        let a = cell(f, 0), b = cell(f, 1), c = cell(f, 2);
        compare(a.y, b.y, "cells share one line");
        compare(b.y, c.y, "cells share one line");
        verify(Math.abs(a.width - b.width) <= 1 && Math.abs(b.width - c.width) <= 1,
               "cells must be equal width (" + a.width + ", " + b.width + ", " + c.width + ")");
        verify(a.implicitWidth <= a.width + 0.5 && c.implicitWidth <= c.width + 0.5,
               "labels must not elide: the star cell needs " + a.implicitWidth
               + " px in " + a.width);
        verify(Math.abs((a.width + b.width + c.width + 2 * f.cellGap) - row.width) <= 1,
               "the three cells fill the row");
        f.destroy();
    }

    function test_cycleCaption_showsCycleTextInSmallFont() {
        let f = makeFull(seedJson, 0);
        let cap = findChild(f, "cycleCaption");
        verify(cap !== null);
        compare(cap.text, "Block 2 of 4 · large break next");
        verify(cap.font.pixelSize <= Kirigami.Theme.defaultFont.pixelSize,
               "the caption must not be larger than body text (" + cap.font.pixelSize
               + " vs " + Kirigami.Theme.defaultFont.pixelSize + ")");
        f.destroy();
    }

    function test_statusHeading_textPerPhase() {
        let f = makeFull(seedJson, 0);
        let h = findChild(f, "statusHeading");
        verify(h !== null);
        compare(h.text, "Idle");
        setPhase(f, "work", false);
        compare(h.text, "Work 42:13");
        setPhase(f, "break", false);
        compare(h.text, "Break 42:13");
        setPhase(f, "wait", false);
        compare(h.text, "Break finished");
        setPhase(f, "disabled", false);
        compare(h.text, "Disabled");
        f.destroy();
    }

    // --- presets: clicks and disabled state ---

    function test_presetClick_startsPresetAndClosesPopupFirst() {
        let f = makeFull(seedJson, 0);
        cell(f, 1).clicked();
        compare(suite.mockCtrl.calls.join(","), "closePopup,startPreset",
                "the popup closes, then the preset starts");
        compare(suite.mockCtrl.startedPreset.workMin, 25);
        compare(suite.mockCtrl.startedPreset.breakMin, 5);
        compare(suite.mockCtrl.startedPreset.label, "25/5");
        f.destroy();
    }

    function test_presetCells_enabledWhenIdleWaitOrDisabled() {
        let f = makeFull(seedJson, 0);
        for (let p of ["idle", "wait", "disabled"]) {
            setPhase(f, p, false);
            for (let i = 0; i < 3; i++)
                verify(cell(f, i).enabled === true, "cell " + i + " enabled in " + p);
        }
        f.destroy();
    }

    function test_presetCells_disabledWhileWorkOrBreak_andInert() {
        let f = makeFull(seedJson, 0);
        for (let p of ["work", "break"]) {
            setPhase(f, p, false);
            for (let i = 0; i < 3; i++)
                verify(cell(f, i).enabled === false, "cell " + i + " disabled in " + p);
            f.startPreset(0);
            f.startPreset(2);
        }
        compare(suite.mockCtrl.calls.length, 0, "no start or close while timing");
        f.destroy();
    }

    // --- actions ---

    function test_actions_startBreakNowAndDelayVisibility() {
        let f = makeFull(seedJson, 0);
        let sbn = findChild(f, "startBreakNowButton");
        let db = findChild(f, "delayBreakButton");
        verify(sbn !== null && db !== null);
        setPhase(f, "idle", false);
        verify(!shown(f, sbn), "Start break now is hidden while idle");
        setPhase(f, "work", false);
        verify(shown(f, sbn), "Start break now shows while working");
        verify(sbn.enabled === true);
        verify(!shown(f, db), "Delay hides without a pending break");
        setPhase(f, "work", true);
        verify(shown(f, db), "Delay shows while working with a pending break");
        verify(db.enabled === true);
        setPhase(f, "break", true);
        verify(!shown(f, sbn) && !shown(f, db), "both hide during a break");
        f.destroy();
    }

    function test_actions_buttonsCallMachine() {
        let f = makeFull(seedJson, 0);
        setPhase(f, "work", true);
        findChild(f, "startBreakNowButton").clicked();
        compare(suite.mockCtrl.calls.join(","), "closePopup,startBreakNow");
        suite.mockCtrl.calls = [];
        findChild(f, "delayBreakButton").clicked();
        compare(suite.mockCtrl.calls.join(","), "delayBreak");
        f.destroy();
    }

    function test_actions_enableButtonTextAndCalls() {
        let f = makeFull(seedJson, 0);
        let eb = findChild(f, "enableButton");
        compare(eb.text, "Pause work");
        eb.clicked();
        compare(suite.mockCtrl.calls.join(","), "disable");
        suite.mockCtrl.calls = [];
        setPhase(f, "disabled", false);
        compare(eb.text, "Start work");
        eb.clicked();
        compare(suite.mockCtrl.calls.join(","), "enable");
        f.destroy();
    }

    function test_pausedWork_disablesStartBreakNowAndDelay() {
        let f = makeFull(seedJson, 0);
        setPhase(f, "work", true);
        suite.mockCtrl.paused = true;
        wait(30);
        let sbn = findChild(f, "startBreakNowButton");
        let db = findChild(f, "delayBreakButton");
        verify(sbn.enabled === false, "Start break now is disabled while a Work Block is paused");
        verify(db.enabled === false, "Delay is disabled while a Work Block is paused");
        suite.mockCtrl.paused = false;
        wait(30);
        verify(sbn.enabled === true && db.enabled === true, "both return when the block resumes");
        f.destroy();
    }

    // --- desk row ---

    function test_deskRow_hiddenWhenDeskClockDisabled() {
        let f = makeFull(seedJson, 0, { deskEnabled: false });
        wait(30);
        verify(findChild(f, "deskStatus").visible === false, "the desk status is hidden when the desk clock is off");
        verify(!shown(f, findChild(f, "deskPauseButton")), "the pause button is not shown");
        f.destroy();
    }

    function test_deskRow_textAndPauseLabelFollowState() {
        let f = makeFull(seedJson, 0);
        let st = findChild(f, "deskStatus");
        let btn = findChild(f, "deskPauseButton");
        verify(st.visible === true);
        compare(st.text, "Sitting · stand in 23 min");
        compare(btn.text, "Pause desk");
        suite.mockCtrl.deskInfo = { enabled: true, posture: "stand", running: false,
                                    userPaused: true, due: false, remainingMs: 600000 };
        suite.mockCtrl.deskText = "Desk clock paused";
        wait(30);
        compare(st.text, "Desk clock paused");
        compare(btn.text, "Resume desk");
        f.destroy();
    }

    // Layout: both clocks on the header line (work left, desk right of it);
    // both toggles share one row of equal halves under Start break / Delay,
    // work on the left, desk on the right.
    function test_layout_clocksInHeader_togglesInOneRow() {
        let f = makeFull(seedJson, 0);
        setPhase(f, "work", true);
        wait(30);
        let h = findChild(f, "statusHeading"), ds = findChild(f, "deskStatus");
        let hp = h.mapToItem(f, 0, 0), dsp = ds.mapToItem(f, 0, 0);
        verify(Math.abs((hp.y + h.height / 2) - (dsp.y + ds.height / 2)) <= 2, "the desk clock is on the header line");
        verify(dsp.x >= hp.x + h.width - 0.5, "the desk clock is right of the work clock");
        let w = findChild(f, "enableButton"), d = findChild(f, "deskPauseButton");
        let wp = w.mapToItem(f, 0, 0), dp = d.mapToItem(f, 0, 0);
        verify(Math.abs(wp.y - dp.y) <= 0.5, "the toggles share one row");
        verify(dp.x > wp.x, "work toggle left, desk toggle right");
        verify(Math.abs(w.width - d.width) <= 0.5, "equal halves");
        let sb = findChild(f, "startBreakNowButton");
        verify(wp.y > sb.mapToItem(f, 0, 0).y, "the toggles sit under Start break now / Delay");
        verify(Math.abs(wp.x - sb.mapToItem(f, 0, 0).x) <= 0.5 && Math.abs(w.width - sb.width) <= 0.5,
               "the work toggle lines up under Start break now");
        f.destroy();
    }

    function test_toggleRow_workToggleFullWidthWhenDeskOff() {
        let f = makeFull(seedJson, 0, { deskEnabled: false });
        wait(30);
        let w = findChild(f, "enableButton");
        verify(Math.abs(w.width - findChild(f, "toggleRow").width) <= 0.5, "the work toggle takes the row");
        f.destroy();
    }

    function test_deskPauseButton_callsPauseOrResume() {
        let f = makeFull(seedJson, 0);
        let btn = findChild(f, "deskPauseButton");
        btn.clicked();
        compare(suite.mockCtrl.calls.join(","), "deskPause", "pause while running");
        suite.mockCtrl.calls = [];
        suite.mockCtrl.deskInfo = { enabled: true, posture: "sit", running: false,
                                    userPaused: true, due: false, remainingMs: 600000 };
        wait(30);
        btn.clicked();
        compare(suite.mockCtrl.calls.join(","), "deskResume", "resume while paused");
        f.destroy();
    }

    function test_deskRow_buttonStaysInsideCardForLongStatus() {
        let f = makeFull(seedJson, 0);
        suite.mockCtrl.deskText = "Desk clock waits for the break to end, then sits again";
        wait(30);
        assertInside(f, findChild(f, "deskPauseButton"), "deskPauseButton");
        assertInside(f, findChild(f, "deskStatus"), "deskStatus");
        // A long status elides inside its own line instead of widening the card.
        suite.mockCtrl.deskText = "Desk clock waits for the break to end, then sits again, and again, and again";
        wait(30);
        let st = findChild(f, "deskStatus");
        verify(st.mapToItem(f, st.width, 0).x <= f.width + 0.5, "the status never widens the card");
        verify(st.width < st.implicitWidth, "a status longer than the card elides");
        f.destroy();
    }

    // --- phase matrix: every main-page control inside the card ---

    function test_mainPage_controlsInsideCardInEveryPhase() {
        let f = makeFull(seedJson, 0);
        let phases = [
            ["idle", false], ["work", false], ["work", true],
            ["break", false], ["break", true], ["wait", false], ["disabled", false]
        ];
        for (let k = 0; k < phases.length; k++) {
            setPhase(f, phases[k][0], phases[k][1]);
            let tag = phases[k][0] + (phases[k][1] ? "+pending" : "");
            wait(30);
            assertInside(f, findChild(f, "settingsGear"), tag + " settingsGear");
            assertInside(f, findChild(f, "statusHeading"), tag + " statusHeading");
            assertInside(f, findChild(f, "cycleCaption"), tag + " cycleCaption");
            assertInside(f, findChild(f, "workLine"), tag + " workLine");
            for (let i = 0; i < 3; i++)
                assertInside(f, cell(f, i), tag + " presetCell" + i);
            assertInside(f, findChild(f, "enableButton"), tag + " enableButton");
            assertInside(f, findChild(f, "deskStatus"), tag + " deskStatus");
            assertInside(f, findChild(f, "deskPauseButton"), tag + " deskPauseButton");
            let sbn = findChild(f, "startBreakNowButton");
            let db = findChild(f, "delayBreakButton");
            if (shown(f, sbn))
                assertInside(f, sbn, tag + " startBreakNowButton");
            if (shown(f, db))
                assertInside(f, db, tag + " delayBreakButton");
            verify(Math.abs(f.height - f.implicitHeight) <= 0.5,
                   tag + ": the card height follows its implicit height");
        }
        f.destroy();
    }

    // --- settings page: every control inside the card ---

    function test_settingsPage_controlsInsideCard() {
        let f = makeFull(seedJson, 0);
        gear(f);
        let names = [
            "defaultCaption", "defaultCell0", "defaultCell1", "defaultCell2",
            "workSpin0", "breakSpin0", "largeSpin0",
            "workSpin1", "breakSpin1", "largeSpin1",
            "workSpin2", "breakSpin2", "largeSpin2",
            "largeBreakHint", "deskControls", "deskSwitch", "deskTimesRow",
            "deskSitSpin", "deskStandSpin", "deskHint",
            "autoStartControls", "autoStartSwitch", "autoStartMinutesSpin", "autoStartHint",
            "workAppsRow", "workAppsField", "workAppsHint"
        ];
        for (let n of names)
            assertInside(f, findChild(f, n), n);
        f.destroy();
    }

    function test_presetEditRows_fitCardWidth() {
        let f = makeFull(seedJson, 0);
        gear(f);
        for (let i = 0; i < 3; i++) {
            let row = findChild(f, "presetEditRow" + i);
            verify(row !== null, "presetEditRow" + i + " must exist");
            verify(row.implicitWidth <= row.width + 0.5,
                   "editor row " + i + " must fit one line (needs " + row.implicitWidth
                   + " px in " + row.width + ")");
        }
        verify(f.implicitWidth >= Kirigami.Units.gridUnit * 18
               && f.implicitWidth <= Kirigami.Units.gridUnit * 21,
               "card width must stay in the 18–21 grid-unit band, got " + f.implicitWidth);
        f.destroy();
    }

    function test_presetEditRows_threeRowsNoAddOrDelete() {
        let f = makeFull(seedJson, 0);
        gear(f);
        for (let i = 0; i < 3; i++) {
            verify(findChild(f, "presetEditRow" + i) !== null);
            verify(findChild(f, "workSpin" + i) !== null);
            verify(findChild(f, "breakSpin" + i) !== null);
            verify(findChild(f, "largeSpin" + i) !== null);
            verify(findChild(f, "deleteButton" + i) === null, "no delete control");
            verify(findChild(f, "addPresetButton" + i) === null, "no add control");
        }
        verify(findChild(f, "presetEditRow3") === null, "exactly three editor rows");
        f.destroy();
    }

    function test_presetEditors_reflectStoredValues() {
        let f = makeFull(customJson, 0);
        gear(f);
        compare(findChild(f, "workSpin0").value, 50);
        compare(findChild(f, "breakSpin0").value, 10);
        compare(findChild(f, "largeSpin0").value, 30, "explicit Large shows its value");
        compare(findChild(f, "largeSpin1").value, 0, "no explicit Large shows 0 (automatic)");
        compare(findChild(f, "workSpin2").value, 45);
        f.destroy();
    }

    // --- settings writes ---

    function test_defaultPicker_labelsCheckedAndWrites() {
        let f = makeFull(seedJson, 1);
        gear(f);
        let c0 = findChild(f, "defaultCell0"), c1 = findChild(f, "defaultCell1");
        compare(c0.text, "55/5");
        compare(c1.text, "★ 25/5");
        verify(c1.checked === true && c0.checked === false);
        findChild(f, "defaultCell2").clicked();
        compare(suite.writtenDefault, 2, "picking a row writes its index");
        f.destroy();
    }

    function test_presetEditor_workSpinWritesAllThree() {
        let f = makeFull(seedJson, 0);
        gear(f);
        let spin = findChild(f, "workSpin1");
        spin.value = 30;
        spin.valueModified();
        let arr = parseWritten();
        compare(arr.length, 3, "always exactly three presets written");
        compare(arr[0].workMin, 55);
        compare(arr[1].workMin, 30);
        compare(arr[1].breakMin, 5);
        compare(arr[2].workMin, 45);
        verify(arr[1].largeBreakMin === undefined, "Large 0 writes no explicit key");
        verify(arr[0].label === undefined && arr[1].label === undefined,
               "labels derive from minutes and are never stored");
        f.destroy();
    }

    function test_presetEditor_breakSpinWrites() {
        let f = makeFull(seedJson, 0);
        gear(f);
        let spin = findChild(f, "breakSpin2");
        spin.value = 20;
        spin.valueModified();
        compare(parseWritten()[2].breakMin, 20);
        compare(parseWritten()[2].workMin, 45);
        f.destroy();
    }

    function test_presetEditor_largeStoredOnlyWhenPositive() {
        let f = makeFull(seedJson, 0);
        gear(f);
        let big = findChild(f, "largeSpin0");
        big.value = 30;
        big.valueModified();
        compare(parseWritten()[0].largeBreakMin, 30);
        big.value = 0;
        big.valueModified();
        verify(parseWritten()[0].largeBreakMin === undefined,
               "Large 0 removes the explicit key (automatic rule)");
        f.destroy();
    }

    function test_presetEditor_otherSlotsKeepTheirLargeValue() {
        let f = makeFull(customJson, 0);
        gear(f);
        let spin = findChild(f, "workSpin2");
        spin.value = 40;
        spin.valueModified();
        let arr = parseWritten();
        compare(arr[0].largeBreakMin, 30, "slot 0's explicit Large survives an edit of slot 2");
        compare(arr[2].workMin, 40);
        f.destroy();
    }

    function test_presetEditor_junkMinutesKeepSlotValues() {
        let f = makeFull(seedJson, 0);
        f.writePreset(0, NaN, 5, 0);
        let arr = parseWritten();
        compare(arr[0].workMin, 55, "junk work falls back to the stored value");
        compare(arr[0].breakMin, 5);
        f.destroy();
    }

    function test_presetEditors_writeAllThreeShapes_neverLabels() {
        let f = makeFull(customJson, 0);
        f.writePreset(1, 25, 5, 0);
        let arr = parseWritten();
        compare(arr.length, 3);
        compare(arr[0].largeBreakMin, 30);
        compare(arr[1].workMin, 25);
        compare(arr[2].breakMin, 15);
        for (let i = 0; i < 3; i++)
            verify(arr[i].label === undefined, "entry " + i + " carries no label");
        f.destroy();
    }

    function test_deskSwitch_writesEnabled() {
        let f = makeFull(seedJson, 0);
        gear(f);
        let sw = findChild(f, "deskSwitch");
        verify(sw.checked === true, "the switch reflects the desk clock being on");
        sw.checked = false;
        sw.toggled();
        compare(suite.writtenDeskEnabled, false);
        f.destroy();
    }

    function test_deskSpins_writeSitAndStandMinutes() {
        let f = makeFull(seedJson, 0);
        gear(f);
        let sit = findChild(f, "deskSitSpin");
        let stand = findChild(f, "deskStandSpin");
        compare(sit.from, 1);
        compare(sit.to, 240);
        compare(sit.value, 40);
        compare(stand.value, 20);
        sit.value = 50;
        sit.valueModified();
        compare(suite.writtenDeskSit, 50);
        stand.value = 15;
        stand.valueModified();
        compare(suite.writtenDeskStand, 15);
        f.destroy();
    }

    function test_deskMinutes_clampAndJunkFallBack() {
        let f = makeFull(seedJson, 0);
        f.setDeskSitMinutes(500);
        compare(suite.writtenDeskSit, 240, "sit clamps to 240");
        f.setDeskSitMinutes(NaN);
        compare(suite.writtenDeskSit, 40, "junk sit keeps the stored 40");
        f.setDeskStandMinutes(0);
        compare(suite.writtenDeskStand, 20, "0 is junk for stand and keeps 20");
        f.setDeskStandMinutes(7.4);
        compare(suite.writtenDeskStand, 7);
        f.destroy();
    }

    function test_settings_deskHintSingleLine() {
        let f = makeFull(seedJson, 0);
        gear(f);
        let hint = findChild(f, "deskHint");
        verify(hint.text.length > 0);
        compare(hint.wrapMode, Text.NoWrap, "the desk hint never wraps (no late-settling height)");
        f.destroy();
    }

    // --- auto-start section (unchanged) ---

    function test_autoStartSection_controlsAndHint() {
        let f = makeFull(seedJson, 0);
        gear(f);
        let controls = findChild(f, "autoStartControls");
        let label = findChild(f, "autoStartLabel");
        let sw = findChild(f, "autoStartSwitch");
        let spin = findChild(f, "autoStartMinutesSpin");
        let hint = findChild(f, "autoStartHint");
        verify(controls && label && sw && spin && hint, "auto-start controls must exist");
        compare(label.text, "Auto-start");
        compare(sw.checked, true);
        compare(spin.from, 1);
        compare(spin.to, 60);
        compare(spin.value, 5);
        verify(spin.editable === true);
        verify(controls.mapToItem(f, 0, 0).y > findChild(f, "deskControls").mapToItem(f, 0, 0).y,
               "auto-start sits below the Desk Clock section");
        verify(hint.wrapMode === Text.WordWrap);
        verify(Math.abs(hint.height - Kirigami.Units.gridUnit * 2.25) <= 0.5,
               "the wrapped hint reserves its measured height");
        f.destroy();
    }

    function test_autoStartConfig_writesAndClamps() {
        let f = makeFull(seedJson, 0);
        f.setAutoStartEnabled(false);
        compare(suite.writtenAutoStartEnabled, false);
        f.setAutoStartMinutes(45);
        compare(suite.writtenAutoStartMinutes, 45);
        f.setAutoStartMinutes(0);
        compare(suite.writtenAutoStartMinutes, 1);
        f.setAutoStartMinutes(90);
        compare(suite.writtenAutoStartMinutes, 60);
        f.setAutoStartMinutes(NaN);
        compare(suite.writtenAutoStartMinutes, 5);
        f.setAutoStartMinutes(7.4);
        compare(suite.writtenAutoStartMinutes, 7);
        f.destroy();
    }

    function test_autoStartControls_lockSourceUnavailable_switchInert() {
        let f = makeFull(seedJson, 0);
        gear(f);
        f.lockSourceAvailable = false;
        wait(30);
        let sw = findChild(f, "autoStartSwitch");
        let hint = findChild(f, "autoStartHint");
        verify(sw.enabled === false, "the auto-start switch must be inert without a lock source");
        verify(hint.text.indexOf("unavailable") >= 0, "the hint says the lock source is unavailable");
        f.lockSourceAvailable = true;
        wait(30);
        verify(sw.enabled === true, "the switch returns with the lock source");
        f.destroy();
    }

    function test_everySettingsWriteSignalFires() {
        let f = makeFull(seedJson, 0);
        gear(f);
        findChild(f, "defaultCell1").clicked();
        compare(suite.writtenDefault, 1);
        findChild(f, "workSpin0").valueModified();
        verify(suite.writtenPresets.length > 0, "presetsWritten fires from an editor");
        findChild(f, "deskSitSpin").valueModified();
        compare(suite.writtenDeskSit, 40);
        findChild(f, "deskStandSpin").valueModified();
        compare(suite.writtenDeskStand, 20);
        let sw = findChild(f, "deskSwitch");
        sw.checked = true;
        sw.toggled();
        compare(suite.writtenDeskEnabled, true);
        f.setAutoStartEnabled(true);
        compare(suite.writtenAutoStartEnabled, true);
        f.setAutoStartMinutes(9);
        compare(suite.writtenAutoStartMinutes, 9);
        f.destroy();
    }

    // --- page swap and card height ---

    function test_gear_swapsPagesByVisibility() {
        let f = makeFull(seedJson, 0);
        let main = findChild(f, "mainPage"), settings = findChild(f, "settingsPage");
        verify(main.visible === true && settings.visible === false);
        gear(f);
        verify(main.visible === false && settings.visible === true);
        gear(f);
        verify(main.visible === true && settings.visible === false);
        f.destroy();
    }

    function test_pageHeights_mainShorterThanSettings() {
        let f = makeFull(seedJson, 0);
        let mainH = f.implicitHeight;
        gear(f);
        let settingsH = f.implicitHeight;
        verify(settingsH > mainH + Kirigami.Units.gridUnit * 4,
               "the settings page is clearly taller (main " + mainH + ", settings " + settingsH + ")");
        gear(f);
        verify(Math.abs(f.implicitHeight - mainH) <= 0.5, "back on main the card returns to its height");
        f.destroy();
    }

    // plasmashell sizes the popup from the Layout hints and keeps the largest
    // size otherwise: min = max = the visible page pins it to each page.
    function test_popupLayoutHints_pinToVisiblePage() {
        let f = makeFull(seedJson, 0);
        let mainH = f.implicitHeight;
        compare(f.Layout.minimumHeight, mainH);
        compare(f.Layout.maximumHeight, mainH);
        gear(f);
        verify(f.Layout.maximumHeight > mainH, "settings raises the max height");
        compare(f.Layout.minimumHeight, f.implicitHeight);
        gear(f);
        compare(f.Layout.maximumHeight, mainH, "main page caps the popup again");
        f.destroy();
    }

    function test_cardHeight_followsVisiblePageAndWindow() {
        let f = makeFull(seedJson, 0);
        let scroller = findChild(f, "cardScroller");
        let mainH = f.implicitHeight;
        gear(f);
        let settingsH = f.implicitHeight;
        verify(Math.abs(f.height - settingsH) <= 0.5, "the card height follows the settings page");
        // A window that fits the settings page shows it without scrolling.
        suite.hostWindow.height = settingsH;
        wait(80);
        verify(scroller.height >= settingsH - 0.5, "the scroll surface fills the window");
        verify(scroller.contentHeight <= scroller.height + 0.5, "no scrolling when the window fits");
        gear(f);
        verify(Math.abs(f.height - mainH) <= 0.5, "the card shrinks to the main page");
        suite.hostWindow.height = mainH;
        wait(80);
        verify(scroller.contentHeight <= scroller.height + 0.5,
               "the main page fits its own window without scrolling");
        f.destroy();
    }

    // --- short host: scroll fallback ---

    function test_cardScroller_shortWindowScrollsToBottomControls() {
        let f = makeFull(seedJson, 0);
        let scroller = findChild(f, "cardScroller");
        gear(f);
        let settingsH = f.implicitHeight;
        suite.hostWindow.height = settingsH - 120;
        wait(100);
        verify(scroller.height <= settingsH - 120 + 0.5, "the viewport follows the short window");
        verify(scroller.contentHeight > scroller.height + 0.5, "a short host exposes scrollable content");
        scroller.contentY = 0;
        wait(30);
        let hint = findChild(f, "autoStartHint");
        verify(hint.mapToItem(f, 0, hint.height).y > scroller.height,
               "the Auto-start hint starts below the short viewport at the top");
        scroller.contentY = scroller.contentHeight - scroller.height;
        wait(50);
        verify(hint.mapToItem(f, 0, hint.height).y <= scroller.height + 0.5,
               "scrolled to the bottom the Auto-start hint is inside the viewport");
        f.destroy();
    }

    function test_cardScroller_pageSwitchResetsScroll() {
        let f = makeFull(seedJson, 0);
        let scroller = findChild(f, "cardScroller");
        gear(f);
        suite.hostWindow.height = f.implicitHeight - 120;
        wait(100);
        scroller.contentY = scroller.contentHeight - scroller.height;
        verify(scroller.contentY > 0, "the short host scrolls before the switch");
        gear(f);
        compare(scroller.contentY, 0, "switching pages shows the top of the new page");
        f.destroy();
    }

    function test_cardScroller_naturalHeightDoesNotScroll() {
        let f = makeFull(seedJson, 0);
        let scroller = findChild(f, "cardScroller");
        gear(f);
        compare(f.height, f.implicitHeight, "the harness keeps the natural height");
        verify(scroller.contentHeight <= scroller.height + 0.5,
               "natural height is not scrollable");
        compare(scroller.contentY, 0);
        f.destroy();
    }
}
