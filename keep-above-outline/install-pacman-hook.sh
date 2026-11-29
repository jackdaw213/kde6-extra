#!/usr/bin/env bash
# Arch: install a pacman hook that rebuilds keep-above-outline after each kwin
# install/upgrade, then rebuild once now. Idempotent.
#   sudo ./install-pacman-hook.sh          install the hook and rebuild
#   ./install-pacman-hook.sh --dry-run     show the hook file and the steps
# Remove the hook: sudo rm /etc/pacman.d/hooks/90-keep-above-outline.hook
set -euo pipefail

here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
hook=/etc/pacman.d/hooks/90-keep-above-outline.hook
dry=0
[[ ${1:-} == --dry-run ]] && dry=1
if (( ! dry && EUID != 0 )); then
    echo "Run with sudo, or use --dry-run." >&2
    exit 1
fi

tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
cat > "$tmp" <<EOF
# keep-above-outline: KWin loads an effect only if it was built for the same KWin version.
[Trigger]
Operation = Install
Operation = Upgrade
Type = Package
Target = kwin

[Action]
Description = Rebuilding keep-above-outline for the new KWin...
When = PostTransaction
Exec = $here/rebuild-on-kwin-update.sh
EOF

echo "== pacman hook $hook"
if cmp -s "$tmp" "$hook"; then
    echo "  already installed"
elif (( dry )); then
    echo "+ install -Dm644 (this content) $hook"
    sed 's/^/    /' "$tmp"
else
    install -Dm644 "$tmp" "$hook"
    echo "  installed"
fi

echo "== rebuild now"
if (( dry )); then
    echo "+ $here/rebuild-on-kwin-update.sh"
else
    "$here/rebuild-on-kwin-update.sh"
fi
