# zmk-monitor

Monitor and edit a ZMK split keyboard (Sofle, BLE) from KDE Plasma 6, without the
ZMK Studio app. The widget and the editor speak the Studio RPC protocol themselves.

## Architecture

```
Sofle <-> BlueZ (system bus) <-> zmkmond (Python daemon)
                                   |  session bus org.kde.zmkmonitor
                                   +-- widget (QML, WaitState long-poll)
                                   +-- editor (PySide6, dbus-python)
KWin script kwin/focus.js --FocusChanged--> zmkmond
```

- `zmkmond` is the only process that talks to the keyboard. It owns the request ids and the frame decoder.
- The widget and the editor use only the session bus. Complex data crosses D-Bus as JSON strings.
- `WaitState` times out after 20 s, below the 25 s default D-Bus timeout. The widget has no polling timer.
- The Studio frames start with SOF `0xAB` and end with EOF `0xAD`. ESC `0xAC` precedes any of these bytes inside a payload. The keyboard sends `zmk.studio.Response` messages: `request_response` (1) and `notification` (2).
- The keyboard firmware keeps Studio unlocked (`CONFIG_ZMK_STUDIO_LOCKING=n`).
- The Studio schema is in `docs/proto/upstream` (stock ZMK) and `docs/proto/fork` (combos, subsystem 6).

## What is here

`daemon/zmkmon/` is `zmkmond`, a Python daemon:

- `proto.py`, `messages.py`: protobuf wire codec and the ZMK Studio schema, with the fork combos
  subsystem (no dependencies). The schema files are in `docs/proto/`.
- `framing.py`: SOF/ESC/EOF frame layer; handles split GATT values.
- `studio.py`: Studio RPC client (request ids, 5 s timeout, error mapping, notifications).
- `bluez.py`: finds connected keyboards by the Studio service UUID; wraps the Studio characteristic and the hostlink feed.
- `session.py`: one keyboard session with cached device data and the hostlink state; writes refresh the cache.
- `hostlink.py`: codec of the firmware feed (STATE value, COMMAND frame). No D-Bus.
- `games.py`: game classifier for the focused window. Reads `/proc` through an injectable reader.
- `policy.py`: auto game layer state machine. Pure: it returns the layer commands to send.
- `kwin.py`: loads `kwin/focus.js` into KWin through `org.kde.kwin.Scripting`.
- `state.py`: state JSON and the `WaitState` long-poll waiters.
- `hid.py`: HID usage names (keyboard page 0x07, consumer page 0x0C) and the modifier wrappers; encode, decode, labels.
- `keymap_export.py`: live keymap (from a backup file) to ZMK keymap text, based on the repo's `sofle.keymap`.
- `config.py`: the settings file (auto game switch and game layer).
- `service.py`: the D-Bus service. `views.py`: JSON shapes. `__main__.py`: command line.

`plasmoid/` is the KDE Plasma 6 widget `org.kde.zmkmonitor` ("ZMK Keyboard").
`kwin/focus.js` is the KWin script that reports the focused window to the daemon.

