/*
 * Notification adapter (SPEC-003 auto-start, SPEC-005 end-of-day, SPEC-009 rest day).
 *
 * Each call sends exactly one informational desktop notification via the freedesktop
 * notification service: no action buttons, no sound. Failure is logged and
 * never blocks the started Work Block. Loaded via a Loader from main.qml for
 * graceful degradation.
 */
import QtQuick
import org.kde.plasma.workspace.dbus as DBus

QtObject {
    id: notifier

    function notifyAutoStart(presetLabel) {
        send("Pomodoro started", "Work block " + presetLabel + " started automatically.");
    }

    // End-of-day stop (SPEC-005, judged by SPEC-007): the Work target was reached in
    // the phase that just ended; the timer is idle until a manual start or tomorrow.
    function notifyEndOfDay() {
        send("8 hours done — Pomodoro stopped.", "Today's Work Minutes reached the 8 h target.");
    }

    // Rest day (SPEC-009): Sunday 06:00 stops the timer; Auto-start stays off until Monday 06:00.
    function notifyRestDay() {
        send("Sunday — Pomodoro off.", "Sunday is a rest day. Auto-start stays off until Monday 06:00.");
    }

    function send(summary, body) {
        try {
            let reply = DBus.SessionBus.asyncCall({
                service: "org.freedesktop.Notifications",
                path: "/org/freedesktop/Notifications",
                iface: "org.freedesktop.Notifications",
                member: "Notify",
                arguments: [
                    "Pomodoro",
                    0,
                    "",
                    summary,
                    body,
                    [],
                    {},
                    5000
                ]
            });
            reply.finished.connect(function () {
                if (reply.isError)
                    console.warn("pomodoro: notification failed:", reply.error.message);
            });
        } catch (e) {
            console.warn("pomodoro: notification failed:", e);
        }
    }
}
