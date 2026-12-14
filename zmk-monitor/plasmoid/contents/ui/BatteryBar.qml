/*
 * One battery row: a label, a bar and the value text. The bar fill follows the percent (0-100).
 * A null percent gives an empty bar. The fill color comes from the tone (zmkstate.js).
 */
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents
import "zmkstate.js" as Zmk

RowLayout {
    id: bar

    required property string label
    required property string valueText
    // The tone colors (zmkstate.js palette()).
    required property var colors
    property var percent: null
    property string tone: "unknown"

    readonly property real fraction: bar.percent === null ? 0 : Math.max(0, Math.min(1, bar.percent / 100))

    spacing: Kirigami.Units.smallSpacing

    PlasmaComponents.Label {
        Layout.preferredWidth: Kirigami.Units.gridUnit * 7
        text: bar.label
        textFormat: Text.PlainText
        elide: Text.ElideRight
    }

    Rectangle {
        id: track

        Layout.fillWidth: true
        implicitHeight: Kirigami.Units.smallSpacing * 2
        radius: height / 2
        color: Qt.alpha(Kirigami.Theme.textColor, 0.2)

        Rectangle {
            id: fill

            width: track.width * bar.fraction
            height: track.height
            radius: track.radius
            color: Zmk.toneColor(bar.tone, bar.colors)
        }
    }

    PlasmaComponents.Label {
        Layout.preferredWidth: Kirigami.Units.gridUnit * 6
        horizontalAlignment: Text.AlignRight
        text: bar.valueText
        textFormat: Text.PlainText
    }
}