`editor/` is the keymap editor window (PySide6 and QML). See [Editor](#editor).

## Run

Run from `daemon/`:

```sh
python3 -m zmkmon                       # serve the D-Bus API (session bus)
python3 -m zmkmon serve --no-kwin       # the same, without loading the KWin focus script
python3 -m zmkmon dump                  # JSON summary of the keyboard, then exit
python3 -m zmkmon backup FILE.json      # full JSON backup (layouts, keymap, behaviors, combos), then exit
python3 -m zmkmon export-keymap --backup FILE.json --repo-keymap sofle.keymap [--out OUT]
                                       # ZMK keymap text from a backup; reads two files, no keyboard
```

`export-keymap` writes the repo keymap with the live bindings and layer names. Comments, defines,
behaviors and the other nodes stay as they are. A binding that cannot be written (unknown behavior
or parameter) stops the export with the layer, key and behavior. Nothing is guessed.

`dump` and `backup` send read requests only. Logs go to stderr.

## Widget

The widget shows the state from the daemon. It does not talk to the keyboard.

- Panel: keyboard icon, the current layer (`—` when unknown) and the lowest battery percent.
  The icon and the text turn grey when the keyboard is not connected.
- Popup: device name and connection, with the "Edit keymap…" button at the right end of the
  same row. Battery bars for the left (central) and right half (`not reported` when the right
  half sends no value). Bluetooth: the selected BLE profile and one chip per profile (active,
  paired or empty), with a legend such as `2 paired, 3 empty`. The output row shows the transport
  (USB or Bluetooth) and the USB cable state. Then the current layer, a warning for unsaved changes, the focus line
  (when the desktop reports one), the auto game layer switch and the game layer picker.
  The Bluetooth block needs firmware version 2. Version 1 shows `Profile info needs the new firmware`.
- Daemon not running: the popup shows the command to start it.

The widget reads the state with the `WaitState` long-poll. On an error it retries after a
backoff: 2 s, doubled for each failure, at most 30 s. It stops while the service is missing.

## Install

The operator runs the installer. It is safe to run again after an update:

```sh
./install.sh
```

It writes `~/.config/systemd/user/zmk-monitor.service` (`python3 -m zmkmon`, working folder
`daemon/`, `Restart=on-failure`), enables the service and restarts it. It installs the widget
with `kpackagetool6`, or upgrades it when it is installed. Restart plasmashell, or log out and
in, to load a new widget version.

The editor button starts `editor/zmk_editor.py`. If that file is missing, the button shows `NO_EDITOR`.

## Editor

`editor/zmk_editor.py` opens the keymap editor. Start it from the widget (Edit keymap) or by hand:

```sh
python3 editor/zmk_editor.py            # the window
python3 editor/zmk_editor.py --probe    # read the data, print a JSON summary, exit (no window)
```

The editor talks only to the daemon on the session bus. It never opens the keyboard.

- Look: the window uses the Plasma Qt style (`org.kde.desktop`; Fusion when it is not installed)
  and the Kirigami colors, so it follows the Plasma color scheme. The icon is `input-keyboard`.
- Keys: the physical layout drawn as keycaps, centered. Each key shows its binding: a HID key
  (`Esc`, `Ctrl+C`) in the middle, a layer (`MO raise`) in a tint, a hold-tap with the tap in the
  middle and the hold small at the bottom, `▽` dimmed for transparent, an empty dimmed cap for none.
  Hover a key for the full description.
- Click a key: the panel on the right (about 360 px) shows its behavior and parameters. A key picker
  with search and a grid of modifier boxes gives HID keys. Apply sends `SetBinding`. The daemon error
  text shows on failure. With no key selected, the panel shows a hint, so the board does not move.
- Layers: tabs on the left. The icon buttons on the right add (only when the keymap has a free
  layer), move, rename (a dialog that shows the name error), and remove (asks first).
- Combos: a second tab, when the firmware has combo editing. See [Combos](#combos).
- Bottom bar: unsaved state, Save, Discard (asks first), Backup (JSON, the same format as
  `python3 -m zmkmon backup`). Closing with unsaved changes asks: Save, Discard or Cancel.

Decisions:

- A layer parameter holds the layer ID (`layers[].id`), not the index. ZMK activates a layer by
  its ID (`zmk_keymap_layer_activate(param1)`). The fixture has ID equal to index, so the fixture
  does not prove it. The firmware source does.
- Rotation: `r` is in 1/100 degree, positive is clockwise on screen, as ZMK documents. `rx` and
  `ry` are absolute layout coordinates. The thumb keys of the Sofle use them.
- Writes use typed D-Bus arguments (`u` for uint32). The editor calls the daemon through
  `dbus-python` on a worker thread. QtDBus would send these values as `i` or `x`.

Tests: `editor/tests/` (unit tests and an offscreen QML smoke test). The gate runs them.

## Combos

Combo editing needs the ZMK fork `danielsvane/zmk@customkeyboards`, built with
`CONFIG_ZMK_COMBO_RUNTIME_EDITING=y`. The keyboard has up to 64 combos, and a combo has up to
4 keys. Without this firmware the Combos tab is hidden.

- The Combos tab lists the combos. Each row shows the key labels of the current layer, the output,
  the layers and the timeout. Click a row to edit it. Add combo starts a new combo in the lowest free
  slot of the keyboard.
- A combo needs 2 to 4 keys. Click keys on the drawing to pick them; click a picked key again to
  remove it. The editor refuses a combo whose keys already form another combo on an overlapping layer.
- Layers: check the layers where the combo works. No layer checked means all layers.
- Timeout and require prior idle: milliseconds. -1 is the firmware default.
- Slow release: the firmware option of the combo.
- Output: the same binding panel as for a key.
- Save combo sends `AddCombo` or `SetCombo`. Delete asks first and sends `RemoveCombo`.
- Changes stay in RAM until `SaveChanges`. Save and Discard cover the keymap and the combos. When one
  part fails, the error names it, and the other part is still saved.
- `unsaved` in the state is true when the keymap or the combos have unsaved changes.
- Firmware without combo editing: `GetCombos` returns `supported: false`, and the tab is hidden.

A combo as JSON (one item of `GetCombos`; the argument of `SetCombo` and `AddCombo`):

```json
{"index": 0, "keyPositions": [12, 13], "layers": 0,
 "binding": {"behaviorId": 6, "param1": 458756, "param2": 0},
 "timeoutMs": -1, "requirePriorIdleMs": -1, "slowRelease": false}
```

`layers` is a bit mask of layer IDs: bit n is the layer with ID n, and 0 means all layers.
`AddCombo` ignores `index`. The daemon checks only the value ranges. The editor checks the combo
rules (keys, duplicates, slots, layer IDs). The keyboard makes the last check. Its refusal shows as
`DEVICE_REFUSED` with the keyboard code.

## Firmware feed and auto game layer

The keyboard firmware (ZMK module `zmk-hostlink`) adds a GATT service to the keyboard that
has the Studio service. Stock ZMK and Studio cannot report the active layer or set a layer, so
the module is needed for these. The module source is in the keyboard's ZMK firmware repo:
`src/hostlink.c`, `Kconfig` and `CMakeLists.txt`, with `zephyr/module.yml` for the Zephyr build.
The service has two characteristics:

- STATE (read, notify): the highest active layer index, the active layer ids, and the
  central and peripheral battery levels (255 = unknown). Version 2 (13 bytes) adds the selected
  BLE profile, the profile count, the paired and connected masks, and the output flags. The daemon
  reads both versions: version 1 (8 bytes) has no BLE or output data. The byte layout is in the
  docstring of `daemon/zmkmon/hostlink.py`.
- COMMAND (write with response): `[op, layer_id]`. Op 1 activates the layer, op 2
  deactivates it, op 3 sets the layer. The layer id is 0 to 255.

With stock firmware, the feed is missing. The daemon then uses BlueZ for the central battery,
shows no peripheral battery and no layer, and reports `autoGame.available` as `false`.

The KWin script `kwin/focus.js` sends each window activation to the daemon as
`FocusChanged`. The daemon loads the script when it starts and unloads it when it stops.

A focused window is a game when one rule matches (the rules are in `games.py`):

- The window class starts with `steam_app_`.
- The window process has `SteamAppId`, `SteamGameId` or `STEAM_COMPAT_APP_ID` (not 0),
  `STEAM_COMPAT_DATA_PATH`, or `LUTRIS_GAME_UUID`.
- A parent process, up to 32 levels up, is gamescope, proton, wine, lutris, heroic, legendary,
  gogdl, nile or umu-run.

The launcher windows (Steam, Lutris, Heroic) are never games.

When a game has focus, the switch is on and the keyboard is connected, the daemon activates the
game layer. The default game layer is the layer named `adjust`. When the focus leaves the game,
the daemon deactivates that layer. After a reconnect, the daemon activates it again while a game
has focus. The daemon never turns off a layer that the user turned on.

The daemon logs each layer command. To see them:

```sh
journalctl --user -u zmk-monitor -f
```

## Settings

`$XDG_CONFIG_HOME/zmk-monitor/config.json` (default `~/.config/zmk-monitor/config.json`):

| Key | Type | Default | Meaning |
|---|---|---|---|
| `autoGameEnabled` | bool | `true` | Auto game layer switch |
| `gameLayerId` | int or null | `null` | Layer for games. `null` means the layer named `adjust` |

A missing or broken file gives the defaults. The daemon writes the file when a client calls `SetAutoGame` or `SetGameLayer`.

## Tests and gate

```sh
scripts/check.sh      # the gate: compile, unit tests, QML lint and tests, KWin, installer
```

The gate runs these stages: byte-compile of `daemon/` and `editor/`; the daemon unit tests;
the editor unit tests; the editor QML smoke test; qmllint on every widget and editor QML file
and the widget JavaScript; qmltestrunner on `tests/tst_*.qml`; the syntax of `kwin/focus.js`;
and the installer and widget metadata checks. The gate uses the Qt 6 tools (`/usr/lib/qt6/bin`).
It runs offscreen, with a temp config dir and a session bus address that has no bus.

The unit tests use a fake keyboard (`daemon/tests/fakes.py`). They need no hardware and no bus.
The real-frame test decodes four responses that were captured from the keyboard
(`docs/sofle-probe-frames.hex`).
The QML tests (`tests/tst_*.qml`) use fake state JSON and a fake bus. They do not reach the real bus.

## D-Bus API

Bus name `org.kde.zmkmonitor`, object `/org/kde/zmkmonitor`, interface `org.kde.zmkmonitor1`.
JSON values are strings. Errors use the name `org.kde.zmkmonitor.Error`; the message starts
with a code word: `NOT_CONNECTED`, `DEVICE_REFUSED`, `TIMEOUT`, `DISCONNECTED`, `UNKNOWN_LAYER`,
`WRITE_FAILED`, `NO_EDITOR`, `SPAWN_FAILED`, `NO_HOSTLINK`, `BAD_ARGUMENT` or `NOT_SUPPORTED`
(the firmware has no such feature, for example combo editing).

| Method | Signature | Notes |
|---|---|---|
| `GetState` | `() -> s` | State JSON: `seq, connected, device, battery, layer, layers, unsaved, autoGame, focus, bluetooth, output` |
| `WaitState` | `(u seq) -> s` | Async. Replies at once if `seq` is older; else on the next change; else after 20 s |
| `GetKeymap` | `() -> s` | Async. Layers with bindings (`behaviorId, param1, param2`) |
| `GetPhysicalLayouts` | `() -> s` | Async. Layouts with every key attribute |
| `GetBehaviors` | `() -> s` | Async. Object keyed by behavior id: display name and parameter metadata |
| `SetBinding` | `(u layerId, i keyPos, i behaviorId, u p1, u p2) -> s` | Async. RAM only until `SaveChanges` |
| `AddLayer` | `() -> s` | Async. `{index, layer}` |
| `RemoveLayer` | `(u index) -> s` | Async. `{ok}` |
| `MoveLayer` | `(u start, u dest) -> s` | Async. `{ok}` |
| `RenameLayer` | `(u layerId, s name) -> s` | Async. `{ok}` |
| `SaveChanges` | `() -> s` | Async. Saves the keymap and the combos. `{ok}`. A failed part is named in the error |
| `DiscardChanges` | `() -> s` | Async. Discards the unsaved keymap and combo changes. `{ok}` |
| `CheckUnsaved` | `() -> b` | Async. True when the keymap or the combos have unsaved changes |
| `GetCombos` | `() -> s` | Async. `{supported, combos, maxCombos, maxKeysPerCombo}`. Each combo is in the [Combos](#combos) JSON form |
| `SetCombo` | `(s json) -> s` | Async. The JSON is one combo with its `index`. RAM only until `SaveChanges`. `{ok}` |
| `AddCombo` | `(s json) -> s` | Async. The JSON is one combo; `index` is ignored. The keyboard picks the slot. `{index}` |
| `RemoveCombo` | `(u index) -> s` | Async. RAM only until `SaveChanges`. `{ok}` |
| `SetAutoGame` | `(b enabled) -> s` | Writes `config.json`. `{ok}` |
| `SetGameLayer` | `(u layerId) -> s` | Writes `config.json`. Refused with `UNKNOWN_LAYER` when the keymap is known and has no such layer. `{ok}` |
| `OpenEditor` | `() -> s` | Starts `editor/zmk_editor.py` as a detached process. `{ok}` |
| `SetLayer` | `(u op, u layerId) -> s` | Sends one layer command (1 activate, 2 deactivate, 3 to-layer). Refused with `NOT_CONNECTED`, `NO_HOSTLINK` or `BAD_ARGUMENT`. `{ok}` |
| `FocusChanged` | `(i pid, s resourceClass, s resourceName, s caption) -> ()` | Called by `kwin/focus.js` on each window activation. Clients do not call it. |
| signal `StateChanged` | `(s json)` | Sent after every state change |

The `device` object is `{name, address, locked}`; it is `null` when no keyboard is connected.
`layers` is `[{id, index, name}]` from the keymap cache; it is empty until the keymap is read.
`autoGame` is `{available, enabled, active, gameLayer}`. `available` is `true` when the keyboard has
the hostlink feed. `gameLayer` is the chosen layer or the default (`adjust`). `active` is `true` when
the game layer is active on the keyboard.
`battery` is the feed value when the feed is up; the peripheral value is `null` when the firmware sends 255.
Without the feed, `battery.central` comes from BlueZ and `battery.peripheral` is `null`.
`layer` is `{index, id, name, activeIds}` with the feed, and `null` without it. `id` and `name` are `null`
when the keymap is not read. `focus` is `{class, isGame, kind, reason}`, or `null` until the first report.
The `focus` object has no window title.

`bluetooth` is `{activeProfile, profileCount, profiles}`, or `null`. `activeProfile` is the 0-based
selected BLE profile (the N of `&bt BT_SEL N`), or `null` when the keyboard does not know it.
`profileCount` is the number of profiles (0 to 8). `profiles` has one item per profile:
`{index, paired, connected, active}`. `paired` is true when the profile has a bonded host. `connected`
is true when the profile has a live BLE connection now. `active` is true for the selected profile.

`output` is `{transport, usbPowered, usbReady}`, or `null`. `transport` is `"usb"`, `"ble"` or `"none"`
(no output is selected). `usbPowered` is true when the USB cable gives power. `usbReady` is true when
a USB host has enumerated the keyboard.

Both `bluetooth` and `output` are `null` when no keyboard is connected, when the hostlink feed is
missing, and with firmware version 1.
