/*
 * ZMK keymap editor window. Every value and every action comes from "backend" (EditorBackend
 * in zmkeditor/backend.py). The window never talks to the daemon or the keyboard itself.
 */
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import org.kde.kirigami as Kirigami

ApplicationWindow {
    id: window

    required property var backend
    readonly property bool ready: window.backend.status === "ready"
    readonly property bool keymapPage: window.ready && window.backend.page === "keymap"
    readonly property string currentLayerName: window.backend.currentLayer < window.backend.layers.length
        ? window.backend.layers[window.backend.currentLayer].name : ""
    readonly property real panelWidth: Math.round(Math.min(360, Math.max(280, window.width * 0.3)))
    property bool closeConfirmed: false
    property bool closeAfterWrite: false
    property string notice: ""
    property int comboToDelete: -1

    objectName: "editorWindow"
    width: 1180
    height: 760
    minimumWidth: 640
    minimumHeight: 460
    visible: true
    title: "ZMK keymap" + (window.backend.unsaved ? " - unsaved changes" : "")
    Kirigami.Theme.colorSet: Kirigami.Theme.Window
    color: Kirigami.Theme.backgroundColor

    onClosing: function (close) {
        if (window.closeConfirmed || !window.backend.unsaved) {
            return
        }
        close.accepted = false
        closeDialog.open()
    }

    Connections {
        target: window.backend

        function onOperationDone(operation, ok, message) {
            if (!ok) {
                window.closeAfterWrite = false
                return
            }
            if (operation === "backup") {
                window.notice = message
            }
            if (window.closeAfterWrite && (operation === "save" || operation === "discard")) {
                window.closeAfterWrite = false
                window.closeConfirmed = true
                window.close()
            }
        }
    }

    Shortcut {
        sequence: "Ctrl+S"
        enabled: window.backend.canWrite && window.backend.unsaved
        onActivated: window.backend.saveChanges()
    }

    header: ToolBar {
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: Kirigami.Units.largeSpacing
            anchors.rightMargin: Kirigami.Units.smallSpacing
            spacing: Kirigami.Units.smallSpacing

            Kirigami.Icon {
                Layout.preferredWidth: Kirigami.Units.iconSizes.smallMedium
                Layout.preferredHeight: Kirigami.Units.iconSizes.smallMedium
                source: "input-keyboard"
            }
            Kirigami.Heading {
                objectName: "deviceLabel"
                level: 4
                elide: Text.ElideRight
                text: window.backend.deviceName !== "" ? window.backend.deviceName : "Keyboard"
            }
            Rectangle {
                Layout.preferredWidth: Kirigami.Units.smallSpacing
                Layout.preferredHeight: Kirigami.Units.smallSpacing
                Layout.leftMargin: Kirigami.Units.smallSpacing
                radius: width / 2
                color: window.backend.connected ? Kirigami.Theme.positiveTextColor : Kirigami.Theme.negativeTextColor
            }
            Label {
                objectName: "connectionLabel"
                text: window.backend.connected ? "Connected" : "Not connected"
            }

            Item {
                Layout.fillWidth: true
            }
            TabBar {
                id: pageTabs

                objectName: "pageTabs"
                visible: window.ready

                Binding {
                    target: pageTabs
                    property: "currentIndex"
                    value: window.backend.page === "combos" ? 1 : 0
                }

                onCurrentIndexChanged: window.backend.selectPage(pageTabs.currentIndex === 1 ? "combos" : "keymap")

                TabButton {
                    objectName: "keymapTab"
                    text: "Keymap"
                }
                TabButton {
                    objectName: "combosTab"
                    text: "Combos"
                    visible: window.backend.combosSupported
                }
            }
            Item {
                Layout.fillWidth: true
            }
            ToolButton {
                objectName: "reloadButton"
                icon.name: "view-refresh"
                enabled: window.backend.status !== "loading"
                onClicked: window.backend.reload()
                Accessible.name: "Reload"
                ToolTip.visible: hovered
                ToolTip.text: "Reload the keyboard data"
                ToolTip.delay: 500
            }
        }
    }

    footer: ToolBar {
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: Kirigami.Units.largeSpacing
            anchors.rightMargin: Kirigami.Units.smallSpacing
            spacing: Kirigami.Units.smallSpacing

            Kirigami.Icon {
                objectName: "unsavedIcon"
                Layout.preferredWidth: Kirigami.Units.iconSizes.small
                Layout.preferredHeight: Kirigami.Units.iconSizes.small
                source: window.backend.unsaved ? "dialog-warning" : "dialog-ok-apply"
            }
            Label {
                objectName: "unsavedLabel"
                font.bold: window.backend.unsaved
                color: window.backend.unsaved ? Kirigami.Theme.neutralTextColor : Kirigami.Theme.textColor
                text: window.backend.unsaved ? "Unsaved changes" : "No unsaved changes"
            }
            Label {
                objectName: "noticeLabel"
                Layout.fillWidth: true
                elide: Text.ElideRight
                color: Kirigami.Theme.positiveTextColor
                text: window.notice
            }
            Button {
                objectName: "backupButton"
                text: "Backup…"
                icon.name: "document-export"
                enabled: window.ready
                onClicked: backupDialog.open()
            }
            Button {
                objectName: "discardButton"
                text: "Discard…"
                icon.name: "edit-undo"
                enabled: window.backend.canWrite && window.backend.unsaved
                onClicked: discardDialog.open()
            }
            Button {
                objectName: "saveButton"
                text: "Save"
                icon.name: "document-save"
                highlighted: true
                enabled: window.backend.canWrite && window.backend.unsaved
                onClicked: window.backend.saveChanges()
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Kirigami.Units.largeSpacing
        spacing: Kirigami.Units.largeSpacing

        Kirigami.InlineMessage {
            objectName: "errorLabel"
            Layout.fillWidth: true
            type: Kirigami.MessageType.Error
            visible: text !== ""
            text: window.backend.errorText
        }
        LayerBar {
            objectName: "layerBar"
            visible: window.keymapPage
            Layout.fillWidth: true
            backend: window.backend
            onRemoveRequested: removeDialog.open()
            onRenameRequested: renameDialog.open()
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            ColumnLayout {
                objectName: "statusArea"
                anchors.centerIn: parent
                width: Math.min(parent.width - 4 * Kirigami.Units.largeSpacing, 520)
                spacing: Kirigami.Units.largeSpacing
                visible: !window.ready

                BusyIndicator {
                    objectName: "statusBusy"
                    Layout.alignment: Qt.AlignHCenter
                    visible: window.backend.status === "loading"
                    running: visible
                }
                Kirigami.PlaceholderMessage {
                    objectName: "statusPanel"
                    Layout.fillWidth: true
                    visible: !window.ready
                    icon.name: window.backend.status === "notConnected" ? "input-keyboard"
                        : window.backend.status === "loading" ? "" : "dialog-error"
                    text: window.backend.statusTitle
                    explanation: window.backend.statusText
                    helpfulAction: Kirigami.Action {
                        text: "Reload"
                        icon.name: "view-refresh"
                        enabled: window.backend.status !== "loading"
                        onTriggered: window.backend.reload()
                    }
                }
            }

            RowLayout {
                objectName: "editorRow"
                visible: window.keymapPage
                anchors.fill: parent
                spacing: Kirigami.Units.largeSpacing

                KeyboardBoard {
                    objectName: "board"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    backend: window.backend
                    selectedIndex: window.backend.selectedKey
                    onKeyTapped: function (index) {
                        window.backend.selectKey(index)
                    }
                }
                Kirigami.Card {
                    objectName: "bindingCard"
                    Layout.fillWidth: false
                    Layout.fillHeight: true
                    Layout.preferredWidth: window.panelWidth

                    contentItem: Item {
                        BindingPanel {
                            objectName: "bindingPanel"
                            anchors.fill: parent
                            anchors.margins: Kirigami.Units.largeSpacing
                            backend: window.backend
                            draft: window.backend.draft
                            heading: window.backend.draft.active
                                ? "Key " + window.backend.draft.keyIndex + " · " + window.currentLayerName
                                : "Key binding"
                            onBehaviorChosen: function (behaviorId) {
                                window.backend.setDraftBehavior(behaviorId)
                            }
                            onParamChosen: function (slot, value) {
                                window.backend.setDraftParam(slot, value)
                            }
                            onHidChosen: function (slot, usage, modifiers) {
                                window.backend.setDraftHid(slot, usage, modifiers)
                            }
                            onApplyRequested: window.backend.applyBinding()
                            onCloseRequested: window.backend.clearSelection()
                        }
                    }
                }
            }

            Loader {
                objectName: "combosLoader"
                active: window.ready && window.backend.page === "combos"
                visible: active
                anchors.fill: parent
                sourceComponent: combosComponent
            }
        }
    }

    Component {
        id: combosComponent

        CombosPage {
            backend: window.backend
            onDeleteRequested: function (index) {
                window.comboToDelete = index
                deleteComboDialog.open()
            }
        }
    }

    Dialog {
        id: renameDialog

        readonly property string nameError: window.backend.layerNameError(renameField.text)
        readonly property bool canRename: window.backend.canWrite
            && renameField.text.trim() !== window.currentLayerName
            && nameError === ""

        objectName: "renameDialog"
        title: "Rename layer"
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(420, window.width - 2 * Kirigami.Units.largeSpacing)
        onAboutToShow: {
            renameField.text = window.currentLayerName
            renameField.selectAll()
            renameField.forceActiveFocus()
        }
        onAccepted: window.backend.renameLayer(window.backend.currentLayer, renameField.text)

        footer: DialogButtonBox {
            Button {
                objectName: "renameConfirmButton"
                text: "Rename"
                icon.name: "dialog-ok-apply"
                enabled: renameDialog.canRename
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
            Button {
                text: "Cancel"
                icon.name: "window-close"
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
        }

        ColumnLayout {
            width: renameDialog.availableWidth
            spacing: Kirigami.Units.smallSpacing

            Label {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: "Layer name (up to " + window.backend.maxLayerNameLength + " characters)"
            }
            TextField {
                id: renameField

                objectName: "layerNameField"
                Layout.fillWidth: true
                placeholderText: "Layer name"
                onAccepted: if (renameDialog.canRename) {
                    renameDialog.accept()
                }
            }
            Label {
                objectName: "layerNameError"
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                visible: text !== ""
                color: Kirigami.Theme.negativeTextColor
                text: renameDialog.nameError
            }
        }
    }

    Dialog {
        id: deleteComboDialog

        objectName: "deleteComboDialog"
        title: "Delete combo"
        modal: true
        anchors.centerIn: Overlay.overlay
        standardButtons: Dialog.Yes | Dialog.No

        Label {
            text: "Delete combo " + window.comboToDelete + "? The keyboard removes it when you save."
        }

        onAccepted: window.backend.deleteCombo(window.comboToDelete)
    }

    Dialog {
        id: closeDialog

        objectName: "closeDialog"
        title: "Unsaved changes"
        modal: true
        anchors.centerIn: Overlay.overlay
        standardButtons: Dialog.Save | Dialog.Discard | Dialog.Cancel

        Label {
            text: "Save the changes to the keyboard before you close the editor?"
        }

        onAccepted: {
            window.closeAfterWrite = true
            window.backend.saveChanges()
        }
        onDiscarded: {
            window.closeAfterWrite = true
            window.backend.discardChanges()
        }
    }

    Dialog {
        id: discardDialog

        objectName: "discardDialog"
        title: "Discard changes"
        modal: true
        anchors.centerIn: Overlay.overlay
        standardButtons: Dialog.Discard | Dialog.Cancel

        Label {
            text: "Discard all changes that are not saved? The keyboard returns to its saved keymap."
        }

        onDiscarded: window.backend.discardChanges()
    }

    Dialog {
        id: removeDialog

        objectName: "removeDialog"
        title: "Remove layer"
        modal: true
        width: 420
        anchors.centerIn: Overlay.overlay
        standardButtons: Dialog.Yes | Dialog.No

        Label {
            width: removeDialog.availableWidth
            wrapMode: Text.WordWrap
            text: "Remove the layer \"" + window.currentLayerName + "\"? Its keys are lost when you save."
        }

        onAccepted: window.backend.removeLayer(window.backend.currentLayer)
    }

    FileDialog {
        id: backupDialog

        objectName: "backupDialog"
        title: "Save a keymap backup"
        fileMode: FileDialog.SaveFile
        nameFilters: ["JSON files (*.json)"]
        defaultSuffix: "json"
        onAccepted: window.backend.writeBackup(backupDialog.selectedFile.toString())
    }
}
