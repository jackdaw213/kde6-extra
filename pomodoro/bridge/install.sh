#!/usr/bin/env bash
# Install the pomodoro_work_bridge native-messaging host for Zen and Firefox.
# Copies the bridge script to ~/.local/share/pomodoro/ and writes the host
# manifest into each browser's native-messaging-hosts directory. Idempotent.
set -euo pipefail

host_name="pomodoro_work_bridge"
extension_id="screentime-manager@local.fork"

src_dir="$(cd "$(dirname "$0")" && pwd)"
src="$src_dir/pomodoro_work_bridge.py"
dest_dir="$HOME/.local/share/pomodoro"
dest="$dest_dir/pomodoro_work_bridge.py"
manifest_dirs=(
    "$HOME/.mozilla/native-messaging-hosts"
    "$HOME/.zen/native-messaging-hosts"
)

mkdir -p "$dest_dir"
cp "$src" "$dest"
chmod +x "$dest"
echo "installed script: $dest"

# JSON-escape the install path (backslashes and double quotes).
escaped=${dest//\\/\\\\}
escaped=${escaped//\"/\\\"}

manifest=$(cat <<EOF
{
  "name": "$host_name",
  "description": "Pomodoro work minutes for Screen Time Manager",
  "path": "$escaped",
  "type": "stdio",
  "allowed_extensions": ["$extension_id"]
}
EOF
)

for dir in "${manifest_dirs[@]}"; do
    mkdir -p "$dir"
    printf '%s\n' "$manifest" > "$dir/$host_name.json"
    echo "installed manifest: $dir/$host_name.json"
done
