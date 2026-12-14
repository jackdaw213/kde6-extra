/*
 * Full (popup) representation: device, connection, battery bars, layer, unsaved flag,
 * the auto game layer switch, the game layer picker, the focus line and the editor button.
 *
 * Write controls: the control shows the user's choice at once. When the write call returns,
 * the control binds to the state again, so a refused write shows the daemon's value.
 */
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents
import "zmkstate.js" as Zmk

Item {
    id: full

    // The view from zmkstate.js viewOf().
    required property var view
    // The DaemonClient, or a test double with setAutoGame, setGameLayer and openEditor.
    required property var client

    // The colors of the tones. Tests pass a theme with known colors.
    property var theme: Kirigami.Theme
    readonly property var colors: Zmk.palette(full.theme)

    implicitWidth: Kirigami.Units.gridUnit * 22
    implicitHeight: column.implicitHeight + 2 * Kirigami.Units.largeSpacing

    function reportResult(result) {
        actionError.text = result.ok ? "" : result.text;
    }

    ColumnLayout {
        id: column

        anchors.fill: parent
        anchors.margins: Kirigami.Units.largeSpacing
        spacing: Kirigami.Units.smallSpacing

        RowLayout {
            Layout.fillWidth: true
            spacing: Kirigami.Units.smallSpacing

            Kirigami.Icon {
                implicitWidth: Kirigami.Units.iconSizes.medium
                implicitHeight: Kirigami.Units.iconSizes.medium
                source: "input-keyboard"
                opacity: full.view.connected ? 1 : 0.5
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0

                Kirigami.Heading {
                    objectName: "deviceName"
                    Layout.fillWidth: true
                    level: 3
                    text: full.view.deviceName
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                }

                PlasmaComponents.Label {
                    objectName: "connectionText"
                    Layout.fillWidth: true
                    text: full.view.connectionText
                    textFormat: Text.PlainText
                    color: Zmk.toneColor(full.view.connected ? "text" : "unknown", full.colors)
                }
            }
        }

        Kirigami.InlineMessage {
            objectName: "daemonMissing"
            Layout.fillWidth: true
            visible: !full.view.daemonRunning
            type: Kirigami.MessageType.Warning
            text: full.view.daemonDown
        }

        TextEdit {
            objectName: "daemonHint"
            Layout.fillWidth: true
            visible: !full.view.daemonRunning
            readOnly: true
            selectByMouse: true
            text: full.view.daemonHint
            textFormat: TextEdit.PlainText
            wrapMode: TextEdit.WordWrap
            color: Kirigami.Theme.textColor
        }

        Kirigami.InlineMessage {
            objectName: "daemonError"
            Layout.fillWidth: true
            visible: full.view.daemonRunning && full.view.error !== ""
            type: Kirigami.MessageType.Error
            text: "Daemon error: " + full.view.error
        }

        BatteryBar {
            objectName: "leftBattery"
            Layout.fillWidth: true
            label: "Left (central)"
            colors: full.colors
            valueText: full.view.leftText
            percent: full.view.leftPercent
            tone: full.view.leftTone
        }

        BatteryBar {
            objectName: "rightBattery"
            Layout.fillWidth: true
            label: "Right"
            colors: full.colors
            valueText: full.view.rightText
            percent: full.view.rightPercent
            tone: full.view.rightTone
        }

        PlasmaComponents.Label {
            objectName: "layerText"
            Layout.fillWidth: true
            text: "Layer: " + full.view.layerText
            textFormat: Text.PlainText
        }

        Kirigami.InlineMessage {
            objectName: "unsavedWarning"
            Layout.fillWidth: true
            visible: full.view.unsaved
            type: Kirigami.MessageType.Warning
            text: "Unsaved changes: the keyboard does not keep them until they are saved."
        }

        PlasmaComponents.Label {
            objectName: "focusText"
            Layout.fillWidth: true
            visible: full.view.hasFocus
            text: full.view.focusText
            textFormat: Text.PlainText
            wrapMode: Text.WordWrap
        }

        Kirigami.Separator {
            Layout.fillWidth: true
        }

        RowLayout {
            Layout.fillWidth: true

            PlasmaComponents.Label {
                Layout.fillWidth: true
                text: "Auto game layer"
                textFormat: Text.PlainText
            }

            PlasmaComponents.Switch {
                id: autoSwitch

                objectName: "autoGameSwitch"
                checked: full.view.autoGameEnabled
                onToggled: full.client.setAutoGame(autoSwitch.checked, function (result) {
                    full.reportResult(result);
                    autoSwitch.checked = Qt.binding(function () {
                        return full.view.autoGameEnabled;
                    });
                })
            }
        }

        RowLayout {
            Layout.fillWidth: true

            PlasmaComponents.Label {
                Layout.fillWidth: true
                text: "Game layer"
                textFormat: Text.PlainText
            }

            QQC2.ComboBox {
                id: gameCombo

                objectName: "gameLayerCombo"
                enabled: full.view.layerChoices.length > 0
                model: full.view.layerChoices
                textRole: "label"
                currentIndex: full.view.gameLayerIndex
                onActivated: index => {
                    const choice = full.view.layerChoices[index];
                    full.client.setGameLayer(choice.id, function (result) {
                        full.reportResult(result);
                        gameCombo.currentIndex = Qt.binding(function () {
                            return full.view.gameLayerIndex;
                        });
                    });
                }
            }
        }

        PlasmaComponents.Button {
            objectName: "editButton"
            Layout.alignment: Qt.AlignRight
            text: "Edit keymap…"
            onClicked: full.client.openEditor(function (result) {
                full.reportResult(result);
            })
        }

        PlasmaComponents.Label {
            id: actionError

            objectName: "actionError"
            Layout.fillWidth: true
            visible: text !== ""
            color: full.colors.critical
            textFormat: Text.PlainText
            wrapMode: Text.WordWrap
        }
    }
}
