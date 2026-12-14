// Pure logic of the ZMK widget: daemon state in, display values out.
// No QML types here, so tests/tst_helper.qml can run it on fake JSON.

.pragma library

var NO_VALUE = "\u2014";
var NOT_REPORTED = "not reported";
var DAEMON_DOWN = "The zmk-monitor daemon is not running.";
var START_HINT = "Start it: systemctl --user start zmk-monitor\n"
    + "or run: python3 -m zmkmon (in zmk-monitor/daemon)";
var DEFAULT_DEVICE_NAME = "ZMK keyboard";
var BLUETOOTH_NOTE = "Profile info needs the new firmware";
var TRANSPORT_LABELS = { usb: "USB", ble: "Bluetooth", none: "none" };
var LOW_PERCENT = 30;
var CRITICAL_PERCENT = 15;

// Reply text of WaitState or GetState -> {state, error}. state is null when the text is not usable.
function parse(text) {
    if (typeof text !== "string" || text.length === 0)
        return { state: null, error: "The daemon sent no state." };
    var data = null;
    try {
        data = JSON.parse(text);
    } catch (e) {
        return { state: null, error: "The daemon sent bad JSON: " + e.message };
    }
    if (data === null || typeof data !== "object" || typeof data.seq !== "number")
        return { state: null, error: "The daemon state has no seq." };
    return { state: normalize(data), error: "" };
}

function numberOrNull(value) {
    return typeof value === "number" && isFinite(value) ? value : null;
}

// Bluetooth profiles from the daemon: null without the new firmware (or when not connected).
function normalizeBluetooth(value) {
    if (!value || typeof value !== "object")
        return null;
    var profiles = Array.isArray(value.profiles) ? value.profiles : [];
    return {
        activeProfile: numberOrNull(value.activeProfile),
        profiles: profiles.map(function (item, position) {
            var entry = item || {};
            return {
                index: typeof entry.index === "number" ? entry.index : position,
                paired: entry.paired === true,
                connected: entry.connected === true,
                active: entry.active === true
            };
        })
    };
}

// The output from the daemon: null without the new firmware (or when not connected).
function normalizeOutput(value) {
    if (!value || typeof value !== "object")
        return null;
    return {
        transport: TRANSPORT_LABELS.hasOwnProperty(value.transport) ? value.transport : "none",
        usbPowered: value.usbPowered === true,
        usbReady: value.usbReady === true
    };
}

// Fills in missing fields, so an older daemon reply still gives a complete object.
function normalize(data) {
    var battery = data.battery || {};
    var autoGame = data.autoGame || {};
    return {
        seq: data.seq,
        connected: data.connected === true,
        device: data.device || null,
        battery: {
            central: numberOrNull(battery.central),
            peripheral: numberOrNull(battery.peripheral)
        },
        layer: data.layer || null,
        layers: Array.isArray(data.layers) ? data.layers : [],
        unsaved: data.unsaved === true,
        autoGame: {
            enabled: autoGame.enabled === true,
            active: autoGame.active === true,
            gameLayer: numberOrNull(autoGame.gameLayer)
        },
        focus: data.focus || null,
        bluetooth: normalizeBluetooth(data.bluetooth),
        output: normalizeOutput(data.output)
    };
}

// The lowest percent of the halves that report one; null when none does.
function lowestPercent(battery) {
    var known = [battery.central, battery.peripheral].filter(function (value) {
        return value !== null;
    });
    return known.length > 0 ? Math.min.apply(null, known) : null;
}

// "unknown" (no value), "critical", "low" or "ok".
function tone(percent) {
    if (percent === null)
        return "unknown";
    if (percent <= CRITICAL_PERCENT)
        return "critical";
    if (percent <= LOW_PERCENT)
        return "low";
    return "ok";
}

// The palette maps each tone (and "text") to a color. The QML passes Kirigami.Theme here.
function palette(theme) {
    return {
        text: theme.textColor,
        ok: theme.positiveTextColor,
        low: theme.neutralTextColor,
        critical: theme.negativeTextColor,
        unknown: theme.disabledTextColor
    };
}

function toneColor(aTone, colors) {
    return colors.hasOwnProperty(aTone) ? colors[aTone] : colors.unknown;
}

function percentText(percent) {
    return percent === null ? NO_VALUE : percent + " %";
}

// A layer from the daemon: its name, or "Layer <index>" when it has no name.
function layerLabel(layer) {
    return layer.name ? layer.name : "Layer " + layer.index;
}

function currentLayerText(layer) {
    return layer ? layerLabel(layer) : NO_VALUE;
}

function layerChoices(layers) {
    return layers.map(function (layer) {
        return { id: layer.id, label: layerLabel(layer) };
    });
}

// Index of the choice with this layer id, or -1 (the ComboBox then shows no item).
function choiceIndex(choices, layerId) {
    for (var i = 0; i < choices.length; i++) {
        if (choices[i].id === layerId)
            return i;
    }
    return -1;
}

// "Bluetooth profile 2" for the 0-based profile 1; "unknown" when the keyboard does not say.
function bluetoothLabelText(activeProfile) {
    return activeProfile === null ? "Bluetooth profile unknown" : "Bluetooth profile " + (activeProfile + 1);
}

// The tooltip of the profile label: the BT_SEL argument of the selected profile.
function bluetoothTooltipText(activeProfile) {
    return "BT_SEL " + (activeProfile === null ? "unknown" : activeProfile);
}

