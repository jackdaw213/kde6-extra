/*
 * Compact (panel) representation: keyboard icon, layer name and the lowest battery percent.
 * Grey when the keyboard is not connected or the daemon is not running.
 *
 * Panel sizing: the panel reads the Layout attached properties of this root item, so the width
 * is set through them (a plain implicitWidth would let the text overflow the neighbours).
 */
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents
import "zmkstate.js" as Zmk

Item {
    id: compact

    // The view from zmkstate.js viewOf().
    required property var view
    // Emitted on click. main.qml toggles the popup.
    signal activated()
    // The colors of the tones. Tests pass a theme with known colors.
    property var theme: Kirigami.Theme

    // The icon is as high as the item. The width comes from the labels directly,
    // so it does not wait for a layout pass.
    readonly property real contentWidth: compact.height + layerLabel.implicitWidth
                                         + batteryLabel.implicitWidth + 2 * row.spacing
    readonly property var colors: Zmk.palette(compact.theme)

    implicitWidth: compact.contentWidth
    implicitHeight: Kirigami.Units.iconSizes.small
    Layout.minimumWidth: compact.contentWidth
    Layout.preferredWidth: compact.contentWidth
    Layout.fillHeight: true

    RowLayout {
        id: row

        anchors.fill: parent
        spacing: Kirigami.Units.smallSpacing

        Kirigami.Icon {
            objectName: "compactIcon"
            Layout.fillHeight: true
            Layout.preferredWidth: height
            source: "input-keyboard"
            opacity: compact.view.connected ? 1 : 0.5
        }

        PlasmaComponents.Label {
            id: layerLabel

            objectName: "compactLayer"
            text: compact.view.layerText
            textFormat: Text.PlainText
            color: Zmk.toneColor(compact.view.layerTone, compact.colors)
        }

        PlasmaComponents.Label {
            id: batteryLabel

            objectName: "compactBattery"
            text: compact.view.lowestText
            textFormat: Text.PlainText
            color: Zmk.toneColor(compact.view.lowestTone, compact.colors)
        }
    }

    MouseArea {
        anchors.fill: parent
        onClicked: compact.activated()
    }
}
