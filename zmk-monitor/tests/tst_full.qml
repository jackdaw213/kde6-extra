// FullRepresentation driven by fake daemon state and a fake DaemonClient (the write calls
// are recorded, the answers are set by the test). No plasmashell, no bus.
import QtTest
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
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
        compare(findChild(f, "layerText").text, "\u2014");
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

    // Plasma keeps the popup size of an older layout. The minimum size stops it from cutting
    // off the rows at the bottom (the auto game layer switch and the game layer picker).
    function test_popup_minimum_size_holds_all_rows() {
        let f = makeFull(viewOf(connectedState(), true));
        verify(f.implicitHeight > 0);
        compare(f.Layout.minimumHeight, f.implicitHeight);
        compare(f.Layout.preferredHeight, f.implicitHeight);
        compare(f.Layout.minimumWidth, f.implicitWidth);
        compare(f.Layout.preferredWidth, f.implicitWidth);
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
        compare(findChild(f, "layerText").text, "\u2014");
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

    // A connected version 2 state: profile 1 active and connected, profile 2 paired,
    // profiles 3 to 5 empty; output BLE with the USB cable giving power.
    function v2State() {
        let state = connectedState();
        state.bluetooth = {
            activeProfile: 0,
            profileCount: 5,
            profiles: [
                { index: 0, paired: true, connected: true, active: true },
                { index: 1, paired: true, connected: false, active: false },
                { index: 2, paired: false, connected: false, active: false },
                { index: 3, paired: false, connected: false, active: false },
                { index: 4, paired: false, connected: false, active: false }
            ]
        };
        state.output = { transport: "ble", usbPowered: true, usbReady: false };
        return state;
    }

    function test_edit_button_is_in_the_header_row_at_the_right_end() {
        let f = makeFull(viewOf(connectedState(), true));
        let button = findChild(f, "editButton");
        let name = findChild(f, "deviceName");
        let buttonTop = button.mapToItem(f, 0, 0).y;
        let nameTop = name.mapToItem(f, 0, 0).y;
        verify(Math.abs(buttonTop - nameTop) < name.height, "button not in the header row");
        verify(button.mapToItem(f, 0, 0).x > f.width / 2, "button not at the right");
        // The column has the large spacing as its margin on each side.
        compare(button.mapToItem(f, 0, 0).x + button.width, f.width - Kirigami.Units.largeSpacing);
        compare(button.icon.name, "document-edit");
        verify(buttonTop < findChild(f, "leftBattery").mapToItem(f, 0, 0).y, "button below the batteries");
        f.destroy();
    }

    function test_bluetooth_chips_show_active_paired_and_empty_profiles() {
        let f = makeFull(viewOf(v2State(), true));
        compare(findChild(f, "bluetoothSection").visible, true);
        compare(findChild(f, "bluetoothLabel").text, "Bluetooth profile 1");
        compare(findChild(f, "bluetoothLabel").visible, true);
        compare(findChild(f, "bluetoothNote").visible, false);
        compare(findChild(f, "profileLegend").text, "2 paired, 3 empty");
        compare(findChild(f, "profileChip0").kind, "active");
        compare(findChild(f, "profileChip1").kind, "paired");
        compare(findChild(f, "profileChip2").kind, "empty");
        compare(findChild(f, "profileChip4").kind, "empty");
        // Active: highlight fill. Paired: neutral fill (15 % of the text color). Empty: no fill, outline.
        compare(findChild(f, "profileChip0").color, f.theme.highlightColor);
        verify(Math.abs(findChild(f, "profileChip1").color.a - 0.15) < 0.01, "paired fill");
        compare(findChild(f, "profileChip2").color.a, 0);
        compare(findChild(f, "profileChip2").border.width, 1);
        compare(findChild(f, "profileChip0").border.width, 0);
        f.destroy();
    }

    function test_chip_tooltips_say_what_each_profile_holds() {
        let state = v2State();
        state.bluetooth.profiles[1].connected = true;
        let f = makeFull(viewOf(state, true));
        compare(findChild(f, "profileChip0").tooltipText, "Profile 1: active, paired, connected");
        compare(findChild(f, "profileChip1").tooltipText, "Profile 2: paired, connected");
        compare(findChild(f, "profileChip2").tooltipText, "Profile 3: empty");
        f.destroy();
    }

    function test_output_line_shows_the_transport_and_the_cable() {
        let f = makeFull(viewOf(v2State(), true));
        compare(findChild(f, "outputText").visible, true);
        compare(findChild(f, "outputText").text, "Output: Bluetooth \u00b7 USB cable: power only");
        f.destroy();
        let state = v2State();
        state.output = { transport: "usb", usbPowered: true, usbReady: true };
        f = makeFull(viewOf(state, true));
        compare(findChild(f, "outputText").text, "Output: USB \u00b7 USB: connected to a computer");
        f.destroy();
    }

    function test_output_line_is_hidden_without_output_data() {
        let state = v2State();
        state.output = null;
        let f = makeFull(viewOf(state, true));
        compare(findChild(f, "outputText").visible, false);
        f.destroy();
    }

    function test_version_1_firmware_shows_the_new_firmware_note() {
        let f = makeFull(viewOf(connectedState(), true));
        compare(findChild(f, "bluetoothSection").visible, true);
        compare(findChild(f, "bluetoothNote").visible, true);
        compare(findChild(f, "bluetoothNote").text, "Profile info needs the new firmware");
        compare(findChild(f, "profileRow").visible, false);
        compare(findChild(f, "bluetoothLabel").visible, false);
        compare(findChild(f, "outputText").visible, false);
        f.destroy();
    }

    function test_not_connected_hides_the_bluetooth_block() {
        let state = v2State();
        state.connected = false;
        state.battery = { central: null, peripheral: null };
        let f = makeFull(viewOf(state, true));
        compare(findChild(f, "bluetoothSection").visible, false);
        f.destroy();
    }

    function test_layer_value_is_bold_next_to_its_caption() {
        let state = connectedState();
        state.layer = { index: 3, id: 3, name: "adjust", activeIds: [3] };
        let f = makeFull(viewOf(state, true));
        compare(findChild(f, "layerCaption").text, "Layer");
        compare(findChild(f, "layerText").text, "adjust");
        compare(findChild(f, "layerText").font.bold, true);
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
