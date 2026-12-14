/*
 * Key picker for a hidUsage parameter: a search list of keyboard and consumer usages, and one box per
 * modifier in a grid (Ctrl, Shift, Alt, GUI for the left and the right side). The value is the usage
 * with the modifier bits (bits 24-31). Each choice is reported as chosen(slot, usage, modifiers); the
 * owner stores it.
 */
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

ColumnLayout {
    id: picker

    required property var backend
    required property var control

    signal chosen(int slot, int usage, int modifiers)

    readonly property var modifierColumns: ["Ctrl", "Shift", "Alt", "GUI"]

    spacing: Kirigami.Units.smallSpacing

    Label {
        objectName: "hidCurrent"
        Layout.fillWidth: true
        elide: Text.ElideRight
        color: Kirigami.Theme.disabledTextColor
        text: "Current: " + (picker.control.text !== "" ? picker.control.text : "none")
    }
    Kirigami.SearchField {
        id: search

        objectName: "hidSearch"
        Layout.fillWidth: true
        placeholderText: "Search keys…"
    }
    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: 168
        radius: 4
        Kirigami.Theme.colorSet: Kirigami.Theme.View
        color: Kirigami.Theme.backgroundColor
        border.width: 1
        border.color: Qt.alpha(Kirigami.Theme.textColor, 0.25)

        ListView {
            id: results

            objectName: "hidResults"
            anchors.fill: parent
            anchors.margins: 2
            clip: true
            model: picker.backend.hidItems(search.text, picker.control.keyboardMax, picker.control.consumerMax)
            ScrollBar.vertical: ScrollBar {}

            delegate: ItemDelegate {
                id: entry

                required property var modelData

                width: results.width
                text: entry.modelData.label + "  (" + entry.modelData.name + ")"
                highlighted: entry.modelData.value === picker.control.hidBase
                onClicked: picker.chosen(picker.control.slot, entry.modelData.value, picker.control.hidMods)
            }
        }
        Label {
            objectName: "hidNoMatch"
            anchors.centerIn: parent
            visible: results.count === 0
            color: Kirigami.Theme.disabledTextColor
            text: "No key matches"
        }
    }

    GridLayout {
        id: modifiers

        Layout.fillWidth: true
        columns: 5
        rowSpacing: Kirigami.Units.smallSpacing
        columnSpacing: Kirigami.Units.smallSpacing

        Label {
            Layout.row: 0
            Layout.column: 0
        }
        Repeater {
            model: picker.modifierColumns

            Label {
                required property var modelData
                required property int index

                Layout.row: 0
                Layout.column: index + 1
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter
                font: Kirigami.Theme.smallFont
                color: Kirigami.Theme.disabledTextColor
                text: modelData
            }
        }
        Repeater {
            model: picker.backend.hidModifiers

            CheckBox {
                id: modifier

                required property var modelData

                objectName: "modifier" + modifier.modelData.bit
                Layout.row: modifier.modelData.side === "Left" ? 1 : 2
                Layout.column: picker.modifierColumns.indexOf(modifier.modelData.modifier) + 1
                Layout.alignment: Qt.AlignHCenter
                Accessible.name: modifier.modelData.name
                ToolTip.visible: hovered
                ToolTip.text: modifier.modelData.name
                ToolTip.delay: 500
                checked: (picker.control.hidMods & modifier.modelData.bit) !== 0
                onClicked: picker.chosen(
                    picker.control.slot,
                    picker.control.hidBase,
                    picker.control.hidMods ^ modifier.modelData.bit)
            }
        }
        Label {
            Layout.row: 1
            Layout.column: 0
            font: Kirigami.Theme.smallFont
            color: Kirigami.Theme.disabledTextColor
            text: "Left"
        }
        Label {
            Layout.row: 2
            Layout.column: 0
            font: Kirigami.Theme.smallFont
            color: Kirigami.Theme.disabledTextColor
            text: "Right"
        }
    }
}
