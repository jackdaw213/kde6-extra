# zmk-monitor: plan

Monitor and edit a ZMK split keyboard (Sofle, nice!nano v2, BLE) from KDE Plasma 6.
No ZMK Studio app: the widget and its editor speak the Studio RPC protocol themselves.

## Known facts (probed 2026, see docs/)

- Sofle `EA:C8:C7:1D:29:35` exposes the Studio GATT service `00000000-0196-6107-c967-c5cfb1c2482a`,
  char `00000001-…` (read, write, indicate). Probe: get_device_info → name "Sofle"; lock state UNLOCKED
  (`CONFIG_ZMK_STUDIO_LOCKING=n`). Frames in `docs/sofle-probe-frames.hex`.
- Framing: SOF 0xAB, ESC 0xAC, EOF 0xAD; ESC precedes any of the three inside a payload.
  Device → host messages are `zmk.studio.Response` (request_response = 1, notification = 2).
- Schema: `docs/proto/upstream/*.proto` (stock), `docs/proto/fork/*.proto` (combos = subsystem 6).
- Battery today: BlueZ `org.bluez.Battery1` gives the central (left) half only.
- Stock ZMK and Studio cannot report the active layer or set a layer. A firmware module is needed.
- Firmware repo: `~/GitHub/Wireless-SofleV2-with-Homerow-Trackpoint-ZMK` (ZMK v0.3, already a Zephyr module).
- Combo editing needs the fork `danielsvane/zmk@customkeyboards` (ZMK main, Zephyr 4.1).

## Architecture

```
 KWin script (loaded at runtime via org.kde.KWin /Scripting) ──FocusChanged(pid,class,caption)──┐
                                                                                                ▼
 Sofle ⇄ BlueZ (system bus) ⇄ zmkmond (Python, python-dbus, GLib) ⇄ session bus org.kde.zmkmonitor
                                   │  Studio RPC client (keymap, behaviors, combos)              ▲   ▲
                                   │  hostlink feed (layer, battery L/R) + set-layer command     │   │
                                   │  game classifier + auto-layer policy                        │   │
                                   └──────────────────────────────────────────────────────────── │   │
 Plasma widget (QML): WaitState(seq) long-poll via org.kde.plasma.workspace.dbus ─────────────────┘   │
 Editor window (PySide6 + QML): QtDBus calls and signals ──────────────────────────────────────────────┘
```

- `zmkmond` is the only process that talks to the keyboard. It owns request ids and the frame decoder.
- Complex data crosses D-Bus as JSON strings (keymap, layouts, behaviors, combos, state).
- `WaitState(seq)` returns at once when state seq > the caller's seq, else on the next change, else after 20 s
  with unchanged state (below the 25 s D-Bus default timeout). No polling timer in the widget.

## Folder layout (kde6-extra/zmk-monitor/)

```
daemon/zmkmon/     proto.py (protobuf wire codec), framing.py, studio.py (typed RPC client),
                   bluez.py (GATT transport), hostlink.py, games.py, policy.py, service.py (D-Bus), __main__.py
daemon/tests/      unittest, no hardware (fake transport, fake /proc tree)
kwin/focus.js      KWin focus reporter
plasmoid/          org.kde.zmkmonitor widget (metadata.json, contents/ui/*.qml)
editor/            PySide6 app: zmk_editor.py + qml/
tests/             qmltestrunner tests for the widget
scripts/check.sh   THE GATE
install.sh         operator-run: systemd user unit, kpackagetool6 widget, desktop file
```

Firmware module lives in the ZMK repo: `src/hostlink.c`, `Kconfig`, `CMakeLists.txt` (zephyr/module.yml exists).

## Gate

`zmk-monitor/scripts/check.sh` exits 0 only if all pass:
1. `python3 -m compileall -q daemon editor`
2. `python3 -m unittest discover -s daemon/tests -t daemon` (from zmk-monitor/)
3. `qmllint` on every widget and editor QML file
4. `qmltestrunner -platform offscreen` on `tests/tst_*.qml`
5. `node --check kwin/focus.js` if node exists, else a QJSEngine parse via PySide6
Hermetic: XDG_CONFIG_HOME and XDG_RUNTIME_DIR point at a mktemp dir (read-only ~/.config in the sandbox).
Firmware gate: the GitHub Actions build of the ZMK repo is green.

## Phases (one branch + worktree each, squash merge to main)

### P1 `feat/zmk-daemon-core`
- Protobuf wire codec for the schema in docs/proto (varint, zigzag sint32, len-delimited, packed repeated).
- Frame encoder/decoder (stream, handles split GATT values and escaped bytes).
- Studio client: request ids, response matching, 5 s timeout, meta errors as exceptions, notifications as callbacks.
- BlueZ transport: find the device by the Studio service UUID among connected devices; StartNotify; WriteValue;
  reconnect on InterfacesAdded/Connected changes. Battery from Battery1.
