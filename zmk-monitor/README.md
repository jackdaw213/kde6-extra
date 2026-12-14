# zmk-monitor

Monitor and edit a ZMK split keyboard (Sofle, BLE) from KDE Plasma 6, without the
ZMK Studio app. Design and phases: [PLAN.md](PLAN.md).

## What is here (phase P1)

`daemon/zmkmon/` is `zmkmond`, a Python daemon:

- `proto.py`, `messages.py`: protobuf wire codec and the ZMK Studio schema (no dependencies).
- `framing.py`: SOF/ESC/EOF frame layer; handles split GATT values.
- `studio.py`: Studio RPC client (request ids, 5 s timeout, error mapping, notifications).
- `bluez.py`: finds connected keyboards by the Studio service UUID; wraps the GATT characteristic.
- `session.py`: one keyboard session with cached device data; writes refresh the cache.
- `state.py`: state JSON and the `WaitState` long-poll waiters.
- `hid.py`: HID usage names (keyboard page 0x07, consumer page 0x0C) and the modifier wrappers; encode, decode, labels.
- `keymap_export.py`: live keymap (from a backup file) to ZMK keymap text, based on the repo's `sofle.keymap`.
- `service.py`: the D-Bus service. `views.py`: JSON shapes. `__main__.py`: command line.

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

## Tests and gate

```sh
scripts/check.sh      # the gate: compile, unit tests, QML and KWin stages (SKIP when no files)
```

The unit tests use a fake keyboard (`daemon/tests/fakes.py`). They need no hardware and no bus.

## D-Bus API

Bus name `org.kde.zmkmonitor`, object `/org/kde/zmkmonitor`, interface `org.kde.zmkmonitor1`.
JSON values are strings. Errors use the name `org.kde.zmkmonitor.Error`; the message starts
with `NOT_CONNECTED`, `DEVICE_REFUSED`, `TIMEOUT` or `DISCONNECTED`.

| Method | Signature | Notes |
|---|---|---|
| `GetState` | `() -> s` | State JSON: `seq, connected, device, battery, layer, unsaved, autoGame, focus` |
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
| signal `StateChanged` | `(s json)` | Sent after every state change |

The `device` object is `{name, address, locked}`; it is `null` when no keyboard is connected.
`battery.peripheral` is always `null` in P1. `layer`, `autoGame` and `focus` are placeholders until P5.
