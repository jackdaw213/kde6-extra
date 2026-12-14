/*
 * Key picker for a hidUsage parameter: a search list of keyboard and consumer usages, and
 * one checkbox per modifier. The value is the usage with the modifier bits (bits 24-31).
 * Each choice is reported as chosen(slot, usage, modifiers); the owner stores it.
 */
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: picker

    required property var backend
    required property var control

    signal chosen(int slot, int usage, int modifiers)

    spacing: 4

    Label {
        objectName: "hidCurrent"
        font.bold: true
        text: picker.control.label + ": " + (picker.control.text !== "" ? picker.control.text : "none")
    }
    TextField {
        id: search

        objectName: "hidSearch"
        Layout.fillWidth: true
        placeholderText: "Search keys, for example ctrl, f5, vol"
    }
    ListView {
        id: results

        objectName: "hidResults"
        Layout.fillWidth: true
        Layout.preferredHeight: 150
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
    GridLayout {
        Layout.fillWidth: true
        columns: 4

        Repeater {
            model: picker.backend.hidModifiers

            CheckBox {
                id: modifier

                required property var modelData

                objectName: "modifier" + modifier.modelData.bit
                text: modifier.modelData.name
                checked: (picker.control.hidMods & modifier.modelData.bit) !== 0
                onClicked: picker.chosen(
                    picker.control.slot,
                    picker.control.hidBase,
                    picker.control.hidMods ^ modifier.modelData.bit)
            }
        }
    }
}
