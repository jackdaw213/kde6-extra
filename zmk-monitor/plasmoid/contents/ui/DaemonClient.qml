/*
 * DaemonClient: the long-poll loop between the widget and the zmk-monitor daemon.
 *
 * WaitState(seq) answers at once when the daemon state is newer than seq, else on the next
 * change, else after 20 s with the same state. The loop calls it again after every answer.
 *
 * Errors: while the service is registered, the loop retries after a backoff (2 s, doubled per
 * failure, at most 30 s). The Timer is used for that backoff only. When the service is not
 * registered, the loop stops; it starts again when `registered` becomes true.
 *
 * Inputs: `registered` (from a DBusServiceWatcher in main.qml) and `bus` (anything with
 * asyncCall(message); the widget uses DBus.SessionBus, the tests a fake).
 */
import QtQuick
import org.kde.plasma.workspace.dbus as DBus
import "zmkstate.js" as Zmk

QtObject {
    id: client

    property bool registered: false
    property var bus: DBus.SessionBus

    readonly property string serviceName: "org.kde.zmkmonitor"
    readonly property string objectPath: "/org/kde/zmkmonitor"
    readonly property string interfaceName: "org.kde.zmkmonitor1"
    readonly property int firstBackoffMs: 2000
    readonly property int maxBackoffMs: 30000

    // The normalized state (zmkstate.js), null until the first answer or while the daemon is down.
    property var state: null
    // The last loop error, "" after a good answer.
    property string errorText: ""

    property int lastSeq: 0
    property int failures: 0
    // The WaitState reply in flight, or null.
    property var pending: null

    readonly property int backoffMs: Math.min(client.maxBackoffMs,
                                              client.firstBackoffMs * Math.pow(2, Math.max(0, client.failures - 1)))

    property Timer retry: Timer {
        interval: client.backoffMs
        onTriggered: client.poll()
    }

    Component.onCompleted: client.poll()

    onRegisteredChanged: {
        client.retry.stop();
        client.pending = null;
        client.failures = 0;
        client.lastSeq = 0;
        client.errorText = "";
        if (client.registered)
            client.poll();
        else
            client.state = null;
    }

    function poll() {
        if (!client.registered || client.pending !== null || client.retry.running)
            return;
        var reply = null;
        try {
            reply = client.bus.asyncCall(client.message("WaitState", [new DBus.uint32(client.lastSeq)]));
        } catch (error) {
            client.fail(String(error));
            return;
        }
        if (!reply) {
            client.fail("no reply object from the bus");
            return;
        }
        client.pending = reply;
        reply.finished.connect(function () {
            client.onWaitReply(reply);
        });
    }

    function onWaitReply(reply) {
        if (client.pending !== reply)
            return; // stale: the loop was restarted meanwhile
        client.pending = null;
        if (reply.isError) {
            client.fail(reply.error.message);
            return;
        }
        var parsed = Zmk.parse(client.resultOf(reply));
        if (parsed.state === null) {
            client.fail(parsed.error);
            return;
        }
        client.state = parsed.state;
        client.errorText = "";
        client.failures = 0;
        client.lastSeq = parsed.state.seq;
        client.poll();
    }

    function fail(reason) {
        if (!client.registered)
            return; // the loop waits for `registered`
        client.errorText = reason;
        client.failures += 1;
        client.lastSeq = 0; // the next answer is a full state, in case the daemon restarted
        client.retry.restart();
    }

    // Write methods. done(result) gets {ok, text}: text is the error message when ok is false.
    function setAutoGame(enabled, done) {
        client.call("SetAutoGame", [enabled], done);
    }

    function setGameLayer(layerId, done) {
        client.call("SetGameLayer", [new DBus.uint32(layerId)], done);
    }

    function openEditor(done) {
        client.call("OpenEditor", [], done);
    }

    function call(member, args, done) {
        if (!client.registered) {
            client.report(done, { ok: false, text: Zmk.DAEMON_DOWN });
            return;
        }
        var reply = null;
        try {
            reply = client.bus.asyncCall(client.message(member, args));
        } catch (error) {
            client.report(done, { ok: false, text: String(error) });
            return;
        }
        if (!reply) {
            client.report(done, { ok: false, text: "no reply object from the bus" });
            return;
        }
        reply.finished.connect(function () {
            if (reply.isError)
                client.report(done, { ok: false, text: reply.error.message });
            else
                client.report(done, { ok: true, text: client.resultOf(reply) });
        });
    }

    // No "signature" key: with one, Plasma 6.8 drops the arguments. It takes the types from the
    // introspection of the service, and the uint32 wrapper fixes the type of the integers.
    function message(member, args) {
        return {
            service: client.serviceName,
            path: client.objectPath,
            iface: client.interfaceName,
            member: member,
            arguments: args
        };
    }

    // The result of a reply. Plasma 6.8 wraps a returned value in one or more objects with a value property.
    function resultOf(reply) {
        var first = reply.values !== undefined && reply.values !== null && reply.values.length > 0
                ? reply.values[0] : reply.value;
        var current = first;
        for (let depth = 0; depth < 4 && current !== null && typeof current === "object"
                 && current.value !== undefined; depth++) {
            current = current.value;
        }
        return current;
    }

    function report(done, result) {
        if (typeof done === "function")
            done(result);
    }
}
