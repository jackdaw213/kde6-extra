/*
 * Binding editor for one draft: a behavior list and one input per parameter, chosen by the
 * behavior metadata. The keymap shows backend.draft (a key), the combo editor shows the output
 * binding of a combo. The panel only reports the user's choices as signals; the owner calls the
 * backend slot for its draft. Apply and Close are shown only when showApply is true.
 */
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Pane {
    id: panel

    required property var backend
    required property var draft
    required property string heading
    property bool showApply: true

    signal behaviorChosen(int behaviorId)
    signal paramChosen(int slot, int value)
    signal hidChosen(int slot, int usage, int modifiers)
    signal applyRequested()
    signal closeRequested()

    ColumnLayout {
        anchors.fill: parent
        spacing: 8

        Label {
            objectName: "panelTitle"
            font.bold: true
            font.pixelSize: 16
            text: panel.heading
        }
        Label {
            text: "Behavior"
        }
        ComboBox {
            id: behaviorBox

            objectName: "behaviorBox"
            Layout.fillWidth: true
            model: panel.backend.behaviorChoices
            textRole: "name"
            currentIndex: panel.draft.behaviorIndex
            onActivated: function (index) {
                panel.behaviorChosen(panel.backend.behaviorChoices[index].id)
            }
        }

        Repeater {
            model: panel.draft.controls

            delegate: ColumnLayout {
                id: row

                required property var modelData

                objectName: "parameter" + row.modelData.slot
                Layout.fillWidth: true
                spacing: 4
                visible: row.modelData.kind !== "none"

                Label {
                    font.bold: true
                    text: row.modelData.kind === "unknown"
                        ? "Parameter " + row.modelData.slot + " (this editor cannot write it)"
                        : row.modelData.label
                }
                ComboBox {
                    objectName: "choiceBox" + row.modelData.slot
                    visible: row.modelData.kind === "constant" || row.modelData.kind === "layerId"
                    Layout.fillWidth: true
                    model: row.modelData.options
                    textRole: "name"
                    currentIndex: row.modelData.index
                    onActivated: function (index) {
                        panel.paramChosen(row.modelData.slot, row.modelData.options[index].value)
                    }
                }
                SpinBox {
                    objectName: "rangeBox" + row.modelData.slot
                    visible: row.modelData.kind === "range"
                    Layout.fillWidth: true
                    from: row.modelData.minimum
                    to: row.modelData.maximum
                    value: row.modelData.value
                    onValueModified: panel.paramChosen(row.modelData.slot, value)
                }
                HidPicker {
                    objectName: "hidPicker" + row.modelData.slot
                    visible: row.modelData.kind === "hidUsage"
                    Layout.fillWidth: true
                    backend: panel.backend
                    control: row.modelData
                    onChosen: function (slot, usage, modifiers) {
                        panel.hidChosen(slot, usage, modifiers)
                    }
                }
            }
        }

        Label {
            objectName: "draftErrors"
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            color: "#b00020"
            visible: text !== ""
            text: panel.draft.errors.join("\n")
        }

        Item {
            Layout.fillHeight: true
        }

        RowLayout {
            objectName: "applyRow"
            visible: panel.showApply
            Layout.fillWidth: true

            Button {
                objectName: "applyButton"
                text: "Apply"
                highlighted: true
                enabled: panel.backend.canWrite && panel.draft.valid
                onClicked: panel.applyRequested()
            }
            Button {
                objectName: "closeEditorButton"
                text: "Close"
                onClicked: panel.closeRequested()
            }
        }
    }
}
