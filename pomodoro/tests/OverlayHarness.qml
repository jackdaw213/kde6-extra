// Test harness around Overlay.qml: plasmashell injects i18n() into the QML
// context at runtime and qmltestrunner does not, so the harness supplies a
// pass-through that substitutes %1. Everything else is the real Overlay.
import "../plasmoid/contents/ui"

Overlay {
    function i18n(msg: string, arg: var): string {
        return arg === undefined ? msg : msg.replace("%1", arg);
    }
}
