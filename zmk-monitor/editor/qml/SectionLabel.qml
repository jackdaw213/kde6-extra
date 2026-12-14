/*
 * A small heading above a group of fields in a panel.
 */
import QtQuick
import QtQuick.Controls
import org.kde.kirigami as Kirigami

Label {
    font.family: Kirigami.Theme.smallFont.family
    font.pointSize: Kirigami.Theme.smallFont.pointSize
    font.bold: true
    color: Kirigami.Theme.textColor
}
