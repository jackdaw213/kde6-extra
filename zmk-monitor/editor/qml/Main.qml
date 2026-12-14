/*
 * ZMK keymap editor window. Every value and every action comes from "backend" (EditorBackend
 * in zmkeditor/backend.py). The window never talks to the daemon or the keyboard itself.
 */
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

ApplicationWindow {
    id: window

    required property var backend
    readonly property bool ready: window.backend.status === "ready"
    readonly property string currentLayerName: window.backend.currentLayer < window.backend.layers.length
        ? window.backend.layers[window.backend.currentLayer].name : ""
    property bool closeConfirmed: false
    property bool closeAfterWrite: false
    property string notice: ""
    property int comboToDelete: -1

    objectName: "editorWindow"
    width: 1180
    height: 720
    minimumWidth: 640
    minimumHeight: 460
    visible: true
    title: "ZMK keymap" + (window.backend.unsaved ? " - unsaved changes" : "")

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
            spacing: 12

            Label {
                objectName: "deviceLabel"
                font.bold: true
                text: window.backend.deviceName !== "" ? "Keyboard: " + window.backend.deviceName : "Keyboard"
            }
            Label {
                objectName: "connectionLabel"
                text: window.backend.connected ? "Connected" : "Not connected"
            }
            TabBar {
                id: pageTabs

                objectName: "pageTabs"
                Layout.preferredWidth: 220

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
            Button {
                objectName: "reloadButton"
                text: "Reload"
                enabled: window.backend.status !== "loading"
                onClicked: window.backend.reload()
            }
        }
    }

    footer: ToolBar {
        RowLayout {
            anchors.fill: parent
            spacing: 8

            Label {
                objectName: "unsavedLabel"
                font.bold: window.backend.unsaved
                text: window.backend.unsaved ? "Unsaved changes" : "No unsaved changes"
            }
            Label {
                objectName: "errorLabel"
                Layout.fillWidth: true
                elide: Text.ElideRight
                color: "#b00020"
                text: window.backend.errorText !== "" ? window.backend.errorText : window.notice
            }
            Button {
                objectName: "backupButton"
                text: "Backup..."
                enabled: window.ready
                onClicked: backupDialog.open()
            }
            Button {
                objectName: "discardButton"
                text: "Discard..."
                enabled: window.backend.canWrite && window.backend.unsaved
                onClicked: discardDialog.open()
            }
            Button {
                objectName: "saveButton"
                text: "Save"
                highlighted: true
                enabled: window.backend.canWrite && window.backend.unsaved
                onClicked: window.backend.saveChanges()
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 8
        spacing: 8

        ColumnLayout {
            objectName: "statusPanel"
            visible: !window.ready
            Layout.fillWidth: true
            Layout.fillHeight: true

            Item {
                Layout.fillHeight: true
            }
            Label {
                objectName: "statusTitle"
                Layout.alignment: Qt.AlignHCenter
                font.pixelSize: 20
                font.bold: true
                text: window.backend.statusTitle
            }
            Label {
                objectName: "statusText"
                Layout.alignment: Qt.AlignHCenter
                Layout.maximumWidth: 520
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                text: window.backend.statusText
            }
            Button {
                objectName: "statusReload"
                Layout.alignment: Qt.AlignHCenter
                text: "Reload"
                enabled: window.backend.status !== "loading"
                onClicked: window.backend.reload()
            }
            Item {
                Layout.fillHeight: true
            }
        }

        LayerBar {
            objectName: "layerBar"
            visible: window.ready && window.backend.page === "keymap"
            Layout.fillWidth: true
            backend: window.backend
            onRemoveRequested: removeDialog.open()
        }

        RowLayout {
            objectName: "editorRow"
            visible: window.ready && window.backend.page === "keymap"
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 8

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
            BindingPanel {
                objectName: "bindingPanel"
                visible: window.backend.draft.active
                Layout.preferredWidth: 340
                Layout.fillHeight: true
                backend: window.backend
                draft: window.backend.draft
                heading: "Key " + window.backend.draft.keyIndex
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

        Loader {
            objectName: "combosLoader"
            active: window.ready && window.backend.page === "combos"
            visible: active
            Layout.fillWidth: true
            Layout.fillHeight: true
            sourceComponent: combosComponent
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
