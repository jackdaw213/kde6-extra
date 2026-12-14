/*
 * Combo page: a card with the combo list (one row per combo) and, beside it, the editor card of one
 * combo. The editor picks the keys on the keyboard drawing, sets the layers (none checked = all
 * layers), the timing and the output binding. Every value comes from backend; every action calls a
 * backend slot. Delete is confirmed by the window (deleteRequested).
 */
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Item {
    id: page

    required property var backend
    readonly property var draft: page.backend.comboDraft
    readonly property var output: page.backend.comboBinding
    readonly property real editorWidth: Math.round(Math.min(520, Math.max(360, page.width * 0.42)))

    objectName: "combosPage"

    signal deleteRequested(int index)

    RowLayout {
        anchors.fill: parent
        spacing: Kirigami.Units.largeSpacing

        Kirigami.Card {
            objectName: "comboListCard"
            Layout.fillWidth: true
            Layout.fillHeight: true

            contentItem: Item {
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: Kirigami.Units.largeSpacing
                    spacing: Kirigami.Units.smallSpacing

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Kirigami.Units.smallSpacing

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 0

                            Kirigami.Heading {
                                Layout.fillWidth: true
                                level: 3
                                elide: Text.ElideRight
                                text: "Combos"
                            }
                            Label {
                                objectName: "comboCount"
                                color: Kirigami.Theme.disabledTextColor
                                text: page.backend.combos.length + " of " + page.backend.maxCombos + " combos"
                            }
                        }
                        Button {
                            objectName: "addComboButton"
                            text: "Add combo"
                            icon.name: "list-add"
                            enabled: page.backend.canAddCombo
                            onClicked: page.backend.newCombo()
                        }
                    }
                    Kirigami.InlineMessage {
                        objectName: "combosUnavailable"
                        Layout.fillWidth: true
                        visible: !page.backend.combosSupported
                        text: "This keyboard firmware has no combo editing."
                    }
                    Kirigami.PlaceholderMessage {
                        objectName: "comboEmpty"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        visible: page.backend.combosSupported && page.backend.combos.length === 0
                        icon.name: "input-keyboard"
                        text: "No combos yet"
                        explanation: "A combo sends one binding when you press two or more keys together."
                        helpfulAction: Kirigami.Action {
                            text: "Add combo"
                            icon.name: "list-add"
                            enabled: page.backend.canAddCombo
                            onTriggered: page.backend.newCombo()
                        }
                    }
                    ListView {
                        id: comboList

                        objectName: "comboList"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        visible: count > 0
                        clip: true
                        spacing: Kirigami.Units.smallSpacing
                        model: page.backend.combos
                        ScrollBar.vertical: ScrollBar {}

                        delegate: Rectangle {
                            id: row

                            required property var modelData

                            readonly property bool editing: page.draft.active && page.draft.index === row.modelData.index

                            objectName: "comboRow"
                            width: comboList.width - Kirigami.Units.smallSpacing
                            implicitHeight: rowContent.implicitHeight + 2 * Kirigami.Units.smallSpacing
                            radius: 6
                            Kirigami.Theme.colorSet: Kirigami.Theme.View
                            color: row.editing ? Qt.alpha(Kirigami.Theme.highlightColor, 0.18)
                                : rowHover.hovered ? Qt.alpha(Kirigami.Theme.textColor, 0.06)
                                : Kirigami.Theme.backgroundColor
                            border.width: 1
                            border.color: row.editing ? Kirigami.Theme.highlightColor
                                : Qt.alpha(Kirigami.Theme.textColor, 0.2)

                            MouseArea {
                                anchors.fill: parent
                                onClicked: page.backend.editCombo(row.modelData.index)
                            }
                            HoverHandler {
                                id: rowHover
                            }
                            RowLayout {
                                id: rowContent

                                anchors.fill: parent
                                anchors.margins: Kirigami.Units.smallSpacing
                                spacing: Kirigami.Units.smallSpacing

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: Kirigami.Units.smallSpacing

                                    Flow {
                                        Layout.fillWidth: true
                                        spacing: Kirigami.Units.smallSpacing

                                        Repeater {
                                            model: row.modelData.keyChips

                                            delegate: RowLayout {
                                                id: keyItem

                                                required property string modelData
                                                required property int index

                                                spacing: Kirigami.Units.smallSpacing

                                                Label {
                                                    visible: keyItem.index > 0
                                                    color: Kirigami.Theme.disabledTextColor
                                                    text: "+"
                                                }
                                                KeyChip {
                                                    text: keyItem.modelData
                                                }
                                            }
                                        }
                                    }
                                    RowLayout {
                                        spacing: Kirigami.Units.smallSpacing

                                        Label {
                                            color: Kirigami.Theme.disabledTextColor
                                            text: "\u2192"
                                        }
                                        KeyChip {
                                            objectName: "comboOutput"
                                            text: row.modelData.output
                                            highlighted: true
                                            ToolTip.visible: outputHover.hovered && row.modelData.outputTooltip !== ""
                                            ToolTip.text: row.modelData.outputTooltip
                                            ToolTip.delay: 400

                                            HoverHandler {
                                                id: outputHover
                                            }
                                        }
                                    }
                                    Label {
                                        Layout.fillWidth: true
                                        wrapMode: Text.WordWrap
                                        color: Kirigami.Theme.disabledTextColor
                                        font: Kirigami.Theme.smallFont
                                        text: "Layers: " + row.modelData.layers
                                            + "  \u00b7  Timeout: " + row.modelData.timeout
                                            + (row.modelData.slowRelease ? "  \u00b7  Slow release" : "")
                                    }
                                }
                                ToolButton {
                                    objectName: "rowEditButton"
                                    icon.name: "document-edit"
                                    Accessible.name: "Edit combo"
                                    ToolTip.visible: hovered
                                    ToolTip.text: "Edit combo"
                                    ToolTip.delay: 500
                                    onClicked: page.backend.editCombo(row.modelData.index)
                                }
                                ToolButton {
                                    objectName: "rowDeleteButton"
                                    icon.name: "edit-delete"
                                    enabled: page.backend.canWrite
                                    Accessible.name: "Delete combo"
                                    ToolTip.visible: hovered
                                    ToolTip.text: "Delete combo"
                                    ToolTip.delay: 500
                                    onClicked: page.deleteRequested(row.modelData.index)
                                }
                            }
                        }
                    }
                }
            }
        }

        Kirigami.Card {
            objectName: "comboEditorCard"
            visible: page.draft.active
            Layout.fillWidth: false
            Layout.fillHeight: true
            Layout.preferredWidth: page.editorWidth

            contentItem: Item {
                ScrollView {
                    id: editorScroll

                    objectName: "comboEditor"
                    visible: page.draft.active
                    anchors.fill: parent
                    anchors.margins: Kirigami.Units.largeSpacing
                    contentWidth: availableWidth
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

                    ColumnLayout {
                        width: editorScroll.availableWidth
                        spacing: Kirigami.Units.smallSpacing

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Kirigami.Units.smallSpacing

                            Kirigami.Heading {
                                objectName: "comboTitle"
                                Layout.fillWidth: true
                                level: 3
                                elide: Text.ElideRight
                                text: page.draft.isNew ? "New combo" : "Combo " + page.draft.index
                            }
                            Button {
                                objectName: "cancelComboButton"
                                text: "Cancel"
                                icon.name: "window-close"
                                onClicked: page.backend.cancelCombo()
                            }
                            Button {
                                objectName: "saveComboButton"
                                text: "Save combo"
                                icon.name: "document-save"
                                highlighted: true
                                enabled: page.backend.canWrite && page.draft.valid && page.output.valid
                                onClicked: page.backend.saveCombo()
                            }
                        }
                        Kirigami.InlineMessage {
                            objectName: "comboErrors"
                            Layout.fillWidth: true
                            type: Kirigami.MessageType.Error
                            visible: text !== ""
                            text: page.draft.errors.join("\n")
                        }

                        SectionLabel {
                            text: "Trigger keys"
                        }
                        Label {
                            objectName: "comboKeysLabel"
                            Layout.fillWidth: true
                            color: Kirigami.Theme.disabledTextColor
                            text: "Keys picked: " + page.draft.keyPositions.length
                                + " (2 to " + page.draft.maxKeys + ")"
                        }
                        KeyboardBoard {
                            objectName: "comboBoard"
                            Layout.fillWidth: true
                            Layout.preferredHeight: 200
                            backend: page.backend
                            picked: page.draft.keyPositions
                            onKeyTapped: function (index) {
                                page.backend.toggleComboKey(index)
                            }
                        }
                        SectionLabel {
                            text: "Key labels from layer"
                        }
                        ComboBox {
                            objectName: "comboLayerBox"
                            Layout.fillWidth: true
                            model: page.backend.layers
                            textRole: "name"
                            currentIndex: page.backend.currentLayer
                            onActivated: function (index) {
                                page.backend.selectLayer(index)
                            }
                        }

                        SectionLabel {
                            text: "Layers (none checked: all layers)"
                        }
                        GridLayout {
                            Layout.fillWidth: true
                            columns: 2
                            rowSpacing: 0

                            Repeater {
                                model: page.draft.layers

                                CheckBox {
                                    id: layerBox

                                    required property var modelData

                                    objectName: "comboLayer" + layerBox.modelData.id
                                    Layout.fillWidth: true
                                    text: layerBox.modelData.name
                                    checked: layerBox.modelData.checked
                                    onToggled: page.backend.toggleComboLayer(layerBox.modelData.id)
                                }
                            }
                        }

                        SectionLabel {
                            text: "Timing (-1 = default)"
                        }
                        GridLayout {
                            Layout.fillWidth: true
                            columns: 2
                            columnSpacing: Kirigami.Units.smallSpacing
                            rowSpacing: Kirigami.Units.smallSpacing

                            Label {
                                text: "Timeout (ms)"
                            }
                            SpinBox {
                                objectName: "comboTimeout"
                                Layout.fillWidth: true
                                editable: true
                                from: page.draft.timeoutMin
                                to: page.draft.timeoutMax
                                value: page.draft.timeoutMs
                                onValueModified: page.backend.setComboTimeout(value)
                            }
                            Label {
                                text: "Require prior idle (ms)"
                            }
                            SpinBox {
                                objectName: "comboIdle"
                                Layout.fillWidth: true
                                editable: true
                                from: page.draft.timeoutMin
                                to: page.draft.timeoutMax
                                value: page.draft.requirePriorIdleMs
                                onValueModified: page.backend.setComboRequireIdle(value)
                            }
                            CheckBox {
                                objectName: "comboSlowRelease"
                                Layout.columnSpan: 2
                                text: "Slow release"
                                checked: page.draft.slowRelease
                                onToggled: page.backend.setComboSlowRelease(checked)
                            }
                        }

                        SectionLabel {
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

                        Button {
                            objectName: "deleteComboButton"
                            Layout.alignment: Qt.AlignLeft
                            Layout.topMargin: Kirigami.Units.smallSpacing
                            text: "Delete combo"
                            icon.name: "edit-delete"
                            enabled: page.backend.canWrite && page.draft.active && !page.draft.isNew
                            onClicked: page.deleteRequested(page.draft.index)
                        }
                    }
                }
            }
        }
    }
}
