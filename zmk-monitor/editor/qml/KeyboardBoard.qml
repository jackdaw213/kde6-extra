/*
 * The physical layout drawn as keycaps: one rounded rectangle per key, placed and rotated from
 * backend.boardGeometry(), centered in the item. The labels come from backend.keyLabels for the
 * selected layer. selectedIndex marks the key of the keymap editor; picked lists the keys of a combo.
 * Both are lit. A tap sends keyTapped(index); the owner decides what the tap does.
 *
 * All main labels have one size, from the key size (board.fit.unit). A label that is too long
 * shrinks by itself. A hold-tap or layer-tap key shows its tap label in the middle and its hold
 * label small at the bottom.
 */
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import org.kde.kirigami as Kirigami

Item {
    id: board

    required property var backend
    property int selectedIndex: -1
    property var picked: []
    readonly property var fit: board.backend.boardGeometry(board.width, board.height)
    readonly property real tapSize: Math.round(Math.max(9, Math.min(16, board.fit.unit * 0.3)))
    readonly property real holdSize: Math.max(7, Math.round(board.tapSize * 0.65))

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
                ? board.backend.keyLabels[cap.index]
                : ({ "kind": "empty", "tap": "", "hold": "", "tooltip": "" })
            readonly property bool selected: board.selectedIndex === cap.index
            readonly property bool marked: board.picked.indexOf(cap.index) >= 0
            readonly property bool lit: cap.selected || cap.marked

            objectName: "keyCap"
            x: cap.modelData.x
            y: cap.modelData.y
            width: cap.modelData.width
            height: cap.modelData.height
            radius: 6
            Kirigami.Theme.colorSet: Kirigami.Theme.View
            color: cap.lit ? Kirigami.Theme.highlightColor
                : cap.label.kind === "layer" ? Qt.alpha(Kirigami.Theme.highlightColor, 0.22)
                : Kirigami.Theme.backgroundColor
            border.width: hover.hovered ? 2 : 1
            border.color: hover.hovered ? Kirigami.Theme.highlightColor : Qt.alpha(Kirigami.Theme.textColor, 0.35)
            opacity: cap.label.kind === "empty" && !cap.lit ? 0.45 : 1
            transform: Rotation {
                origin.x: cap.modelData.originX
                origin.y: cap.modelData.originY
                angle: cap.modelData.angle
            }

            Text {
                id: tapText

                objectName: "keyCapText"
                // Rotated keys need text that the scene graph can transform smoothly.
                renderType: Text.QtRendering
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: cap.label.hold !== "" ? holdText.top : parent.bottom
                anchors.margins: 3
                text: cap.label.tap
                color: cap.lit ? Kirigami.Theme.highlightedTextColor : Kirigami.Theme.textColor
                opacity: cap.label.kind === "transparent" ? 0.5 : 1
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                wrapMode: Text.NoWrap
                elide: Text.ElideRight
                font.pixelSize: board.tapSize
                fontSizeMode: Text.Fit
                minimumPixelSize: Math.round(board.tapSize * 0.6)
            }

            Text {
                id: holdText

                objectName: "keyCapHold"
                // Rotated keys need text that the scene graph can transform smoothly.
                renderType: Text.QtRendering
                visible: cap.label.hold !== ""
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: 2
                text: cap.label.hold
                color: cap.lit ? Kirigami.Theme.highlightedTextColor : Kirigami.Theme.disabledTextColor
                opacity: cap.lit ? 0.85 : 1
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                wrapMode: Text.NoWrap
                elide: Text.ElideRight
                font.pixelSize: board.holdSize
                fontSizeMode: Text.Fit
                minimumPixelSize: Math.max(6, Math.round(board.holdSize * 0.7))
            }

            HoverHandler {
                id: hover

                cursorShape: Qt.PointingHandCursor
            }
            TapHandler {
                onTapped: board.keyTapped(cap.index)
            }
            Accessible.role: Accessible.Button
            Accessible.name: cap.label.tooltip
            ToolTip.visible: hover.hovered && cap.label.tooltip !== ""
            ToolTip.text: cap.label.tooltip
            ToolTip.delay: 400
        }
    }
}
