/*
 * Focused-app adapter (SPEC-007 Part A): the app id of the focused window, from the
 * task manager's model (org.kde.taskmanager). The model's active task is read on
 * every change and once a second, so the tick always sees a current answer.
 *
 * An empty appId means "no focused window, or unknown": the machine then counts no
 * Work Minutes (strict). Loaded via a Loader from main.qml, so a missing module
 * degrades to an inert monitor instead of breaking the widget.
 */
import QtQuick
import org.kde.taskmanager as TaskManager

QtObject {
    id: monitor

    // The focused window's app id, lowercase; "" when none is focused or it is unknown.
    property string appId: ""
    // True while this adapter is loaded; the settings page explains when it is not.
    property bool available: true

    // AppId first; AppName (lowercased) only when the window has no app id.
    function refresh() {
        var idx = tasks.activeTask;
        var id = tasks.data(idx, TaskManager.AbstractTasksModel.AppId);
        if (!id)
            id = tasks.data(idx, TaskManager.AbstractTasksModel.AppName);
        monitor.appId = id ? String(id).toLowerCase() : "";
    }

    property var tasks: TaskManager.TasksModel {
        // One entry per window, across every screen, desktop and activity.
        groupMode: TaskManager.TasksModel.GroupDisabled
        filterByScreen: false
        filterByVirtualDesktop: false
        filterByActivity: false

        onActiveTaskChanged: monitor.refresh()
        onDataChanged: monitor.refresh()
        onModelReset: monitor.refresh()
    }

    // Safety net: the signals above cover normal changes; the poll covers a missed one.
    property var pollTimer: Timer {
        interval: 1000
        repeat: true
        running: true
        onTriggered: monitor.refresh()
    }

    Component.onCompleted: monitor.refresh()
}
