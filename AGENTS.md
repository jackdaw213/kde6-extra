# AGENTS.md

## Purpose
My KDE Plasma 6 add-ons: `pomodoro/` (panel timer), `snap-assist/` (KWin script),
`keep-above-outline/` (KWin effect), `zmk-monitor/` (keyboard daemon, widget, editor).
`performance-igpu/` is a local notes folder and is not in git.

## Layout
- `pomodoro/`: plasmoid (`plasmoid/`), QML tests (`tests/`), state machine
  (`plasmoid/contents/ui/pomodoro-machine.js`), bridge (`bridge/`), docs (`CONTEXT.md`,
  `docs/SPEC*.md`, `docs/adr/`), `TODOs.md`, `scripts/check.sh`.
- `snap-assist/`: KWin script. `upstream/` is an untracked copy of the upstream repo.
- `keep-above-outline/`: KWin effect (C++, CMake) and the pacman hook scripts.
- `zmk-monitor/`: `daemon/` (Python), `editor/` (PySide6), `plasmoid/`, `kwin/`,
  `tests/` (QML), `scripts/check.sh`, `install.sh`.

## Gate
`make check` runs `pomodoro/scripts/check.sh` and `zmk-monitor/scripts/check.sh`.
It must exit 0 before a merge. The scripts write cache files into their folders.

## Invariants
- Docs state the current state as facts. No dates, history, or plan labels.
- ADRs are decision records. Edit only their status lines and dates; keep the bodies.
- Do not commit secrets, MAC or Bluetooth addresses, device serial numbers, or LAN addresses.
