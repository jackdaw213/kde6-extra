# zmk-monitor

Monitor and edit a ZMK split keyboard (Sofle, BLE) from KDE Plasma 6, without the
ZMK Studio app. Design and phases: [PLAN.md](PLAN.md).

## What is here (phases P1 and P2)

`daemon/zmkmon/` is `zmkmond`, a Python daemon:

- `proto.py`, `messages.py`: protobuf wire codec and the ZMK Studio schema (no dependencies).
- `framing.py`: SOF/ESC/EOF frame layer; handles split GATT values.
- `studio.py`: Studio RPC client (request ids, 5 s timeout, error mapping, notifications).
- `bluez.py`: finds connected keyboards by the Studio service UUID; wraps the GATT characteristic.
- `session.py`: one keyboard session with cached device data; writes refresh the cache.
- `state.py`: state JSON and the `WaitState` long-poll waiters.
- `hid.py`: HID usage names (keyboard page 0x07, consumer page 0x0C) and the modifier wrappers; encode, decode, labels.
- `keymap_export.py`: live keymap (from a backup file) to ZMK keymap text, based on the repo's `sofle.keymap`.
- `config.py`: the settings file (auto game switch and game layer).
- `service.py`: the D-Bus service. `views.py`: JSON shapes. `__main__.py`: command line.

`plasmoid/` is the KDE Plasma 6 widget `org.kde.zmkmonitor` ("ZMK Keyboard").

## Run

Run from `daemon/`:

```sh
python3 -m zmkmon                       # serve the D-Bus API (session bus)
python3 -m zmkmon dump                  # JSON summary of the keyboard, then exit
python3 -m zmkmon backup FILE.json      # full JSON backup (layouts, keymap, behaviors), then exit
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
- Popup: device name and connection, battery bars for the left (central) and right half
  (`not reported` when the right half sends no value), the current layer, a warning for
  unsaved changes, the auto game layer switch, the game layer picker, the focus line
  (when the desktop reports one) and the "Edit keymap…" button.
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

The editor button starts `editor/zmk_editor.py`. That file comes in phase P3. Until then the
button shows `NO_EDITOR`.

## Settings

`$XDG_CONFIG_HOME/zmk-monitor/config.json` (default `~/.config/zmk-monitor/config.json`):

| Key | Type | Default | Meaning |
|---|---|---|---|
| `autoGameEnabled` | bool | `true` | Auto game layer switch (active from P5) |
| `gameLayerId` | int or null | `null` | Layer for games. `null` means the layer named `adjust` |

A missing or broken file gives the defaults. The daemon writes the file when a client calls `SetAutoGame` or `SetGameLayer`.

## Tests and gate

```sh
scripts/check.sh      # the gate: compile, unit tests, QML lint and tests, KWin, installer
```

The gate uses the Qt 6 tools (`/usr/lib/qt6/bin`). It runs offscreen, with a temp config dir
and a session bus address that has no bus.

The unit tests use a fake keyboard (`daemon/tests/fakes.py`). They need no hardware and no bus.
The QML tests (`tests/tst_*.qml`) use fake state JSON and a fake bus. They do not reach the real bus.

## D-Bus API

Bus name `org.kde.zmkmonitor`, object `/org/kde/zmkmonitor`, interface `org.kde.zmkmonitor1`.
JSON values are strings. Errors use the name `org.kde.zmkmonitor.Error`; the message starts
with a code word: `NOT_CONNECTED`, `DEVICE_REFUSED`, `TIMEOUT`, `DISCONNECTED`, `UNKNOWN_LAYER`,
`WRITE_FAILED`, `NO_EDITOR` or `SPAWN_FAILED`.

| Method | Signature | Notes |
|---|---|---|
| `GetState` | `() -> s` | State JSON: `seq, connected, device, battery, layer, layers, unsaved, autoGame, focus` |
| `WaitState` | `(u seq) -> s` | Async. Replies at once if `seq` is older; else on the next change; else after 20 s |
| `GetKeymap` | `() -> s` | Async. Layers with bindings (`behaviorId, param1, param2`) |
| `GetPhysicalLayouts` | `() -> s` | Async. Layouts with every key attribute |
| `GetBehaviors` | `() -> s` | Async. Object keyed by behavior id: display name and parameter metadata |
| `SetBinding` | `(u layerId, i keyPos, i behaviorId, u p1, u p2) -> s` | Async. RAM only until `SaveChanges` |
| `AddLayer` | `() -> s` | Async. `{index, layer}` |
| `RemoveLayer` | `(u index) -> s` | Async. `{ok}` |
| `MoveLayer` | `(u start, u dest) -> s` | Async. `{ok}` |
| `RenameLayer` | `(u layerId, s name) -> s` | Async. `{ok}` |
| `SaveChanges` | `() -> s` | Async. `{ok}` |
| `DiscardChanges` | `() -> s` | Async. `{ok}` |
| `CheckUnsaved` | `() -> b` | Async |
| `SetAutoGame` | `(b enabled) -> s` | Writes `config.json`. `{ok}` |
| `SetGameLayer` | `(u layerId) -> s` | Writes `config.json`. Refused with `UNKNOWN_LAYER` when the keymap is known and has no such layer. `{ok}` |
| `OpenEditor` | `() -> s` | Starts `editor/zmk_editor.py` as a detached process. `{ok}` |
| signal `StateChanged` | `(s json)` | Sent after every state change |

The `device` object is `{name, address, locked}`; it is `null` when no keyboard is connected.
`layers` is `[{id, index, name}]` from the keymap cache; it is empty until the keymap is read.
`autoGame` is `{enabled, active, gameLayer}`. `gameLayer` is the chosen layer or the default
(`adjust`); `active` is always `false` until P5.
`battery.peripheral` is always `null` until the firmware reports it. `layer` and `focus` are placeholders until P5.