- D-Bus service `org.kde.zmkmonitor` `/org/kde/zmkmonitor` iface `org.kde.zmkmonitor1`:
  `GetState()->s`, `WaitState(u seq)->s` (async), `GetKeymap()->s`, `GetPhysicalLayouts()->s`, `GetBehaviors()->s`
  (cached id→details), `SetBinding(u layerId, i keyPos, i behaviorId, u p1, u p2)->s`,
  `AddLayer()`, `RemoveLayer(u index)`, `MoveLayer(u from, u to)`, `RenameLayer(u id, s name)`,
  `SaveChanges()->s`, `DiscardChanges()->s`, `CheckUnsaved()->b`; signal `StateChanged(s json)`.
  State JSON: `{seq, connected, device:{name,address}, battery:{central, peripheral|null}, layer:{index,name}|null,
  unsaved, autoGame:{enabled, active, gameLayer}, focus:{class, isGame, kind}}`.
- Acceptance: gate green; unit tests decode the 4 real frames in docs/sofle-probe-frames.hex
  (device name "Sofle", lock UNLOCKED, physical layout "Sofle" with key list, behavior id list);
  live read-only run on the Sofle prints keymap with 4 layers named default/lower/raise/adjust.

### P2 `feat/zmk-plasmoid`
- Compact: layer name + lowest battery %. Popup: device, L/R battery bars, layer, unsaved flag,
  Auto game layer switch, game layer picker, focus kind, "Edit keymap…" (launches editor), daemon-missing hint.
- Acceptance: gate green; qmltestrunner tests drive the UI with fake state JSON for connected,
  disconnected, peripheral-null, and daemon-missing states.

### P3 `feat/zmk-editor`
- Window: physical layout drawn from KeyPhysicalAttrs (units: 1/100 key, rotation r around rx,ry),
  layer tabs, key labels (HID usage names for &kp, layer names for &mo/&tog/&lt, behavior display names),
  click key → binding editor built from behavior metadata (nil/constant/range/hid_usage/layer_id),
  HID usage picker with search and modifier checkboxes, layer add/remove/rename/move, Save/Discard bar.
- Acceptance: gate green; unit tests for HID usage encode/decode and label rendering; manual run shows
  the Sofle layout and a key change round-trips (operator approves the live write).

### P4 firmware (ZMK repo) `feat/hostlink-module` — needs operator approval to push and to flash
- west.yml → `danielsvane/zmk@customkeyboards`; build.yaml/board names updated for ZMK main.
- Module `zmk-hostlink`, Kconfig `CONFIG_ZMK_HOSTLINK` (central only, depends on ZMK_BLE).
  GATT service (new random 128-bit UUID) with:
  - STATE (read, notify): `[u8 version=1][u8 highest_layer_index][u32 LE active_layer_id_mask][u8 central_batt][u8 peripheral_batt]`,
    255 = unknown. Notify only when bytes change. Sources: zmk_layer_state_changed,
    zmk_battery_state_changed, zmk_peripheral_battery_state_changed.
  - COMMAND (write, BT_GATT_PERM_WRITE_ENCRYPT): `[u8 op][u8 layer_id]`, op 1 activate, 2 deactivate, 3 layer_to.
    Executes on the system work queue, not in the BT RX thread.
- `CONFIG_ZMK_SPLIT_BLE_CENTRAL_BATTERY_LEVEL_FETCHING=y`, Studio stays on, locking stays off.
- Acceptance: CI build green for sofle_left, sofle_right, settings_reset; after flashing both halves,
  BlueZ shows the new service and STATE notifies on a layer key press.

### P5 `feat/zmk-auto-game-layer` (after P4 is flashed)
- Daemon reads STATE (layer + both batteries) and writes COMMAND.
- KWin script loaded via `/Scripting loadScript(path, "zmkmonitor-focus")` + `start()`; reports
  `workspace.windowActivated` → `FocusChanged(i pid, s resourceClass, s resourceName, s caption)`.
- Game classifier (pure, tested on a fake /proc): game when class starts `steam_app_`, or env has
  SteamAppId/SteamGameId/STEAM_COMPAT_APP_ID ≠ 0, STEAM_COMPAT_DATA_PATH, or LUTRIS_GAME_UUID, or an ancestor
  process is gamescope, proton, wine*, lutris, heroic, legendary, gogdl, nile. The launcher's own window
  (Steam, Lutris, Heroic client) is not a game.
- Policy: focus game → activate game layer; focus non-game → deactivate game layer (back to default).
  Re-apply on keyboard reconnect. Off switch persists in ~/.config/zmk-monitor/config.json.
- Acceptance: gate green; tests for classifier and policy transitions; live: alt-tab between a Steam game
  and a browser switches the layer, shown in the widget.

### P6 `feat/zmk-combos` (after P4 is flashed)
- Codec + client for subsystem 6; D-Bus `GetCombos/SetCombo/AddCombo/RemoveCombo`;
  editor tab: list, pick keys on the layout, binding editor reuse, layer mask, timeout, save/discard.
- Acceptance: gate green; codec tests; live add/remove of a test combo (operator approves).
