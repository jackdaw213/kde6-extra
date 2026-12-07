/*
 * Plasma button whose icon + label stay centered when the button is stretched.
 * The stock Plasma content left-aligns the label whenever an icon is shown, so
 * full-width buttons of different labels look ragged. Same background, focus
 * and colors as the stock button; only the content layout differs.
 */
import QtQuick
import org.kde.plasma.components as PlasmaComponents
import org.kde.kirigami as Kirigami

PlasmaComponents.Button {
    id: btn

    contentItem: Item {
        implicitWidth: row.implicitWidth
        implicitHeight: Math.max(row.implicitHeight, Kirigami.Units.iconSizes.small)

        Row {
            id: row

            anchors.centerIn: parent
            spacing: btn.spacing

            Kirigami.Icon {
                id: icon

                anchors.verticalCenter: parent.verticalCenter
                visible: btn.icon.name !== "" || btn.icon.source.toString() !== ""
                implicitWidth: Kirigami.Units.iconSizes.small
                implicitHeight: Kirigami.Units.iconSizes.small
                source: btn.icon.name !== "" ? btn.icon.name : btn.icon.source
                color: btn.icon.color
            }

            PlasmaComponents.Label {
                anchors.verticalCenter: parent.verticalCenter
                // From the button's free width, never from the Row (which sizes
                // from its children): no binding loop, and a long label elides.
                width: Math.max(0, Math.min(implicitWidth,
                    btn.availableWidth - (icon.visible ? icon.width + row.spacing : 0)))
                text: btn.text
                font: btn.font
                elide: Text.ElideRight
            }
        }
    }
}
