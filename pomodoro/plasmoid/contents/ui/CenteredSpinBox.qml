/*
 * SpinBox with its number centered in the box. The desktop style left-aligns
 * the value text, which looks lopsided in the narrow settings spin boxes.
 * The style's contentItem is a TextInput/TextField; set its alignment when it
 * has one, so another style degrades to its own default.
 */
import QtQuick
import QtQuick.Controls as QQC2

QQC2.SpinBox {
    id: spin

    function centerText() {
        let c = spin.contentItem;
        // The style decides the contentItem type; only a text item has it.
        // qmllint disable missing-property
        if (c && c.horizontalAlignment !== undefined)
            c.horizontalAlignment = Qt.AlignHCenter;
        // qmllint enable missing-property
    }

    onContentItemChanged: spin.centerText()
    Component.onCompleted: spin.centerText()
}
