/*
 * Work-state file writer (SPEC-007 Part B).
 *
 * Writes ~/.local/state/pomodoro/work-today.json atomically (a temp file, then mv)
 * through the executable data engine. The JSON is built and validated by the machine
 * (Machine.workStateJson); this adapter only runs the fixed command around it. One
 * write runs at a time and the newest value waits behind it. A source is disconnected
 * once its command has finished, and a watchdog frees the slot if the engine never
 * answers. Loaded via a Loader from main.qml, so a missing module is a silent no-op.
 */
import QtQuick
import org.kde.plasma.plasma5support as P5Support

QtObject {
    id: writer

    readonly property string dir: "$HOME/.local/state/pomodoro"
    readonly property string targetFile: writer.dir + "/work-today.json"
    readonly property string tempFile: writer.dir + "/work-today.json.tmp"

    property bool busy: false
    property string current: ""  // the command in flight
    property string queued: ""   // the newest JSON, waiting for the one in flight

    // The engine runs this through the shell: mkdir, printf of the JSON into the temp
    // file (single-quoted; the machine guarantees the JSON has no quote or shell
    // metacharacter), then an atomic mv over the target.
    function commandFor(json) {
        return 'sh -c \'mkdir -p "' + writer.dir + '" && printf %s \'"\'"\''
            + json + '\'"\'"\' > "' + writer.tempFile + '" && mv -f "' + writer.tempFile
            + '" "' + writer.targetFile + '"\'';
    }

    property var exec: P5Support.DataSource {
        engine: "executable"
        onNewData: (sourceName, data) => writer.finished(sourceName, data)
    }

    property var watchdog: Timer {
        interval: 15000
        repeat: false
        onTriggered: {
            console.warn("pomodoro: work-today.json write timed out");
            writer.exec.disconnectSource(writer.current);
            writer.settle();
        }
    }

    // Writes the JSON the machine built. "" (the machine refused the values) writes nothing.
    function writeJson(json) {
        if (typeof json !== "string" || json.length === 0)
            return;
        if (writer.busy) {
            writer.queued = json;
            return;
        }
        writer.start(json);
    }

    function start(json) {
        writer.busy = true;
        writer.current = writer.commandFor(json);
        writer.watchdog.restart();
        writer.exec.connectSource(writer.current);
    }

    function finished(sourceName, data) {
        if (sourceName !== writer.current)
            return;
        var code = data ? data["exit code"] : undefined;
        if (code !== undefined && code !== 0)
            console.warn("pomodoro: work-today.json write failed, exit code", code);
        writer.exec.disconnectSource(sourceName);
        writer.settle();
    }

    // The write in flight is over (finished or timed out): free the slot and start
    // the newest queued value, if any.
    function settle() {
        writer.watchdog.stop();
        writer.current = "";
        writer.busy = false;
        var next = writer.queued;
        writer.queued = "";
        if (next !== "")
            writer.writeJson(next);
    }
}
