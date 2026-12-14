/*
 * ZMK Keyboard widget (org.kde.zmkmonitor): Plasma 6 root item.
 *
 * The daemon (zmk-monitor, bus name org.kde.zmkmonitor) owns the keyboard. This widget only
 * reads its state through the WaitState long-poll (DaemonClient.qml) and sends the settings.
 */
pragma ComponentBehavior: Bound

import QtQuick
import org.kde.plasma.plasmoid
import org.kde.plasma.workspace.dbus as DBus
import "zmkstate.js" as Zmk

PlasmoidItem {
    id: root

    DBus.DBusServiceWatcher {
        id: watcher

        busType: DBus.BusType.Session
        watchedService: "org.kde.zmkmonitor"
    }

    DaemonClient {
        id: daemon

        registered: watcher.registered
    }

    readonly property var view: Zmk.viewOf(daemon.state, daemon.registered, daemon.errorText)

    toolTipMainText: root.view.tooltipMain
    toolTipSubText: root.view.tooltipSub

    compactRepresentation: CompactRepresentation {
        view: root.view

        onActivated: root.expanded = !root.expanded
    }

    fullRepresentation: FullRepresentation {
        view: root.view
        client: daemon
    }
}
