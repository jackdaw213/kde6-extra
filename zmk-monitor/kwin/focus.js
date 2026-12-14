// zmk-monitor: reports the focused window to the zmkmonitor daemon.
// The daemon loads this file with KWin's Scripting interface (daemon/zmkmon/kwin.py).
// Each window activation sends FocusChanged(pid, resourceClass, resourceName, caption).
// No window (nothing focused) sends pid 0 and empty strings.
(function () {
    "use strict";

    function text(value) {
        return value === undefined || value === null ? "" : String(value);
    }

    function report(window) {
        var pid = 0;
        var resourceClass = "";
        var resourceName = "";
        var caption = "";
        if (window) {
            pid = Math.floor(Number(window.pid)) || 0;
            resourceClass = text(window.resourceClass);
            resourceName = text(window.resourceName);
            caption = text(window.caption);
        }
        callDBus("org.kde.zmkmonitor", "/org/kde/zmkmonitor", "org.kde.zmkmonitor1",
                 "FocusChanged", pid, resourceClass, resourceName, caption);
    }

    workspace.windowActivated.connect(report);
    report(workspace.activeWindow);
})();
