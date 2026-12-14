// CompactRepresentation driven by fake daemon state (connected, disconnected, peripheral
// battery null, layer null, daemon missing). No plasmashell, no bus.
import QtTest
import QtQuick
import QtQuick.Layouts
import "../plasmoid/contents/ui/zmkstate.js" as Zmk

TestCase {
    id: suite

    name: "CompactRepresentation"

    // The colors of the tones, fixed for the test.
    property var fakeTheme: QtObject {
        property color textColor: "#111111"
        property color positiveTextColor: "#00aa00"
        property color neutralTextColor: "#ffaa00"
        property color negativeTextColor: "#ff0000"
        property color disabledTextColor: "#888888"
    }

    function connectedState() {
        return {
            seq: 7,
            connected: true,
            device: { name: "Sofle", address: "EA:C8:C7:1D:29:35", locked: false },
            battery: { central: 43, peripheral: null },
            layer: { index: 3, name: "adjust" },
            layers: [{ id: 0, index: 0, name: "default" }, { id: 3, index: 1, name: "adjust" }],
            unsaved: false,
            autoGame: { enabled: true, active: false, gameLayer: 3 },
            focus: null
        };
    }

    function viewOf(state, registered) {
        return Zmk.viewOf(state, registered, "");
    }

    function makeCompact(view) {
        let comp = Qt.createComponent("../plasmoid/contents/ui/CompactRepresentation.qml");
        verify(comp.status === Component.Ready, "load failed: " + comp.errorString());
        let obj = comp.createObject(null, { view: view, theme: suite.fakeTheme, height: 44 });
        verify(obj !== null, "create failed: " + comp.errorString());
        return obj;
    }

    function test_connected_shows_layer_and_lowest_battery() {
        let c = makeCompact(viewOf(connectedState(), true));
        compare(findChild(c, "compactLayer").text, "adjust");
        compare(findChild(c, "compactBattery").text, "43 %");
        compare(findChild(c, "compactIcon").opacity, 1);
        compare(findChild(c, "compactLayer").color, suite.fakeTheme.textColor);
        compare(findChild(c, "compactBattery").color, suite.fakeTheme.positiveTextColor);
        c.destroy();
    }

    function test_disconnected_is_grey_with_dashes() {
        let state = connectedState();
        state.connected = false;
        state.battery = { central: null, peripheral: null };
        let c = makeCompact(viewOf(state, true));
        compare(findChild(c, "compactLayer").text, "\u2014");
        compare(findChild(c, "compactBattery").text, "\u2014");
        compare(findChild(c, "compactIcon").opacity, 0.5);
        compare(findChild(c, "compactLayer").color, suite.fakeTheme.disabledTextColor);
        compare(findChild(c, "compactBattery").color, suite.fakeTheme.disabledTextColor);
        c.destroy();
    }

    function test_null_peripheral_battery_uses_the_central_half() {
        let state = connectedState();
        state.battery = { central: 60, peripheral: null };
        let c = makeCompact(viewOf(state, true));
        compare(findChild(c, "compactBattery").text, "60 %");
        c.destroy();
    }

    function test_low_battery_takes_the_lower_half_and_turns_red() {
        let state = connectedState();
        state.battery = { central: 60, peripheral: 9 };
        let c = makeCompact(viewOf(state, true));
        compare(findChild(c, "compactBattery").text, "9 %");
        compare(findChild(c, "compactBattery").color, suite.fakeTheme.negativeTextColor);
        c.destroy();
    }

    function test_null_layer_shows_a_dash_and_keeps_the_battery() {
        let state = connectedState();
        state.layer = null;
        let c = makeCompact(viewOf(state, true));
        compare(findChild(c, "compactLayer").text, "\u2014");
        compare(findChild(c, "compactBattery").text, "43 %");
        c.destroy();
    }

    function test_daemon_missing_shows_dashes() {
        let c = makeCompact(viewOf(null, false));
        compare(findChild(c, "compactLayer").text, "\u2014");
        compare(findChild(c, "compactBattery").text, "\u2014");
        compare(findChild(c, "compactIcon").opacity, 0.5);
        c.destroy();
    }

    function test_panel_width_follows_the_text() {
        let c = makeCompact(viewOf(connectedState(), true));
        tryVerify(function () { return c.contentWidth > 0; }, 2000, "content width must be positive");
        compare(c.Layout.preferredWidth, c.contentWidth);
        compare(c.Layout.minimumWidth, c.contentWidth);
        let narrow = c.contentWidth;
        let longState = connectedState();
        longState.layer = { index: 3, name: "a much longer layer name for the panel" };
        c.view = viewOf(longState, true);
        tryVerify(function () { return c.contentWidth > narrow; }, 2000,
                  "width must grow with the layer name");
        compare(c.Layout.preferredWidth, c.contentWidth);
        c.destroy();
    }
}
