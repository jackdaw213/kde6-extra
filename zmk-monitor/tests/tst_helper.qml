// Pure logic of the widget (plasmoid/contents/ui/zmkstate.js): parse, view, tones, choices.
// No window and no bus.
import QtTest
import "../plasmoid/contents/ui/zmkstate.js" as Zmk

TestCase {
    id: suite

    name: "ZmkStateHelper"

    function connectedState() {
        return {
            seq: 5,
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

    function connectedText() {
        return JSON.stringify(connectedState());
    }

    function stateOf(json) {
        let parsed = Zmk.parse(json);
        compare(parsed.error, "");
        return parsed.state;
    }

    function test_parse_reads_a_connected_state() {
        let state = stateOf(connectedText());
        compare(state.seq, 5);
        compare(state.connected, true);
        compare(state.battery.central, 43);
        compare(state.battery.peripheral, null);
        compare(state.layers.length, 4);
        compare(state.autoGame.gameLayer, 3);
    }

    function test_parse_rejects_unusable_text() {
        compare(Zmk.parse("").state, null);
        compare(Zmk.parse(undefined).state, null);
        let bad = Zmk.parse("{nope");
        compare(bad.state, null);
        verify(bad.error.indexOf("bad JSON") >= 0, bad.error);
        let noSeq = Zmk.parse("{\"connected\": true}");
        compare(noSeq.state, null);
        verify(noSeq.error.indexOf("no seq") >= 0, noSeq.error);
    }

    function test_parse_fills_in_fields_an_older_daemon_does_not_send() {
        let state = stateOf("{\"seq\": 2, \"connected\": true, \"battery\": {\"central\": 40}}");
        compare(state.battery.peripheral, null);
        compare(state.layers, []);
        compare(state.autoGame.enabled, false);
        compare(state.autoGame.gameLayer, null);
        compare(state.unsaved, false);
        compare(state.focus, null);
    }

    function test_lowest_percent_takes_the_halves_that_report() {
        compare(Zmk.lowestPercent({ central: 43, peripheral: null }), 43);
        compare(Zmk.lowestPercent({ central: null, peripheral: 12 }), 12);
        compare(Zmk.lowestPercent({ central: 40, peripheral: 25 }), 25);
        compare(Zmk.lowestPercent({ central: null, peripheral: null }), null);
    }

    function test_tone_thresholds() {
        compare(Zmk.tone(null), "unknown");
        compare(Zmk.tone(100), "ok");
        compare(Zmk.tone(31), "ok");
        compare(Zmk.tone(30), "low");
        compare(Zmk.tone(16), "low");
        compare(Zmk.tone(15), "critical");
        compare(Zmk.tone(0), "critical");
    }

    function test_connected_view() {
        let view = Zmk.viewOf(stateOf(connectedText()), true, "");
        compare(view.daemonRunning, true);
        compare(view.connected, true);
        compare(view.connectionText, "Connected");
        compare(view.deviceName, "Sofle");
        compare(view.layerText, "\u2014");
        compare(view.leftText, "43 %");
        compare(view.leftTone, "ok");
        compare(view.rightText, "not reported");
        compare(view.rightPercent, null);
        compare(view.lowestText, "43 %");
        compare(view.lowestTone, "ok");
        compare(view.gameLayerIndex, 3);
        compare(view.autoGameEnabled, true);
        compare(view.hasFocus, false);
        compare(view.focusText, "");
        compare(view.unsaved, false);
        compare(view.error, "");
        compare(view.tooltipMain, "Sofle");
        verify(view.tooltipSub.indexOf("Battery: left 43 %, right not reported") >= 0, view.tooltipSub);
        compare(view.layerChoices.map(function (item) { return item.label; }),
                ["default", "lower", "raise", "adjust"]);
    }

    function test_peripheral_battery_takes_part_in_the_lowest_value() {
        let state = connectedState();
        state.battery.peripheral = 12;
        let view = Zmk.viewOf(state, true, "");
        compare(view.rightText, "12 %");
        compare(view.rightPercent, 12);
        compare(view.lowestText, "12 %");
        compare(view.lowestTone, "critical");
    }

    function test_current_layer_name_and_unnamed_layer() {
        let state = connectedState();
        state.layer = { index: 1, name: "lower" };
        compare(Zmk.viewOf(state, true, "").layerText, "lower");
        state.layer = { index: 2, name: "" };
        compare(Zmk.viewOf(state, true, "").layerText, "Layer 2");
    }

    function test_disconnected_view_shows_no_values() {
        let state = connectedState();
        state.connected = false;
        state.battery = { central: null, peripheral: null };
        state.layers = [];
        let view = Zmk.viewOf(state, true, "");
        compare(view.connected, false);
        compare(view.connectionText, "Keyboard not connected");
        compare(view.layerText, "\u2014");
        compare(view.leftText, "\u2014");
        compare(view.rightText, "\u2014");
        compare(view.lowestText, "\u2014");
        compare(view.lowestTone, "unknown");
        compare(view.layerChoices, []);
        compare(view.gameLayerIndex, -1);
        compare(view.autoGameEnabled, true);
        verify(view.tooltipSub.indexOf("Layer:") < 0, view.tooltipSub);
    }

    function test_daemon_missing_view() {
        let view = Zmk.viewOf(null, false, "");
        compare(view.daemonRunning, false);
        compare(view.connectionText, "Daemon not running");
        compare(view.daemonDown, "The zmk-monitor daemon is not running.");
        verify(view.daemonHint.indexOf("systemctl --user start zmk-monitor") >= 0, view.daemonHint);
        verify(view.daemonHint.indexOf("python3 -m zmkmon") >= 0, view.daemonHint);
        compare(view.connected, false);
        compare(view.lowestText, "\u2014");
        compare(view.deviceName, "ZMK keyboard");
        compare(view.autoGameEnabled, false);
        compare(view.layerChoices, []);
    }

    function test_waiting_for_the_first_answer() {
        let view = Zmk.viewOf(null, true, "");
        compare(view.daemonRunning, true);
        compare(view.connectionText, "Waiting for the daemon");
    }

    function test_daemon_error_is_passed_through() {
        let view = Zmk.viewOf(connectedState(), true, "TIMEOUT: no answer");
        compare(view.error, "TIMEOUT: no answer");
    }

    function test_unsaved_flag_reaches_the_tooltip() {
        let state = connectedState();
        state.unsaved = true;
        let view = Zmk.viewOf(state, true, "");
        compare(view.unsaved, true);
        verify(view.tooltipSub.indexOf("Unsaved changes") >= 0, view.tooltipSub);
    }

    function test_focus_line_when_present() {
        let state = connectedState();
        state.focus = { "class": "steam_app_1", isGame: true };
        let view = Zmk.viewOf(state, true, "");
        compare(view.hasFocus, true);
        compare(view.focusText, "Focus: steam_app_1, game: yes");
        state.focus = { "class": "firefox", isGame: false };
        compare(Zmk.viewOf(state, true, "").focusText, "Focus: firefox, game: no");
    }

    function test_game_layer_index_follows_the_choices() {
        let state = connectedState();
        state.autoGame.gameLayer = 2;
        compare(Zmk.viewOf(state, true, "").gameLayerIndex, 2);
        state.autoGame.gameLayer = 9;
        compare(Zmk.viewOf(state, true, "").gameLayerIndex, -1);
        state.autoGame.gameLayer = null;
        compare(Zmk.viewOf(state, true, "").gameLayerIndex, -1);
    }

    function test_palette_maps_each_tone_to_a_theme_color() {
        let theme = {
            textColor: "#111111",
            positiveTextColor: "#00ff00",
            neutralTextColor: "#ffaa00",
            negativeTextColor: "#ff0000",
            disabledTextColor: "#888888"
        };
        let colors = Zmk.palette(theme);
        compare(Zmk.toneColor("critical", colors), "#ff0000");
        compare(Zmk.toneColor("low", colors), "#ffaa00");
        compare(Zmk.toneColor("ok", colors), "#00ff00");
        compare(Zmk.toneColor("text", colors), "#111111");
        compare(Zmk.toneColor("unknown", colors), "#888888");
        compare(Zmk.toneColor("no such tone", colors), "#888888");
    }
}