// "active" (the selected profile), "paired" (a bonded host) or "empty".
function profileKind(profile) {
    if (profile.active)
        return "active";
    return profile.paired ? "paired" : "empty";
}

function profileTooltip(profile) {
    var parts = [];
    if (profile.active)
        parts.push("active");
    if (profile.paired)
        parts.push(profile.connected ? "paired, connected" : "paired, not connected");
    else
        parts.push(profile.connected ? "connected, not paired" : "empty");
    return "Profile " + (profile.index + 1) + ": " + parts.join(", ");
}

// One chip per profile: its number (1-based), its kind (for the color) and its tooltip.
function profileChips(profiles) {
    return profiles.map(function (profile) {
        return {
            index: profile.index,
            number: profile.index + 1,
            kind: profileKind(profile),
            tooltip: profileTooltip(profile)
        };
    });
}

// "2 paired, 3 empty". A profile that is not paired counts as empty.
function profileLegend(profiles) {
    var paired = profiles.filter(function (profile) {
        return profile.paired;
    }).length;
    return paired + " paired, " + (profiles.length - paired) + " empty";
}

// "Output: USB" with the USB cable state. The USB host state wins over the power-only state.
function outputLine(output) {
    if (!output)
        return "";
    var text = "Output: " + TRANSPORT_LABELS[output.transport];
    if (output.usbReady)
        text += " \u00b7 USB: connected to a computer";
    else if (output.usbPowered)
        text += " \u00b7 USB cable: power only";
    return text;
}

function focusLine(focus) {
    if (!focus)
        return "";
    return "Focus: " + (focus["class"] || "unknown") + ", game: " + (focus.isGame === true ? "yes" : "no");
}

// Everything the widget shows. state is the normalized state or null; registered is true when
// the daemon owns its bus name; errorText is the last error of the daemon loop.
function viewOf(state, registered, errorText) {
    var live = registered === true && state !== null;
    var connected = live && state.connected;
    var shown = connected ? state.battery : { central: null, peripheral: null };
    var lowest = lowestPercent(shown);
    var autoGame = live ? state.autoGame : { enabled: false, gameLayer: null };
    var choices = live ? layerChoices(state.layers) : [];
    var focus = live ? state.focus : null;
    var unsaved = live && state.unsaved;
    var deviceName = live && state.device && state.device.name ? state.device.name : DEFAULT_DEVICE_NAME;
    var layerText = connected ? currentLayerText(state.layer) : NO_VALUE;

    var connectionText = "Connected";
    if (registered !== true)
        connectionText = "Daemon not running";
    else if (state === null)
        connectionText = "Waiting for the daemon";
    else if (!connected)
        connectionText = "Keyboard not connected";

    var rightText = NO_VALUE;
    if (connected)
        rightText = shown.peripheral === null ? NOT_REPORTED : percentText(shown.peripheral);

    var bluetooth = connected && state.bluetooth ? state.bluetooth : null;
    var output = connected && state.output ? state.output : null;
    var profiles = bluetooth ? profileChips(bluetooth.profiles) : [];

    var leftText = percentText(shown.central);
    var lines = [connectionText];
    if (connected)
        lines.push("Layer: " + layerText, "Battery: left " + leftText + ", right " + rightText);
    if (bluetooth)
        lines.push(bluetoothLabelText(bluetooth.activeProfile));
    if (output)
        lines.push(outputLine(output));
    if (unsaved)
        lines.push("Unsaved changes");
    if (live)
        lines.push("Auto game layer: " + (autoGame.enabled ? "on" : "off"));

    return {
        daemonRunning: registered === true,
        daemonDown: DAEMON_DOWN,
        daemonHint: START_HINT,
        live: live,
        connected: connected,
        error: errorText || "",
        connectionText: connectionText,
        deviceName: deviceName,
        layerText: layerText,
        layerTone: connected ? "text" : "unknown",
        leftPercent: shown.central,
        leftText: leftText,
        leftTone: tone(shown.central),
        rightPercent: shown.peripheral,
        rightText: rightText,
        rightTone: connected ? tone(shown.peripheral) : "unknown",
        lowestPercent: lowest,
        lowestText: percentText(lowest),
        lowestTone: tone(lowest),
        unsaved: unsaved,
        autoGameEnabled: autoGame.enabled === true,
        gameLayerId: autoGame.gameLayer,
        gameLayerIndex: choiceIndex(choices, autoGame.gameLayer),
        layerChoices: choices,
        focusText: focusLine(focus),
        hasFocus: focus !== null,
        bluetoothVisible: connected,
        hasBluetooth: bluetooth !== null,
        bluetoothLabel: bluetooth ? bluetoothLabelText(bluetooth.activeProfile) : "",
        bluetoothTooltip: bluetooth ? bluetoothTooltipText(bluetooth.activeProfile) : "",
        profiles: profiles,
        profileLegend: bluetooth ? profileLegend(bluetooth.profiles) : "",
        hasBluetoothNote: connected && bluetooth === null,
        bluetoothNote: connected && bluetooth === null ? BLUETOOTH_NOTE : "",
        hasOutput: output !== null,
        outputText: outputLine(output),
        tooltipMain: deviceName,
        tooltipSub: lines.join("\n")
    };
}
