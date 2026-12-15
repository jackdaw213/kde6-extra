/*
 * Full (popup) representation. Top to bottom: the header (device, connection, and the
 * "Edit keymap…" button at the right end of the same row), the battery bars, the Bluetooth
 * profiles and the output, the layer, the unsaved flag, the focus line, the auto game layer
 * switch and the game layer picker.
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

    // Width of the caption column of the rows. BatteryBar uses the same width for its label.
    readonly property real captionWidth: Kirigami.Units.gridUnit * 7

    implicitWidth: Kirigami.Units.gridUnit * 22
    implicitHeight: column.implicitHeight + 2 * Kirigami.Units.largeSpacing
    // Plasma reuses the popup size it saved for an older, smaller layout. The minimum keeps
    // every row visible; the preferred size is the first size of a new popup.
    Layout.minimumWidth: full.implicitWidth
    Layout.minimumHeight: full.implicitHeight
    Layout.preferredWidth: full.implicitWidth
    Layout.preferredHeight: full.implicitHeight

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

            PlasmaComponents.Button {
                objectName: "editButton"
                Layout.alignment: Qt.AlignVCenter
                icon.name: "document-edit"
                text: "Edit keymap…"
                onClicked: full.client.openEditor(function (result) {
                    full.reportResult(result);
                })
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

        // Each section starts with a separator. A hidden section takes no space.
        ColumnLayout {
            objectName: "batterySection"
            Layout.fillWidth: true
            Layout.topMargin: Kirigami.Units.smallSpacing
            spacing: Kirigami.Units.smallSpacing

            Kirigami.Separator {
                Layout.fillWidth: true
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
        }

        ColumnLayout {
            objectName: "bluetoothSection"
            Layout.fillWidth: true
            Layout.topMargin: Kirigami.Units.smallSpacing
            spacing: Kirigami.Units.smallSpacing
            visible: full.view.bluetoothVisible

            Kirigami.Separator {
                Layout.fillWidth: true
            }

            PlasmaComponents.Label {
                objectName: "bluetoothLabel"
                Layout.fillWidth: true
                visible: full.view.hasBluetooth
                text: full.view.bluetoothLabel
                textFormat: Text.PlainText
                font.bold: true

                HoverHandler {
                    id: labelHover
                }

                QQC2.ToolTip.visible: labelHover.hovered
                QQC2.ToolTip.text: full.view.bluetoothTooltip
            }

            RowLayout {
                objectName: "profileRow"
                Layout.fillWidth: true
                visible: full.view.hasBluetooth
                spacing: Kirigami.Units.smallSpacing

                Repeater {
                    model: full.view.profiles

                    delegate: Rectangle {
                        id: chip

                        required property var modelData

                        // "active", "paired" or "empty" (zmkstate.js profileKind).
                        readonly property string kind: chip.modelData.kind
                        readonly property string tooltipText: chip.modelData.tooltip

                        objectName: "profileChip" + chip.modelData.index
                        implicitWidth: Kirigami.Units.gridUnit * 1.6
                        implicitHeight: chip.implicitWidth
                        radius: chip.width / 2
                        color: chip.kind === "active" ? full.theme.highlightColor
                            : chip.kind === "paired" ? Qt.alpha(full.theme.textColor, 0.15)
                            : "transparent"
                        border.width: chip.kind === "empty" ? 1 : 0
                        border.color: full.colors.unknown

                        HoverHandler {
                            id: chipHover
                        }

                        QQC2.ToolTip.visible: chipHover.hovered
                        QQC2.ToolTip.text: chip.tooltipText

                        PlasmaComponents.Label {
                            anchors.centerIn: parent
                            text: chip.modelData.number
                            textFormat: Text.PlainText
                            color: chip.kind === "active" ? full.theme.highlightedTextColor
                                : chip.kind === "paired" ? full.colors.text
                                : full.colors.unknown
                        }
                    }
                }

                PlasmaComponents.Label {
                    objectName: "profileLegend"
                    Layout.fillWidth: true
                    leftPadding: Kirigami.Units.smallSpacing
                    text: full.view.profileLegend
                    textFormat: Text.PlainText
                    color: full.colors.unknown
                }
            }

            PlasmaComponents.Label {
                objectName: "bluetoothNote"
                Layout.fillWidth: true
                visible: full.view.hasBluetoothNote
                text: full.view.bluetoothNote
                textFormat: Text.PlainText
                wrapMode: Text.WordWrap
                color: full.colors.unknown
            }

            PlasmaComponents.Label {
                objectName: "outputText"
                Layout.fillWidth: true
                visible: full.view.hasOutput
                text: full.view.outputText
                textFormat: Text.PlainText
                wrapMode: Text.WordWrap
            }
        }

        ColumnLayout {
            objectName: "statusSection"
            Layout.fillWidth: true
            Layout.topMargin: Kirigami.Units.smallSpacing
            spacing: Kirigami.Units.smallSpacing

            Kirigami.Separator {
                Layout.fillWidth: true
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Kirigami.Units.smallSpacing

                PlasmaComponents.Label {
                    objectName: "layerCaption"
                    Layout.preferredWidth: full.captionWidth
                    text: "Layer"
                    textFormat: Text.PlainText
                }

                PlasmaComponents.Label {
                    objectName: "layerText"
                    Layout.fillWidth: true
                    text: full.view.layerText
                    textFormat: Text.PlainText
                    font.bold: true
                    elide: Text.ElideRight
                }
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
        }

        ColumnLayout {
            objectName: "settingsSection"
            Layout.fillWidth: true
            Layout.topMargin: Kirigami.Units.smallSpacing
            spacing: Kirigami.Units.smallSpacing

            Kirigami.Separator {
                Layout.fillWidth: true
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Kirigami.Units.smallSpacing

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
                spacing: Kirigami.Units.smallSpacing

                PlasmaComponents.Label {
                    Layout.preferredWidth: full.captionWidth
                    text: "Game layer"
                    textFormat: Text.PlainText
                }

                QQC2.ComboBox {
                    id: gameCombo

                    objectName: "gameLayerCombo"
                    Layout.fillWidth: true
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
