/*
 * The physical layout: one rectangle per key, placed and rotated from backend.boardGeometry().
 * The label and the tooltip of each key come from backend.keyLabels for the selected layer.
 */
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls

Item {
    id: board

    required property var backend
    readonly property var fit: board.backend.boardGeometry(board.width, board.height)

    implicitWidth: 640
    implicitHeight: 320

    Repeater {
        model: board.fit.keys

        delegate: Rectangle {
            id: cap

            required property var modelData
            required property int index

            readonly property var label: cap.index < board.backend.keyLabels.length
                ? board.backend.keyLabels[cap.index] : ({ "text": "", "tooltip": "" })
            readonly property bool selected: board.backend.selectedKey === cap.index

            objectName: "keyCap"
            x: cap.modelData.x
            y: cap.modelData.y
            width: cap.modelData.width
            height: cap.modelData.height
            radius: 5
            color: cap.selected ? palette.highlight : palette.button
            border.color: cap.selected ? palette.highlight : palette.mid
            transform: Rotation {
                origin.x: cap.modelData.originX
                origin.y: cap.modelData.originY
                angle: cap.modelData.angle
            }

            Text {
                objectName: "keyCapText"
                anchors.fill: parent
                anchors.margins: 4
                text: cap.label.text
                color: cap.selected ? palette.highlightedText : palette.buttonText
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                wrapMode: Text.NoWrap
                elide: Text.ElideRight
                font.pixelSize: 14
                fontSizeMode: Text.Fit
                minimumPixelSize: 7
            }

            HoverHandler {
                id: hover
            }
            TapHandler {
                onTapped: board.backend.selectKey(cap.index)
            }
            ToolTip.visible: hover.hovered && cap.label.tooltip !== ""
            ToolTip.text: cap.label.tooltip
            ToolTip.delay: 400
        }
    }
}
