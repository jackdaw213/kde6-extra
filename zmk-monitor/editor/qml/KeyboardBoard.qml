/*
 * The physical layout: one rectangle per key, placed and rotated from backend.boardGeometry().
 * The label and the tooltip of each key come from backend.keyLabels for the selected layer.
 * selectedIndex marks the key of the keymap editor. picked lists the keys of a combo.
 * A tap sends keyTapped(index); the owner decides what the tap does.
 */
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls

Item {
    id: board

    required property var backend
    property int selectedIndex: -1
    property var picked: []
    readonly property var fit: board.backend.boardGeometry(board.width, board.height)

    signal keyTapped(int index)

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
            readonly property bool selected: board.selectedIndex === cap.index
            readonly property bool marked: board.picked.indexOf(cap.index) >= 0
            readonly property bool lit: cap.selected || cap.marked

            objectName: "keyCap"
            x: cap.modelData.x
            y: cap.modelData.y
            width: cap.modelData.width
            height: cap.modelData.height
            radius: 5
            color: cap.lit ? palette.highlight : palette.button
            border.color: cap.lit ? palette.highlight : palette.mid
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
                color: cap.lit ? palette.highlightedText : palette.buttonText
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
                onTapped: board.keyTapped(cap.index)
            }
            ToolTip.visible: hover.hovered && cap.label.tooltip !== ""
            ToolTip.text: cap.label.tooltip
            ToolTip.delay: 400
        }
    }
}
