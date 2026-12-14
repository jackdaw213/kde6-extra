#!/usr/bin/env bash
# Installs the zmk-monitor daemon as a systemd user service and installs or upgrades the
# "ZMK Keyboard" widget. Run it on the desktop: ./install.sh. Running it again is safe.
#
#   - writes ~/.config/systemd/user/zmk-monitor.service (only when the content changed)
#   - enables the service and restarts it, so it runs the current daemon code
#   - installs the widget with kpackagetool6, or upgrades it when it is already installed
set -euo pipefail

readonly service="zmk-monitor.service"
readonly widget_id="org.kde.zmkmonitor"

root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
daemon_dir="$root/daemon"
widget_dir="$root/plasmoid"
unit_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
unit_path="$unit_dir/$service"

die() {
    echo "install.sh: $*" >&2
    exit 1
}

python_bin="$(command -v python3)" || die "python3 is not on PATH"
[ -f "$daemon_dir/zmkmon/__main__.py" ] || die "the daemon is missing in $daemon_dir"
[ -f "$widget_dir/metadata.json" ] || die "the widget is missing in $widget_dir"

render_unit() {
    cat <<EOF
[Unit]
Description=ZMK keyboard monitor daemon (zmk-monitor)
PartOf=graphical-session.target
After=graphical-session.target

[Service]
Type=simple
WorkingDirectory=$daemon_dir
ExecStart=$python_bin -m zmkmon
Restart=on-failure
RestartSec=5

[Install]
WantedBy=graphical-session.target
EOF
}

mkdir -p "$unit_dir"
new_unit="$(render_unit)"
if [ ! -f "$unit_path" ] || [ "$(cat "$unit_path")" != "$new_unit" ]; then
    printf '%s\n' "$new_unit" > "$unit_path.tmp"
    mv "$unit_path.tmp" "$unit_path"
    echo "wrote $unit_path"
fi

systemctl --user daemon-reload
systemctl --user reenable "$service"
systemctl --user restart "$service"
echo "service $service: enabled and running"

command -v kpackagetool6 >/dev/null 2>&1 || die "kpackagetool6 is not on PATH; install the widget by hand"
if kpackagetool6 --type Plasma/Applet --show "$widget_id" >/dev/null 2>&1; then
    kpackagetool6 --type Plasma/Applet --upgrade "$widget_dir"
    echo "widget $widget_id: upgraded"
else
    kpackagetool6 --type Plasma/Applet --install "$widget_dir"
    echo "widget $widget_id: installed"
fi
echo "Restart plasmashell to load the widget code, or log out and in."
