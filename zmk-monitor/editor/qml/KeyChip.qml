/*
 * A rounded label for one key or one binding in a list (the trigger keys and the output of a combo).
 * highlighted marks the output. Colors come from the Kirigami view colors.
 */
import QtQuick
import QtQuick.Controls
import org.kde.kirigami as Kirigami

Rectangle {
    id: chip

    required property string text
    property bool highlighted: false

    Kirigami.Theme.colorSet: Kirigami.Theme.View
    implicitWidth: chipLabel.implicitWidth + 2 * Kirigami.Units.smallSpacing
    implicitHeight: chipLabel.implicitHeight + Kirigami.Units.smallSpacing
    radius: 4
    color: chip.highlighted
        ? Qt.alpha(Kirigami.Theme.highlightColor, 0.25)
        : Qt.alpha(Kirigami.Theme.textColor, 0.08)
    border.width: 1
    border.color: chip.highlighted
        ? Kirigami.Theme.highlightColor
        : Qt.alpha(Kirigami.Theme.textColor, 0.25)

    Label {
        id: chipLabel

        anchors.centerIn: parent
        text: chip.text
        color: Kirigami.Theme.textColor
    }
}
