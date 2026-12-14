// The root item (main.qml) without plasmashell: it loads, and its tooltip shows the daemon
// as missing. The gate runs with a bus address that has no bus, so no daemon can answer.
import QtTest
import QtQuick

TestCase {
    name: "MainWiring"

    function test_root_loads_and_the_tooltip_reports_the_missing_daemon() {
        let comp = Qt.createComponent("../plasmoid/contents/ui/main.qml");
        verify(comp.status === Component.Ready, "load failed: " + comp.errorString());
        let root = comp.createObject(null);
        verify(root !== null, "create failed: " + comp.errorString());
        // qmllint disable missing-property
        compare(root.toolTipMainText, "ZMK keyboard");
        compare(root.toolTipSubText, "Daemon not running");
        verify(root.compactRepresentation !== null, "compact representation");
        verify(root.fullRepresentation !== null, "full representation");
        // qmllint enable missing-property
        root.destroy();
    }
}
