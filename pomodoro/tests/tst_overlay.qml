// Overlay.qml (SPEC-006): the Break overlay has no Skip, and its Delay control
// follows the machine's derived delay flags (canDelay / delayLimited / delaysLeft).
// The Overlay (via OverlayHarness.qml, which only adds i18n) is a LayerShellQt Window; it loads headless (the layer-shell
// attached properties are inert offscreen) and is never shown here — only the
// item tree and bindings are inspected.
import QtTest
import QtQuick
import QtQuick.Controls as QQC2

TestCase {
    id: suite
    name: "Overlay"

    property var mockCtrl: QtObject {
        property string phase: "break"
        property string remainingText: "10:00"
        property bool largeBreak: false
        property bool continueEnabled: false
        property bool deskDue: false
        property bool canDelay: true
        property bool delayLimited: false
        property int delaysLeft: -1
        function continueBreak() {}
        function delayBreak() { suite.delayCalls++; }
        function deskAck() {}
    }
    property int delayCalls: 0

    function makeOverlay() {
        mockCtrl.phase = "break";
        mockCtrl.largeBreak = false;
        mockCtrl.canDelay = true;
        mockCtrl.delayLimited = false;
        mockCtrl.delaysLeft = -1;
        suite.delayCalls = 0;
        let comp = Qt.createComponent("OverlayHarness.qml");
        compare(comp.status, 1, comp.errorString());
        let o = comp.createObject(null, { ctrl: mockCtrl });
        verify(o !== null);
        return o;
    }

    function findChild(root, name) {
        let stack = [root.contentItem];
        while (stack.length) {
            let it = stack.pop();
            if (it.objectName === name)
                return it;
            for (let c of it.children)
                stack.push(c);
        }
        return null;
    }

    // Every QQC2.Button reachable from the window's item tree.
    function buttons(root) {
        let out = [];
        let stack = [root.contentItem];
        while (stack.length) {
            let it = stack.pop();
            if (it instanceof QQC2.Button)
                out.push(it);
            for (let c of it.children)
                stack.push(c);
        }
        return out;
    }

    function test_noSkipControl_onlyContinueDelayAndDeskAck() {
        let o = makeOverlay();
        let bs = buttons(o);
        compare(bs.length, 3, "Continue, Delay and the desk acknowledgement — nothing else");
        for (let b of bs)
            verify(!/skip/i.test(b.text), "no Skip control, found: " + b.text);
        verify(!("skipArmed" in o), "the two-click arming state is gone");
        o.destroy();
    }

    function test_normalBreak_delayEnabled_noCountNoHint() {
        let o = makeOverlay();
        let d = findChild(o, "delayBreakButton");
        let h = findChild(o, "delayLimitHint");
        verify(d !== null && h !== null);
        compare(d.visible, true);
        compare(d.enabled, true);
        compare(d.text, "Delay break 5 minutes");
        compare(h.visible, false);
        o.destroy();
    }

    function test_largeBreak_showsRemainingCount() {
        let o = makeOverlay();
        mockCtrl.largeBreak = true;
        mockCtrl.delayLimited = true;
        mockCtrl.delaysLeft = 2;
        let d = findChild(o, "delayBreakButton");
        compare(d.enabled, true);
        compare(d.text, "Delay break 5 minutes (2 left)");
        compare(findChild(o, "delayLimitHint").visible, false);
        o.destroy();
    }

    function test_largeBreak_limitSpent_disablesDelayAndShowsHint() {
        let o = makeOverlay();
        mockCtrl.largeBreak = true;
        mockCtrl.delayLimited = true;
        mockCtrl.delaysLeft = 0;
        mockCtrl.canDelay = false;
        let d = findChild(o, "delayBreakButton");
        let h = findChild(o, "delayLimitHint");
        compare(d.visible, true, "still shown, not hidden");
        compare(d.enabled, false);
        verify(d.opacity < 1, "visibly grayed");
        compare(d.text, "Delay break 5 minutes");
        compare(h.visible, true);
        compare(h.text, "This large break can no longer be delayed.");
        // Back on a normal break everything returns.
        mockCtrl.delayLimited = false;
        mockCtrl.canDelay = true;
        compare(d.enabled, true);
        compare(h.visible, false);
        o.destroy();
    }

    function test_waitPhase_hidesDelayAndHint() {
        let o = makeOverlay();
        mockCtrl.phase = "wait";
        mockCtrl.delayLimited = true;
        mockCtrl.canDelay = false;
        compare(findChild(o, "delayBreakButton").visible, false);
        compare(findChild(o, "delayLimitHint").visible, false);
        o.destroy();
    }
}
