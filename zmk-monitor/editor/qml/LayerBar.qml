/*
 * Layer tabs (left) and the layer actions (right, icon buttons with tooltips). The selected tab is
 * backend.currentLayer (an index). Layer IDs are used by the daemon for renames; the actions here
 * use indexes. Rename and remove ask the window (renameRequested, removeRequested): the window owns
 * the dialogs.
 */
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

RowLayout {
    id: bar

    required property var backend
    readonly property int count: bar.backend.layers.length
    readonly property bool writable: bar.backend.canWrite

    signal removeRequested()
    signal renameRequested()

    spacing: Kirigami.Units.smallSpacing

    // The tab bar is made only when a layer exists: the Qt style cannot size an empty tab bar.
    Loader {
        id: tabsLoader

        Layout.fillWidth: true
        active: bar.count > 0
        sourceComponent: TabBar {
            id: tabs

            objectName: "layerTabs"
            width: tabsLoader.width

            Binding {
                target: tabs
                property: "currentIndex"
                value: bar.backend.currentLayer
            }

            onCurrentIndexChanged: bar.backend.selectLayer(tabs.currentIndex)

            Repeater {
                model: bar.backend.layers

                TabButton {
                    id: tab

                    required property var modelData

                    objectName: "layerTab"
                    text: tab.modelData.name
                }
            }
        }
    }

    ToolButton {
        objectName: "addLayerButton"
        icon.name: "list-add"
        enabled: bar.backend.canAddLayer
        onClicked: bar.backend.addLayer()
        Accessible.name: "Add layer"
        ToolTip.visible: hovered
        ToolTip.text: "Add layer"
        ToolTip.delay: 500
    }
    ToolButton {
        objectName: "moveLeftButton"
        icon.name: "go-previous"
        enabled: bar.writable && bar.backend.currentLayer > 0
        onClicked: bar.backend.moveLayer(bar.backend.currentLayer, bar.backend.currentLayer - 1)
        Accessible.name: "Move layer left"
        ToolTip.visible: hovered
        ToolTip.text: "Move layer left"
        ToolTip.delay: 500
    }
    ToolButton {
        objectName: "moveRightButton"
        icon.name: "go-next"
        enabled: bar.writable && bar.backend.currentLayer < bar.count - 1
        onClicked: bar.backend.moveLayer(bar.backend.currentLayer, bar.backend.currentLayer + 1)
        Accessible.name: "Move layer right"
        ToolTip.visible: hovered
        ToolTip.text: "Move layer right"
        ToolTip.delay: 500
    }
    ToolButton {
        objectName: "renameButton"
        icon.name: "edit-rename"
        enabled: bar.writable
        onClicked: bar.renameRequested()
        Accessible.name: "Rename layer"
        ToolTip.visible: hovered
        ToolTip.text: "Rename layer"
        ToolTip.delay: 500
    }
    ToolButton {
        objectName: "removeLayerButton"
        icon.name: "edit-delete"
        enabled: bar.writable && bar.count > 1
        onClicked: bar.removeRequested()
        Accessible.name: "Remove layer"
        ToolTip.visible: hovered
        ToolTip.text: "Remove layer"
        ToolTip.delay: 500
    }
}
