/*
 * Popup (full representation) — SPEC-006 Part C/D compact popup.
 *
 * Two pages, each with its OWN height. The MAIN page is the compact status
 * view: header (status + gear), cycle caption, one row of three preset
 * buttons, the running actions, Disable/Enable and the Desk Clock row. The
 * SETTINGS page (gear) holds the default picker, the three preset editors,
 * the Desk Clock section and the Auto-start section. Pages swap by `visible`
 * inside one ColumnLayout, so the card's implicitHeight is the visible page's.
 * A host shorter than the card scrolls (cardScroller) instead of clipping.
 */
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import QtQuick.Window
import org.kde.plasma.components as PlasmaComponents
import org.kde.kirigami as Kirigami
import "pomodoro-machine.js" as Machine

Item {
    id: full

    required property var ctrl
    property string presetsJson
    property int defaultPreset
    property bool deskEnabled
    property int deskSitMinutes
    property int deskStandMinutes
    property bool autoStartEnabled
    property int autoStartMinutes
    property bool lockSourceAvailable: true
    // Work Minutes (SPEC-007): the comma-separated Work Apps and whether focused-app
    // detection is available (without it no Work Minutes are counted).
    property string workApps: ""
    property bool focusAvailable: true

    property bool settingsOpen: false

    // Both pages share one scroll surface: a page switch shows its top.
    onSettingsOpenChanged: cardScroller.contentY = 0

    // Config writes leave through signals; main.qml persists them.
    signal presetsWritten(string json)
    signal defaultPresetWritten(int presetIndex)
    signal deskEnabledWritten(bool enabled)
    signal deskSitMinutesWritten(int minutes)
    signal deskStandMinutesWritten(int minutes)
    signal autoStartEnabledWritten(bool enabled)
    signal autoStartMinutesWritten(int minutes)
    signal workAppsWritten(string apps)

    // i18n() is a global injected at plasmoid runtime; qmllint cannot see it.
    // qmllint disable unqualified
    function statusText() {
        switch (full.phase) {
        case "idle":
            return i18n("Idle");
        case "work":
            return i18n("Work %1", full.ctrl.remainingText);
        case "break":
            return i18n("Break %1", full.ctrl.remainingText);
        case "wait":
            return i18n("Break finished");
        case "disabled":
            return i18n("Disabled");
        default:
            return "";
        }
    }
    // qmllint enable unqualified

    readonly property string phase: ctrl.phase
    readonly property bool working: phase === "work"
    // The machine refuses startPreset while a Work Block or Break runs.
    readonly property bool timing: phase === "work" || phase === "break"
    readonly property bool deskUserPaused: !!(full.ctrl.deskInfo && full.ctrl.deskInfo.userPaused)

    // Always exactly three presets (labels derived from the minutes).
    readonly property var presets: Machine.normalizePresets(full.presetsJson)

    function presetText(i) {
        // qmllint disable unqualified
        return (i === full.defaultPreset ? "★ " : "") + full.presets[i].label;
        // qmllint enable unqualified
    }

    function startPreset(i) {
        if (full.timing)
            return;
        full.ctrl.closePopup();
        full.ctrl.startPreset(full.presets[i]);
    }

    // Stored shape: {workMin, breakMin, largeBreakMin?} — labels are never
    // stored. Large 0 (automatic rule) omits the key.
    function storedPreset(workMin, breakMin, largeBreakMin) {
        let entry = { workMin: workMin, breakMin: breakMin };
        if (largeBreakMin > 0)
            entry.largeBreakMin = largeBreakMin;
        return entry;
    }

    // Rewrites all three presets, changing only slot i.
    function writePreset(i, workMin, breakMin, largeBreakMin) {
        let arr = [];
        for (let k = 0; k < 3; k++) {
            let p = full.presets[k];
            if (k === i)
                arr.push(storedPreset(
                    Machine.saneMinutes(workMin, p.workMin),
                    Machine.saneMinutes(breakMin, p.breakMin),
                    Machine.saneMinutes(largeBreakMin, 0)));
            else
                arr.push(storedPreset(p.workMin, p.breakMin, p.largeBreakMin || 0));
        }
        full.presetsWritten(JSON.stringify(arr));
    }

    function setDefaultPreset(i) {
        if (i >= 0 && i <= 2)
            full.defaultPresetWritten(i);
    }

    function clampDeskMinutes(v, fallback) {
        return Math.min(240, Math.max(1, Machine.saneMinutes(v, fallback)));
    }

    function setDeskEnabled(enabled) {
        full.deskEnabledWritten(enabled === true);
    }

    function setDeskSitMinutes(mins) {
        full.deskSitMinutesWritten(full.clampDeskMinutes(mins, full.deskSitMinutes));
    }

    function setDeskStandMinutes(mins) {
        full.deskStandMinutesWritten(full.clampDeskMinutes(mins, full.deskStandMinutes));
    }

    function setAutoStartEnabled(enabled) {
        full.autoStartEnabledWritten(enabled === true);
    }

    // The Work Apps text is stored as typed (trimmed); the machine parses it.
    function setWorkApps(apps) {
        full.workAppsWritten(String(apps).trim());
    }

    function setAutoStartMinutes(mins) {
        // Junk keeps the stored value; every real edit rounds and clamps 1-60.
        var n = Math.round(Number(mins));
        if (!isFinite(n))
            n = full.autoStartMinutes;
        full.autoStartMinutesWritten(Math.min(60, Math.max(1, n)));
    }

    // Card width: the editor row (Work/Break/Large) needs 306 px; 18 gu fits it
    // exactly, 19 gu keeps headroom for real font metrics.
    implicitWidth: Kirigami.Units.gridUnit * 19

    readonly property real frameMargin: Kirigami.Units.gridUnit * 0.5
    readonly property real cellGap: Kirigami.Units.smallSpacing
    readonly property real cellWidth: Math.max(0, (full.width - 2 * full.frameMargin - 2 * full.cellGap) / 3)

    // Each page's height is its own; the card follows the visible page.
    implicitHeight: column.implicitHeight + full.frameMargin * 2

    // plasmashell sizes the popup from these Layout hints and otherwise keeps
    // the largest size it ever had (the settings page). Pinning min = max =
    // the visible page's height makes the popup shrink back on the main page.
    Layout.minimumWidth: full.implicitWidth
    Layout.preferredWidth: full.implicitWidth
    Layout.maximumWidth: full.implicitWidth
    Layout.minimumHeight: full.implicitHeight
    Layout.preferredHeight: full.implicitHeight
    Layout.maximumHeight: full.implicitHeight

    // The popup may be shorter than this card (plasmashell keeps a saved
    // size): the scroll surface follows the smaller of the card and its
    // window, so a short host scrolls instead of clipping.
    readonly property real viewportHeight: {
        let win = Window.window;
        let h = win ? Math.min(full.height, win.height) : full.height;
        return h > 0 ? h : full.implicitHeight;
    }

    Flickable {
        id: cardScroller

        objectName: "cardScroller"
        width: full.width
        height: full.viewportHeight
        contentWidth: width
        contentHeight: column.implicitHeight + 2 * full.frameMargin
        clip: true
        boundsBehavior: Flickable.StopAtBounds

        QQC2.ScrollBar.vertical: QQC2.ScrollBar {
            policy: cardScroller.contentHeight > cardScroller.height + 0.5
                    ? QQC2.ScrollBar.AlwaysOn
                    : QQC2.ScrollBar.AlwaysOff
        }

        ColumnLayout {
            id: column

            objectName: "cardColumn"
            x: full.frameMargin
            y: full.frameMargin
            width: cardScroller.width - 2 * full.frameMargin
            spacing: Kirigami.Units.smallSpacing

            // ------------------------------------------------- header: status + gear
            RowLayout {
                Layout.fillWidth: true
                spacing: Kirigami.Units.smallSpacing

                Kirigami.Heading {
                    objectName: "statusHeading"

                    level: 4
                    wrapMode: Text.NoWrap
                    text: full.statusText()
                }

                // The Desk Clock reads on the same line as the work clock,
                // right-aligned; it elides first when the line is short.
                QQC2.Label {
                    objectName: "deskStatus"

                    visible: full.deskEnabled
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    horizontalAlignment: Text.AlignRight
                    wrapMode: Text.NoWrap
                    elide: Text.ElideRight
                    text: full.ctrl.deskText || ""
                }

                // Keeps the gear at the right edge when the desk clock is off.
                Item {
                    visible: !full.deskEnabled
                    Layout.fillWidth: true
                }


                QQC2.ToolButton {
                    id: settingsGear

                    objectName: "settingsGear"
                    icon.name: "settings"
                    checked: full.settingsOpen
                    onClicked: full.settingsOpen = !full.settingsOpen
                    // qmllint disable unqualified
                    QQC2.ToolTip.visible: settingsGear.hovered
                    QQC2.ToolTip.text: i18n("Settings")
                    QQC2.ToolTip.delay: Kirigami.Units.longDuration
                    // qmllint enable unqualified
                }
            }

            // The caption row: the Cycle caption, and the Work Minutes line (SPEC-007) at
            // its right. Both are small text on one line, so the card keeps its height; the
            // Cycle caption elides first when the two do not fit.
            RowLayout {
                objectName: "captionRow"

                Layout.fillWidth: true
                spacing: Kirigami.Units.smallSpacing

                QQC2.Label {
                    objectName: "cycleCaption"

                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    wrapMode: Text.NoWrap
                    elide: Text.ElideRight
                    font: Kirigami.Theme.smallFont
                    opacity: 0.7
                    text: full.ctrl.cycleText || ""
                }

                // Today's total against the 8 h target, e.g. "Worked today 5:12 / 8:00".
                QQC2.Label {
                    objectName: "workLine"

                    Layout.minimumWidth: implicitWidth
                    wrapMode: Text.NoWrap
                    font: Kirigami.Theme.smallFont
                    opacity: 0.7
                    text: full.ctrl.workText || ""
                }
            }

            Kirigami.Separator {
                Layout.fillWidth: true
            }

            // ------------------------------------------------------- MAIN page
            ColumnLayout {
                id: mainPage

                objectName: "mainPage"
                Layout.fillWidth: true
                visible: !full.settingsOpen
                spacing: Kirigami.Units.smallSpacing

                RowLayout {
                    objectName: "presetRow"

                    Layout.fillWidth: true
                    spacing: full.cellGap

                    Repeater {
                        model: 3

                        PlasmaComponents.Button {
                            id: presetBtn

                            required property int index

                            objectName: "presetCell" + presetBtn.index
                            Layout.fillWidth: true
                            Layout.preferredWidth: full.cellWidth
                            enabled: !full.timing
                            text: full.presetText(presetBtn.index)
                            onClicked: full.startPreset(presetBtn.index)
                        }
                    }
                }

                RowLayout {
                    objectName: "runningRow"

                    visible: full.working
                    Layout.fillWidth: true
                    spacing: Kirigami.Units.smallSpacing

                    CenteredButton {
                        id: startBreakNowButton

                        objectName: "startBreakNowButton"
                        visible: full.working
                        // Equal halves: same preferred width + fill, so the row
                        // splits evenly instead of by label length.
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        Layout.preferredWidth: 1
                        enabled: full.working && full.ctrl.paused !== true
                        icon.name: "go-next-skip"
                        // qmllint disable unqualified
                        text: i18n("Start break now")
                        // qmllint enable unqualified
                        onClicked: {
                            full.ctrl.closePopup();
                            full.ctrl.startBreakNow();
                        }
                    }

                    CenteredButton {
                        id: delayBreakButton

                        objectName: "delayBreakButton"
                        visible: full.working && full.ctrl.pendingBreak === true
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        Layout.preferredWidth: 1
                        enabled: full.ctrl.paused !== true
                        icon.name: "clock"
                        // qmllint disable unqualified
                        text: i18n("Delay 5 min")
                        // qmllint enable unqualified
                        onClicked: full.ctrl.delayBreak()
                    }
                }



                // Two toggles in one row, equal halves: work on the left
                // (Pause = Disable for now, Start = Enable), desk on the right.
                RowLayout {
                    objectName: "toggleRow"

                    Layout.fillWidth: true
                    spacing: Kirigami.Units.smallSpacing

                    CenteredButton {
                        id: enableButton

                        objectName: "enableButton"
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        Layout.preferredWidth: 1
                        icon.name: full.phase === "disabled" ? "media-playback-start" : "media-playback-pause"
                        // qmllint disable unqualified
                        text: full.phase === "disabled" ? i18n("Start work") : i18n("Pause work")
                        // qmllint enable unqualified
                        onClicked: full.phase === "disabled" ? full.ctrl.enable() : full.ctrl.disable()
                    }

                    CenteredButton {
                        objectName: "deskPauseButton"

                        visible: full.deskEnabled
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        Layout.preferredWidth: 1
                        icon.name: full.deskUserPaused ? "media-playback-start" : "media-playback-pause"
                        // qmllint disable unqualified
                        text: full.deskUserPaused ? i18n("Resume desk") : i18n("Pause desk")
                        // qmllint enable unqualified
                        onClicked: full.deskUserPaused ? full.ctrl.deskResume() : full.ctrl.deskPause()
                    }
                }
            }

            // ------------------------------------------------------ SETTINGS page
            ColumnLayout {
                id: settingsPage

                objectName: "settingsPage"
                Layout.fillWidth: true
                visible: full.settingsOpen
                spacing: Kirigami.Units.smallSpacing

                QQC2.Label {
                    objectName: "defaultCaption"

                    Layout.fillWidth: true
                    wrapMode: Text.NoWrap
                    elide: Text.ElideRight
                    font: Kirigami.Theme.smallFont
                    opacity: 0.7
                    // qmllint disable unqualified
                    text: i18n("Default preset")
                    // qmllint enable unqualified
                }

                RowLayout {
                    objectName: "defaultPicker"

                    Layout.fillWidth: true
                    spacing: full.cellGap

                    Repeater {
                        model: 3

                        PlasmaComponents.Button {
                            id: defaultBtn

                            required property int index

                            objectName: "defaultCell" + defaultBtn.index
                            Layout.fillWidth: true
                            checked: defaultBtn.index === full.defaultPreset
                            text: (checked ? "★ " : "") + full.presets[defaultBtn.index].label
                            onClicked: full.setDefaultPreset(defaultBtn.index)
                        }
                    }
                }

                Kirigami.Separator {
                    Layout.fillWidth: true
                }

                Repeater {
                    model: 3

                    RowLayout {
                        id: editRow

                        required property int index

                        objectName: "presetEditRow" + editRow.index
                        Layout.fillWidth: true
                        spacing: Kirigami.Units.smallSpacing

                        QQC2.Label {
                            // qmllint disable unqualified
                            text: i18n("Work")
                            // qmllint enable unqualified
                        }
                        CenteredSpinBox {
                            id: workSpin

                            objectName: "workSpin" + editRow.index
                            Layout.preferredWidth: Kirigami.Units.gridUnit * 3.5
                            from: 1
                            to: 600
                            editable: true
                            value: full.presets[editRow.index].workMin
                            onValueModified: full.writePreset(editRow.index, workSpin.value,
                                                              breakSpin.value, largeSpin.value)
                        }
                        QQC2.Label {
                            // qmllint disable unqualified
                            text: i18n("Break")
                            // qmllint enable unqualified
                        }
                        CenteredSpinBox {
                            id: breakSpin

                            objectName: "breakSpin" + editRow.index
                            Layout.preferredWidth: Kirigami.Units.gridUnit * 3.5
                            from: 1
                            to: 600
                            editable: true
                            value: full.presets[editRow.index].breakMin
                            onValueModified: full.writePreset(editRow.index, workSpin.value,
                                                              breakSpin.value, largeSpin.value)
                        }
                        QQC2.Label {
                            // qmllint disable unqualified
                            text: i18n("Large")
                            // qmllint enable unqualified
                        }
                        CenteredSpinBox {
                            id: largeSpin

                            objectName: "largeSpin" + editRow.index
                            Layout.preferredWidth: Kirigami.Units.gridUnit * 3.5
                            from: 0
                            to: 600
                            editable: true
                            value: full.presets[editRow.index].largeBreakMin || 0
                            onValueModified: full.writePreset(editRow.index, workSpin.value,
                                                              breakSpin.value, largeSpin.value)
                        }
                    }
                }

                QQC2.Label {
                    objectName: "largeBreakHint"

                    Layout.fillWidth: true
                    wrapMode: Text.NoWrap
                    elide: Text.ElideRight
                    font: Kirigami.Theme.smallFont
                    opacity: 0.7
                    // qmllint disable unqualified
                    text: i18n("Large 0 = automatic (20, 30 or 40 min).")
                    // qmllint enable unqualified
                }

                Kirigami.Separator {
                    Layout.fillWidth: true
                }

                RowLayout {
                    objectName: "deskControls"

                    Layout.fillWidth: true
                    spacing: Kirigami.Units.smallSpacing

                    QQC2.Label {
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                        // qmllint disable unqualified
                        text: i18n("Desk Clock")
                        // qmllint enable unqualified
                    }
                    QQC2.Switch {
                        objectName: "deskSwitch"

                        checked: full.deskEnabled
                        onToggled: full.setDeskEnabled(checked)
                    }
                }

                RowLayout {
                    objectName: "deskTimesRow"

                    Layout.fillWidth: true
                    spacing: Kirigami.Units.smallSpacing

                    QQC2.Label {
                        // qmllint disable unqualified
                        text: i18n("Sit")
                        // qmllint enable unqualified
                    }
                    CenteredSpinBox {
                        id: deskSitSpin

                        objectName: "deskSitSpin"
                        Layout.preferredWidth: Kirigami.Units.gridUnit * 3.5
                        from: 1
                        to: 240
                        editable: true
                        value: full.deskSitMinutes
                        onValueModified: full.setDeskSitMinutes(deskSitSpin.value)
                    }
                    QQC2.Label {
                        // qmllint disable unqualified
                        text: i18n("Stand")
                        // qmllint enable unqualified
                    }
                    CenteredSpinBox {
                        id: deskStandSpin

                        objectName: "deskStandSpin"
                        Layout.preferredWidth: Kirigami.Units.gridUnit * 3.5
                        from: 1
                        to: 240
                        editable: true
                        value: full.deskStandMinutes
                        onValueModified: full.setDeskStandMinutes(deskStandSpin.value)
                    }
                    QQC2.Label {
                        // qmllint disable unqualified
                        text: i18n("min")
                        // qmllint enable unqualified
                    }
                }

                QQC2.Label {
                    objectName: "deskHint"

                    Layout.fillWidth: true
                    wrapMode: Text.NoWrap
                    elide: Text.ElideRight
                    font: Kirigami.Theme.smallFont
                    opacity: 0.7
                    // qmllint disable unqualified
                    text: i18n("Runs whenever the computer is in use.")
                    // qmllint enable unqualified
                }

                Kirigami.Separator {
                    Layout.fillWidth: true
                }

                RowLayout {
                    objectName: "autoStartControls"

                    Layout.fillWidth: true
                    spacing: Kirigami.Units.smallSpacing

                    QQC2.Label {
                        objectName: "autoStartLabel"

                        Layout.fillWidth: true
                        elide: Text.ElideRight
                        // qmllint disable unqualified
                        text: i18n("Auto-start")
                        // qmllint enable unqualified
                    }
                    QQC2.Switch {
                        objectName: "autoStartSwitch"

                        enabled: full.lockSourceAvailable
                        checked: full.autoStartEnabled
                        onToggled: full.setAutoStartEnabled(checked)
                    }
                    CenteredSpinBox {
                        id: autoStartMinutesSpin

                        objectName: "autoStartMinutesSpin"
                        Layout.preferredWidth: Kirigami.Units.gridUnit * 3.5
                        from: 1
                        to: 60
                        editable: true
                        value: full.autoStartMinutes
                        onValueModified: full.setAutoStartMinutes(autoStartMinutesSpin.value)
                    }
                    QQC2.Label {
                        // qmllint disable unqualified
                        text: i18n("min")
                        // qmllint enable unqualified
                    }
                }
                // The wrapped hint reserves its measured two-line box: a wrapped
                // label's implicit height settles late, which would size the card
                // from a too-short first pass and clip it in the real popup.
                QQC2.Label {
                    id: autoStartHint

                    objectName: "autoStartHint"

                    Layout.fillWidth: true
                    Layout.minimumHeight: Kirigami.Units.gridUnit * 2.25
                    Layout.maximumHeight: Kirigami.Units.gridUnit * 2.25
                    Layout.preferredHeight: Kirigami.Units.gridUnit * 2.25
                    wrapMode: Text.WordWrap
                    font: Kirigami.Theme.smallFont
                    opacity: 0.7
                    // qmllint disable unqualified
                    text: full.lockSourceAvailable
                        ? i18n("Starts the Default Preset after the Presence window. A lock pauses work and re-arms a manual Disable.")
                        : i18n("Screen-lock detection is unavailable: auto-start and lock pause are off.")
                    // qmllint enable unqualified
                }

                Kirigami.Separator {
                    Layout.fillWidth: true
                }

                // Work Minutes (SPEC-007): the Work Apps list, committed on Enter or focus loss.
                RowLayout {
                    objectName: "workAppsRow"

                    Layout.fillWidth: true
                    spacing: Kirigami.Units.smallSpacing

                    QQC2.Label {
                        objectName: "workAppsLabel"

                        // qmllint disable unqualified
                        text: i18n("Work apps")
                        // qmllint enable unqualified
                    }
                    QQC2.TextField {
                        id: workAppsField

                        objectName: "workAppsField"
                        Layout.fillWidth: true
                        text: full.workApps
                        onEditingFinished: full.setWorkApps(workAppsField.text)
                    }
                }

                // A fixed two-line box, as the Auto-start hint: a wrapped label settles late.
                QQC2.Label {
                    id: workAppsHint

                    objectName: "workAppsHint"

                    Layout.fillWidth: true
                    Layout.minimumHeight: Kirigami.Units.gridUnit * 2.25
                    Layout.maximumHeight: Kirigami.Units.gridUnit * 2.25
                    Layout.preferredHeight: Kirigami.Units.gridUnit * 2.25
                    wrapMode: Text.WordWrap
                    font: Kirigami.Theme.smallFont
                    opacity: 0.7
                    // qmllint disable unqualified
                    text: full.focusAvailable
                        ? i18n("Comma-separated app ids. Only time in these apps during a Work Block counts.")
                        : i18n("Focused-app detection unavailable: no Work Minutes are counted.")
                    // qmllint enable unqualified
                }
            }
        }
    }
}
