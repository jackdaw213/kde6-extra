// DaemonClient: the WaitState loop, the error backoff and the write calls, driven by a fake
// bus. Nothing reaches the real session bus.
import QtTest
import QtQuick

TestCase {
    id: suite

    name: "DaemonClient"

    // Stands for a DBusPendingReply: finished(), isError, error.message and values.
    component FakeReply: QtObject {
        property bool isError: false
        property var error: ({ message: "" })
        property var values: []
        property var value: null
        signal finished()

        function succeed(text) {
            values = [text];
            value = text;
            finished();
        }

        function fail(message) {
            isError = true;
            error = { message: message };
            finished();
        }
    }

    property var replyComponent: Component { FakeReply {} }

    // Hands out the queued replies in order. Every message is recorded in sent.
    property var fakeBus: QtObject {
        property var sent: []
        property var replies: []

        function asyncCall(message) {
            sent.push(message);
            return replies.shift();
        }
    }

    function newReply() {
        let reply = suite.replyComponent.createObject(null);
        verify(reply !== null, "reply object");
        return reply;
    }

    // The argument values without the DBus wrapper types (a wrapper has a value property).
    function plainArgs(list) {
        return list.map(function (item) {
            return (item !== null && typeof item === "object" && item.value !== undefined) ? item.value : item;
        });
    }

    function makeClient(registered) {
        let comp = Qt.createComponent("../plasmoid/contents/ui/DaemonClient.qml");
        verify(comp.status === Component.Ready, "load failed: " + comp.errorString());
        let client = comp.createObject(null, { registered: registered, bus: suite.fakeBus });
        verify(client !== null, "create failed: " + comp.errorString());
        return client;
    }

    function stateText(seq, connected) {
        return JSON.stringify({
            seq: seq,
            connected: connected,
            device: { name: "Sofle", address: "EA:C8:C7:1D:29:35", locked: false },
            battery: { central: 43, peripheral: null },
            layer: null,
            layers: [{ id: 3, index: 0, name: "adjust" }],
            unsaved: false,
            autoGame: { enabled: true, active: false, gameLayer: 3 },
            focus: null
        });
    }

    function init() {
        suite.fakeBus.sent = [];
        suite.fakeBus.replies = [];
    }

    function test_no_call_while_the_service_is_missing() {
        let client = makeClient(false);
        compare(suite.fakeBus.sent.length, 0);
        compare(client.state, null);
        client.destroy();
    }

    function test_registration_starts_the_loop_with_seq_zero() {
        let client = makeClient(false);
        suite.fakeBus.replies = [newReply()];
        client.registered = true;
        compare(suite.fakeBus.sent.length, 1);
        let message = suite.fakeBus.sent[0];
        compare(message.service, "org.kde.zmkmonitor");
        compare(message.path, "/org/kde/zmkmonitor");
        compare(message.iface, "org.kde.zmkmonitor1");
        compare(message.member, "WaitState");
        compare(plainArgs(message.arguments), [0]);
        client.destroy();
    }

    function test_answer_sets_the_state_and_asks_again() {
        let first = newReply();
        let second = newReply();
        suite.fakeBus.replies = [first, second];
        let client = makeClient(true);
        first.succeed(stateText(1, true));
        compare(client.state.seq, 1);
        compare(client.state.connected, true);
        compare(client.errorText, "");
        compare(client.lastSeq, 1);
        compare(suite.fakeBus.sent.length, 2);
        compare(plainArgs(suite.fakeBus.sent[1].arguments), [1]);
        client.destroy();
    }

    function test_error_waits_for_the_backoff_then_asks_again_from_seq_zero() {
        let first = newReply();
        let second = newReply();
        let third = newReply();
        suite.fakeBus.replies = [first];
        let client = makeClient(true);
        first.fail("org.freedesktop.DBus.Error.NoReply: no answer");
        compare(client.errorText, "org.freedesktop.DBus.Error.NoReply: no answer");
        compare(client.failures, 1);
        compare(client.backoffMs, 2000);
        verify(client.retry.running, "retry timer must run after an error");
        compare(suite.fakeBus.sent.length, 1, "no call before the backoff ends");
        suite.fakeBus.replies = [second];
        tryCompare(suite.fakeBus.sent, "length", 2, 3000);
        compare(plainArgs(suite.fakeBus.sent[1].arguments), [0]);
        suite.fakeBus.replies = [third];
        second.succeed(stateText(4, true));
        compare(client.errorText, "");
        compare(client.failures, 0);
        compare(plainArgs(suite.fakeBus.sent[2].arguments), [4]);
        client.destroy();
    }

    function test_backoff_doubles_and_stops_at_thirty_seconds() {
        let client = makeClient(false);
        let expected = [2000, 4000, 8000, 16000, 30000, 30000];
        for (let i = 0; i < expected.length; i++) {
            client.failures = i + 1;
            compare(client.backoffMs, expected[i], "backoff after " + (i + 1) + " failure(s)");
        }
        client.destroy();
    }

    function test_losing_the_service_stops_the_loop_and_ignores_the_late_answer() {
        let pending = newReply();
        suite.fakeBus.replies = [pending];
        let client = makeClient(true);
        compare(suite.fakeBus.sent.length, 1);
        client.registered = false;
        compare(client.state, null, "the daemon is gone: no state");
        verify(!client.retry.running, "no retry while the service is missing");
        pending.succeed(stateText(2, true));
        compare(client.state, null, "a late answer of the old loop is ignored");
        compare(suite.fakeBus.sent.length, 1, "no new call while the service is missing");
        client.destroy();
    }

    function test_reappearing_service_restarts_the_loop() {
        let pending = newReply();
        let fresh = newReply();
        suite.fakeBus.replies = [pending];
        let client = makeClient(true);
        client.registered = false;
        suite.fakeBus.replies = [fresh];
        client.registered = true;
        compare(suite.fakeBus.sent.length, 2);
        compare(plainArgs(suite.fakeBus.sent[1].arguments), [0]);
        fresh.succeed(stateText(1, false));
        compare(client.state.connected, false);
        client.destroy();
    }

    function test_unusable_answer_is_an_error() {
        let reply = newReply();
        suite.fakeBus.replies = [reply];
        let client = makeClient(true);
        reply.succeed("not json");
        verify(client.errorText.indexOf("bad JSON") >= 0, client.errorText);
        compare(client.state, null);
        compare(client.failures, 1);
        client.destroy();
    }

    function test_writes_report_the_daemon_answer() {
        let wait = newReply();
        let ok = newReply();
        let refused = newReply();
        suite.fakeBus.replies = [wait, ok, refused];
        let client = makeClient(true);
        let results = [];
        client.setAutoGame(false, function (result) { results.push(result); });
        let message = suite.fakeBus.sent[1];
        compare(message.member, "SetAutoGame");
        compare(plainArgs(message.arguments), [false]);
        ok.succeed("{\"ok\": true}");
        compare(results.length, 1);
        compare(results[0].ok, true);

        client.setGameLayer(2, function (result) { results.push(result); });
        message = suite.fakeBus.sent[2];
        compare(message.member, "SetGameLayer");
        compare(plainArgs(message.arguments), [2]);
        refused.fail("org.kde.zmkmonitor.Error: UNKNOWN_LAYER: the keymap has no layer 2");
        compare(results[1].ok, false);
        verify(results[1].text.indexOf("UNKNOWN_LAYER") >= 0, results[1].text);
        client.destroy();
    }

    function test_open_editor_has_no_arguments() {
        let wait = newReply();
        let open = newReply();
        suite.fakeBus.replies = [wait, open];
        let client = makeClient(true);
        let results = [];
        client.openEditor(function (result) { results.push(result); });
        let message = suite.fakeBus.sent[1];
        compare(message.member, "OpenEditor");
        compare(plainArgs(message.arguments), []);
        open.succeed("{\"ok\": true}");
        compare(results[0].ok, true);
        client.destroy();
    }

    function test_writes_fail_at_once_while_the_daemon_is_down() {
        let client = makeClient(false);
        let results = [];
        client.openEditor(function (result) { results.push(result); });
        compare(suite.fakeBus.sent.length, 0);
        compare(results[0].ok, false);
        compare(results[0].text, "The zmk-monitor daemon is not running.");
        client.destroy();
    }
}
