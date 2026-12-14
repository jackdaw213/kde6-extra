/*
 * Layer tabs and layer actions. The selected tab is backend.currentLayer (an index).
 * Layer IDs are used by the daemon for renames; the actions here use indexes.
 */
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

RowLayout {
    id: bar

    required property var backend
    readonly property int count: bar.backend.layers.length
    readonly property bool writable: bar.backend.canWrite
    readonly property string currentName: bar.backend.currentLayer < bar.count
        ? bar.backend.layers[bar.backend.currentLayer].name : ""

    signal removeRequested()

    spacing: 6

    TabBar {
        id: tabs

        objectName: "layerTabs"
        Layout.fillWidth: true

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

    Button {
        objectName: "addLayerButton"
        text: "Add layer"
        enabled: bar.backend.canAddLayer
        onClicked: bar.backend.addLayer()
    }
    Button {
        objectName: "moveLeftButton"
        text: "Move left"
        enabled: bar.writable && bar.backend.currentLayer > 0
        onClicked: bar.backend.moveLayer(bar.backend.currentLayer, bar.backend.currentLayer - 1)
    }
    Button {
        objectName: "moveRightButton"
        text: "Move right"
        enabled: bar.writable && bar.backend.currentLayer < bar.count - 1
        onClicked: bar.backend.moveLayer(bar.backend.currentLayer, bar.backend.currentLayer + 1)
    }
    Button {
        objectName: "removeLayerButton"
        text: "Remove"
        enabled: bar.writable && bar.count > 1
        onClicked: bar.removeRequested()
    }
    TextField {
        id: nameField

        objectName: "layerNameField"
        Layout.preferredWidth: 150
        placeholderText: "Layer name"

        Binding {
            target: nameField
            property: "text"
            value: bar.currentName
        }
    }
    Label {
        objectName: "layerNameError"
        visible: text !== ""
        color: "#b00020"
        text: bar.backend.layerNameError(nameField.text)
    }
    Button {
        objectName: "renameButton"
        text: "Rename"
        enabled: bar.writable && nameField.text.trim() !== bar.currentName && bar.backend.layerNameError(nameField.text) === ""
        onClicked: bar.backend.renameLayer(bar.backend.currentLayer, nameField.text)
    }
}
