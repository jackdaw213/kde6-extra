/*
 * Binding editor for one draft: a behavior list and one input per parameter, chosen by the behavior
 * metadata. The keymap shows backend.draft (a key) in a side card; the combo editor shows the output
 * binding of a combo. The panel only reports the user's choices as signals; the owner calls the
 * backend slot for its draft.
 *
 * The body scrolls when the panel is shorter than its content. With showApply, the panel shows a
 * placeholder while no key is drawn (draft inactive) and the Apply and Close buttons at the bottom.
 */
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Item {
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

    implicitHeight: content.implicitHeight

    ColumnLayout {
        id: content

        anchors.fill: parent
        spacing: Kirigami.Units.smallSpacing

        Kirigami.Heading {
            objectName: "panelTitle"
            visible: panel.showApply
            Layout.fillWidth: true
            level: 3
            elide: Text.ElideRight
            text: panel.heading
        }

        Kirigami.PlaceholderMessage {
            objectName: "panelPlaceholder"
            visible: panel.showApply && !panel.draft.active
            Layout.fillWidth: true
            Layout.fillHeight: true
            icon.name: "input-keyboard"
            text: "Click a key to change it"
        }

        ScrollView {
            id: scroll

            objectName: "panelScroll"
            visible: panel.draft.active
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

            ColumnLayout {
                width: scroll.availableWidth
                spacing: Kirigami.Units.smallSpacing

                SectionLabel {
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
                        Layout.topMargin: Kirigami.Units.smallSpacing
                        spacing: Kirigami.Units.smallSpacing
                        visible: row.modelData.kind !== "none"

                        SectionLabel {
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

                Kirigami.InlineMessage {
                    objectName: "draftErrors"
                    Layout.fillWidth: true
                    Layout.topMargin: Kirigami.Units.smallSpacing
                    type: Kirigami.MessageType.Error
                    visible: text !== ""
                    text: panel.draft.errors.join("\n")
                }
            }
        }

        RowLayout {
            objectName: "applyRow"
            visible: panel.showApply
            Layout.fillWidth: true
            Layout.topMargin: Kirigami.Units.smallSpacing
            spacing: Kirigami.Units.smallSpacing

            Item {
                Layout.fillWidth: true
            }
            Button {
                objectName: "closeEditorButton"
                text: "Close"
                icon.name: "window-close"
                enabled: panel.draft.active
                onClicked: panel.closeRequested()
            }
            Button {
                objectName: "applyButton"
                text: "Apply"
                icon.name: "dialog-ok-apply"
                highlighted: true
                enabled: panel.backend.canWrite && panel.draft.valid
                onClicked: panel.applyRequested()
            }
        }
    }
}
