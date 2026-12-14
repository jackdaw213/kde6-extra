/*
 * Binding editor for the selected key. The inputs come from backend.draft: one behavior list and
 * one input per parameter, chosen by the behavior metadata. Apply sends SetBinding.
 */
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Pane {
    id: panel

    required property var backend
    readonly property var draft: panel.backend.draft

    ColumnLayout {
        anchors.fill: parent
        spacing: 8

        Label {
            objectName: "panelTitle"
            font.bold: true
            font.pixelSize: 16
            text: "Key " + panel.draft.keyIndex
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
                panel.backend.setDraftBehavior(panel.backend.behaviorChoices[index].id)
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
                        panel.backend.setDraftParam(row.modelData.slot, row.modelData.options[index].value)
                    }
                }
                SpinBox {
                    objectName: "rangeBox" + row.modelData.slot
                    visible: row.modelData.kind === "range"
                    Layout.fillWidth: true
                    from: row.modelData.minimum
                    to: row.modelData.maximum
                    value: row.modelData.value
                    onValueModified: panel.backend.setDraftParam(row.modelData.slot, value)
                }
                HidPicker {
                    objectName: "hidPicker" + row.modelData.slot
                    visible: row.modelData.kind === "hidUsage"
                    Layout.fillWidth: true
                    backend: panel.backend
                    control: row.modelData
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
            Layout.fillWidth: true

            Button {
                objectName: "applyButton"
                text: "Apply"
                highlighted: true
                enabled: panel.backend.canWrite && panel.draft.valid
                onClicked: panel.backend.applyBinding()
            }
            Button {
                objectName: "closeEditorButton"
                text: "Close"
                onClicked: panel.backend.clearSelection()
            }
        }
    }
}
