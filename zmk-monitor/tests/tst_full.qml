// FullRepresentation driven by fake daemon state and a fake DaemonClient (the write calls
// are recorded, the answers are set by the test). No plasmashell, no bus.
import QtTest
import QtQuick
import "../plasmoid/contents/ui/zmkstate.js" as Zmk

TestCase {
    id: suite

    name: "FullRepresentation"

    property var fakeClient: QtObject {
        property var calls: []
        property var answer: ({ ok: true, text: "{\"ok\": true}" })

        function setAutoGame(enabled, done) {
            calls.push(["SetAutoGame", enabled]);
            done(answer);
        }

        function setGameLayer(layerId, done) {
            calls.push(["SetGameLayer", layerId]);
            done(answer);
        }

        function openEditor(done) {
            calls.push(["OpenEditor"]);
            done(answer);
        }
    }

    function connectedState() {
        return {
            seq: 9,
            connected: true,
            device: { name: "Sofle", address: "EA:C8:C7:1D:29:35", locked: false },
            battery: { central: 43, peripheral: null },
            layer: null,
            layers: [
                { id: 0, index: 0, name: "default" },
                { id: 1, index: 1, name: "lower" },
                { id: 2, index: 2, name: "raise" },
                { id: 3, index: 3, name: "adjust" }
            ],
            unsaved: false,
            autoGame: { enabled: true, active: false, gameLayer: 3 },
            focus: null
        };
    }

    function viewOf(state, registered, errorText) {
        return Zmk.viewOf(state, registered, errorText || "");
    }

    function makeFull(view) {
        let comp = Qt.createComponent("../plasmoid/contents/ui/FullRepresentation.qml");
        verify(comp.status === Component.Ready, "load failed: " + comp.errorString());
        let obj = comp.createObject(null, { view: view, client: suite.fakeClient, width: 420 });
        verify(obj !== null, "create failed: " + comp.errorString());
        return obj;
    }

    function init() {
        suite.fakeClient.calls = [];
        suite.fakeClient.answer = { ok: true, text: "{\"ok\": true}" };
    }

    function test_connected_popup_shows_the_state() {
        let f = makeFull(viewOf(connectedState(), true));
        compare(findChild(f, "deviceName").text, "Sofle");
        compare(findChild(f, "connectionText").text, "Connected");
        compare(findChild(f, "leftBattery").valueText, "43 %");
        compare(Math.round(findChild(f, "leftBattery").fraction * 100), 43);
        compare(findChild(f, "rightBattery").valueText, "not reported");
        compare(findChild(f, "rightBattery").fraction, 0);
        compare(findChild(f, "layerText").text, "Layer: \u2014");
        compare(findChild(f, "unsavedWarning").visible, false);
        compare(findChild(f, "daemonMissing").visible, false);
        compare(findChild(f, "daemonHint").visible, false);
        compare(findChild(f, "daemonError").visible, false);
        compare(findChild(f, "focusText").visible, false);
        compare(findChild(f, "actionError").visible, false);
        compare(findChild(f, "autoGameSwitch").checked, true);
        compare(findChild(f, "gameLayerCombo").count, 4);
        compare(findChild(f, "gameLayerCombo").currentIndex, 3);
        compare(findChild(f, "gameLayerCombo").enabled, true);
        f.destroy();
    }

    function test_unsaved_changes_show_a_warning() {
        let state = connectedState();
        state.unsaved = true;
        let f = makeFull(viewOf(state, true));
        compare(findChild(f, "unsavedWarning").visible, true);
        f.destroy();
    }

    function test_null_layer_list_disables_the_picker() {
        let state = connectedState();
        state.layers = [];
        state.autoGame.gameLayer = null;
        let f = makeFull(viewOf(state, true));
        compare(findChild(f, "gameLayerCombo").count, 0);
        compare(findChild(f, "gameLayerCombo").enabled, false);
        compare(findChild(f, "gameLayerCombo").currentIndex, -1);
        f.destroy();
    }

    function test_daemon_missing_shows_the_start_hint() {
        let f = makeFull(viewOf(null, false, ""));
        compare(findChild(f, "daemonMissing").visible, true);
        compare(findChild(f, "daemonMissing").text, "The zmk-monitor daemon is not running.");
        let hint = findChild(f, "daemonHint");
        compare(hint.visible, true);
        verify(hint.text.indexOf("systemctl --user start zmk-monitor") >= 0, hint.text);
        verify(hint.text.indexOf("python3 -m zmkmon") >= 0, hint.text);
        compare(findChild(f, "connectionText").text, "Daemon not running");
        compare(findChild(f, "autoGameSwitch").checked, false);
        compare(findChild(f, "gameLayerCombo").enabled, false);
        f.destroy();
    }

    function test_daemon_error_is_shown() {
        let f = makeFull(viewOf(connectedState(), true, "TIMEOUT: no answer"));
        compare(findChild(f, "daemonError").visible, true);
        compare(findChild(f, "daemonError").text, "Daemon error: TIMEOUT: no answer");
        f.destroy();
    }

    function test_focus_line_is_shown_when_present() {
        let state = connectedState();
        state.focus = { "class": "steam_app_1", isGame: true };
        let f = makeFull(viewOf(state, true));
        compare(findChild(f, "focusText").visible, true);
        compare(findChild(f, "focusText").text, "Focus: steam_app_1, game: yes");
        f.destroy();
    }

    function test_disconnected_popup_shows_dashes() {
        let state = connectedState();
        state.connected = false;
        state.battery = { central: null, peripheral: null };
        state.layers = [];
        let f = makeFull(viewOf(state, true));
        compare(findChild(f, "connectionText").text, "Keyboard not connected");
        compare(findChild(f, "leftBattery").valueText, "\u2014");
        compare(findChild(f, "rightBattery").valueText, "\u2014");
        compare(findChild(f, "layerText").text, "Layer: \u2014");
        f.destroy();
    }

    function test_auto_game_switch_sends_the_write() {
        let f = makeFull(viewOf(connectedState(), true));
        findChild(f, "autoGameSwitch").click();
        compare(suite.fakeClient.calls, [["SetAutoGame", false]]);
        // The view did not change, so the switch binds back to the state (true).
        compare(findChild(f, "autoGameSwitch").checked, true);
        f.destroy();
    }

    function test_auto_game_switch_follows_the_state_after_a_write() {
        let state = connectedState();
        let f = makeFull(viewOf(state, true));
        findChild(f, "autoGameSwitch").click();
        f.view = viewOf(Object.assign({}, state, { autoGame: { enabled: false, active: false, gameLayer: 3 } }), true);
        compare(findChild(f, "autoGameSwitch").checked, false);
        f.destroy();
    }

    function test_refused_write_shows_the_daemon_error() {
        suite.fakeClient.answer = { ok: false, text: "WRITE_FAILED: /home/x/config.json: denied" };
        let f = makeFull(viewOf(connectedState(), true));
        findChild(f, "autoGameSwitch").click();
        compare(findChild(f, "actionError").visible, true);
        compare(findChild(f, "actionError").text, "WRITE_FAILED: /home/x/config.json: denied");
        f.destroy();
    }

    function test_game_layer_choice_sends_the_layer_id() {
        let f = makeFull(viewOf(connectedState(), true));
        findChild(f, "gameLayerCombo").activated(1);
        compare(suite.fakeClient.calls, [["SetGameLayer", 1]]);
        compare(findChild(f, "gameLayerCombo").currentIndex, 3);
        f.destroy();
    }

    function test_edit_button_opens_the_editor_and_shows_an_error() {
        suite.fakeClient.answer = { ok: false, text: "NO_EDITOR: zmk_editor.py does not exist" };
        let f = makeFull(viewOf(connectedState(), true));
        findChild(f, "editButton").click();
        compare(suite.fakeClient.calls, [["OpenEditor"]]);
        compare(findChild(f, "actionError").text, "NO_EDITOR: zmk_editor.py does not exist");
        f.destroy();
    }
}
