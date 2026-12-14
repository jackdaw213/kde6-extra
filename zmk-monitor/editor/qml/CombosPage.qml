/*
 * Combo page: the combo list on the left, the editor of one combo on the right. The editor picks
 * the keys on the keyboard drawing, sets the layers (none checked = all layers), the timeout, the
 * require-prior-idle time, the slow release and the output binding. Every value comes from
 * backend; every action calls a backend slot. Delete is confirmed by the window (deleteRequested).
 */
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: page

    required property var backend
    readonly property var draft: page.backend.comboDraft
    readonly property var output: page.backend.comboBinding

    objectName: "combosPage"

    signal deleteRequested(int index)

    RowLayout {
        anchors.fill: parent
        spacing: 8

        ColumnLayout {
            objectName: "comboListColumn"
            Layout.preferredWidth: 360
            Layout.fillHeight: true
            spacing: 6

            RowLayout {
                Layout.fillWidth: true

                Label {
                    Layout.fillWidth: true
                    font.bold: true
                    text: "Combos"
                }
                Label {
                    objectName: "comboCount"
                    text: page.backend.combos.length + " of " + page.backend.maxCombos
                }
            }
            Label {
                objectName: "combosUnavailable"
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                visible: !page.backend.combosSupported
                text: "This keyboard firmware has no combo editing."
            }
            ListView {
                id: comboList

                objectName: "comboList"
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: page.backend.combos
                ScrollBar.vertical: ScrollBar {}

                delegate: ItemDelegate {
                    id: row

                    required property var modelData

                    objectName: "comboRow"
                    width: comboList.width
                    highlighted: page.draft.active && page.draft.index === row.modelData.index
                    text: row.modelData.keys + "  \u2192  " + row.modelData.output
                    onClicked: page.backend.editCombo(row.modelData.index)
                    ToolTip.visible: hovered && row.modelData.outputTooltip !== ""
                    ToolTip.text: row.modelData.outputTooltip
                    ToolTip.delay: 400
                }
            }
            RowLayout {
                Layout.fillWidth: true

                Button {
                    objectName: "addComboButton"
                    text: "Add combo"
                    enabled: page.backend.canAddCombo
                    onClicked: page.backend.newCombo()
                }
                Button {
                    objectName: "deleteComboButton"
                    text: "Delete"
                    enabled: page.backend.canWrite && page.draft.active && !page.draft.isNew
                    onClicked: page.deleteRequested(page.draft.index)
                }
            }
        }

        ScrollView {
            id: editorScroll

            objectName: "comboEditor"
            visible: page.draft.active
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth

            ColumnLayout {
                width: editorScroll.availableWidth
                spacing: 8

                RowLayout {
                    Layout.fillWidth: true

                    Label {
                        objectName: "comboTitle"
                        Layout.fillWidth: true
                        font.bold: true
                        font.pixelSize: 16
                        text: page.draft.isNew ? "New combo" : "Combo " + page.draft.index
                    }
                    Button {
                        objectName: "saveComboButton"
                        text: "Save combo"
                        highlighted: true
                        enabled: page.backend.canWrite && page.draft.valid && page.output.valid
                        onClicked: page.backend.saveCombo()
                    }
                    Button {
                        objectName: "cancelComboButton"
                        text: "Cancel"
                        onClicked: page.backend.cancelCombo()
                    }
                }
                Label {
                    objectName: "comboErrors"
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    color: "#b00020"
                    visible: text !== ""
                    text: page.draft.errors.join("\n")
                }
                KeyboardBoard {
                    objectName: "comboBoard"
                    Layout.fillWidth: true
                    Layout.preferredHeight: 230
                    backend: page.backend
                    picked: page.draft.keyPositions
                    onKeyTapped: function (index) {
                        page.backend.toggleComboKey(index)
                    }
                }
                RowLayout {
                    Layout.fillWidth: true

                    Label {
                        objectName: "comboKeysLabel"
                        Layout.fillWidth: true
                        text: "Keys picked: " + page.draft.keyPositions.length
                            + " (2 to " + page.draft.maxKeys + ")"
                    }
                    Label {
                        text: "Key labels from layer"
                    }
                    ComboBox {
                        objectName: "comboLayerBox"
                        Layout.preferredWidth: 180
                        model: page.backend.layers
                        textRole: "name"
                        currentIndex: page.backend.currentLayer
                        onActivated: function (index) {
                            page.backend.selectLayer(index)
                        }
                    }
                }
                Label {
                    text: "Layers (none checked: the combo works on all layers)"
                }
                GridLayout {
                    Layout.fillWidth: true
                    columns: 4

                    Repeater {
                        model: page.draft.layers

                        CheckBox {
                            id: layerBox

                            required property var modelData

                            objectName: "comboLayer" + layerBox.modelData.id
                            text: layerBox.modelData.name
                            checked: layerBox.modelData.checked
                            onToggled: page.backend.toggleComboLayer(layerBox.modelData.id)
                        }
                    }
                }
                GridLayout {
                    Layout.fillWidth: true
                    columns: 2

                    Label {
                        text: "Timeout (ms, -1 = default)"
                    }
                    SpinBox {
                        objectName: "comboTimeout"
                        editable: true
                        from: page.draft.timeoutMin
                        to: page.draft.timeoutMax
                        value: page.draft.timeoutMs
                        onValueModified: page.backend.setComboTimeout(value)
                    }
                    Label {
                        text: "Require prior idle (ms, -1 = default)"
                    }
                    SpinBox {
                        objectName: "comboIdle"
                        editable: true
                        from: page.draft.timeoutMin
                        to: page.draft.timeoutMax
                        value: page.draft.requirePriorIdleMs
                        onValueModified: page.backend.setComboRequireIdle(value)
                    }
                    CheckBox {
                        objectName: "comboSlowRelease"
                        text: "Slow release"
                        checked: page.draft.slowRelease
                        onToggled: page.backend.setComboSlowRelease(checked)
                    }
                }
                Label {
                    text: "Output: the binding that the combo sends"
                }
                BindingPanel {
                    objectName: "comboBindingPanel"
                    Layout.fillWidth: true
                    backend: page.backend
                    draft: page.output
                    heading: "Output binding"
                    showApply: false
                    onBehaviorChosen: function (behaviorId) {
                        page.backend.setComboBehavior(behaviorId)
                    }
                    onParamChosen: function (slot, value) {
                        page.backend.setComboParam(slot, value)
                    }
                    onHidChosen: function (slot, usage, modifiers) {
                        page.backend.setComboHid(slot, usage, modifiers)
                    }
                }
            }
        }
    }
}
