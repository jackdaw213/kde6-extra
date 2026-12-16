# kde6-extra

My KDE Plasma 6 add-ons and modifications. One folder per extension, each
self-contained. This repo is the home for these extensions in git.

- **pomodoro/** — enforced Pomodoro timer as a Plasma 6 panel widget
  (`org.kde.plasma.pomodoro`). Work Blocks expire into a fullscreen rest
  overlay that pauses your media, waits as long as you actually rest, and
  survives reboots on wall-clock deadlines. Presence auto-start, lock-paused
  work, Desk Clock, chimes.
- **snap-assist/** — KWin script which suggests other window thumbnails on
  snap (Plasma 6 port of emvaized's kde-snap-assist; `upstream/` keeps a
  pristine copy of the original and stays untracked).
- **keep-above-outline/** — KWin effect drawing an outline around every
  window with Keep Above enabled (vendored from Powermayer/keep-above-outline,
  GPL-3.0-or-later; amber default). Makes pinned windows identifiable at a
  glance.
- **zmk-monitor/** — monitor and edit a ZMK split keyboard (Sofle, BLE) from
  KDE Plasma 6, without the ZMK Studio app. A Python daemon (`zmkmond`, D-Bus
  service `org.kde.zmkmonitor`) runs as a systemd user service. It serves a
  panel widget (`org.kde.zmkmonitor`) and a keymap editor window.

Not in git: **performance-igpu/** is a local notes folder (progress log and
probe scripts for the AMD iGPU of this PC). It is listed in `.gitignore`.

Install steps live in each folder's README.
