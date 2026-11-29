#!/usr/bin/env bash
# Rebuild keep-above-outline against the installed KWin and install it.
# KWin loads an effect only if it was built for the same KWin version
# ("was built for a different version of KWin and needs to be rebuilt").
# The pacman hook from install-pacman-hook.sh runs this after each kwin install/upgrade.
# By hand: sudo ./rebuild-on-kwin-update.sh
# X11 session: sudo KWIN_BACKEND=X11 ./rebuild-on-kwin-update.sh
set -euo pipefail

src=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
if (( EUID != 0 )); then
    echo "Run with sudo (the pacman hook runs it as root)." >&2
    exit 1
fi

# The build runs as the owner of the source tree; only the install step runs as root.
owner=$(stat -c %U "$src")
home=$(getent passwd "$owner" | cut -d: -f6)
build=$home/.cache/keep-above-outline-build
gen=()
if command -v ninja >/dev/null; then gen=(-G Ninja); fi

echo "keep-above-outline: building for kwin $(pacman -Q kwin | awk '{print $2}') as $owner"
# clean build: the plugin must match the installed KWin exactly
runuser -u "$owner" -- rm -rf "$build"
runuser -u "$owner" -- cmake -B "$build" -S "$src" "${gen[@]}" \
    -DKWIN_BACKEND="${KWIN_BACKEND:-WAYLAND}" -DCMAKE_BUILD_TYPE=Release >/dev/null
runuser -u "$owner" -- cmake --build "$build"
cmake --install "$build"
echo "keep-above-outline: installed. Log out and in to load it."
