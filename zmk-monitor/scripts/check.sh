#!/usr/bin/env bash
# THE GATE for zmk-monitor (README.md, "Tests and gate"). Exits 0 only if every stage passes.
# Stages whose files do not exist yet print SKIP and do not fail.
# Hermetic: config and runtime dirs point at a temp dir (~/.config is read-only in the sandbox),
# and the session bus address points at a socket that does not exist, so no daemon can answer.
set -u

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)" || exit 2
cd "$root" || exit 2

scratch="$(mktemp -d)" || exit 2
trap 'rm -rf "$scratch"' EXIT
export XDG_CONFIG_HOME="$scratch/config" XDG_RUNTIME_DIR="$scratch/runtime" XDG_CACHE_HOME="$scratch/cache"
export DBUS_SESSION_BUS_ADDRESS="unix:path=$scratch/no-session-bus"
mkdir -p "$XDG_CONFIG_HOME" "$XDG_RUNTIME_DIR" "$XDG_CACHE_HOME" && chmod 700 "$XDG_RUNTIME_DIR" || exit 2

# Qt 6 tools. /usr/bin/qmllint and /usr/bin/qmltestrunner are the Qt 5 builds: do not use them.
QT6_BIN="${QT6_BIN:-/usr/lib/qt6/bin}"
QT6_QML="${QT6_QML:-/usr/lib/qt6/qml}"

failures=0
stage() { printf '\n== %s\n' "$1"; }
pass() { printf 'PASS: %s\n' "$1"; }
skip() { printf 'SKIP: %s\n' "$1"; }
fail() { printf 'FAIL: %s\n' "$1"; failures=$((failures + 1)); }

stage "1. byte-compile"
if python3 -m compileall -q daemon; then pass "daemon/"; else fail "compileall daemon/"; fi
if [ -d editor ]; then
    if python3 -m compileall -q editor; then pass "editor/"; else fail "compileall editor/"; fi
else
    skip "editor/ does not exist yet"
fi

stage "2. unit tests"
if python3 -m unittest discover -s daemon/tests -t daemon; then
    pass "daemon unit tests"
else
    fail "daemon unit tests"
fi

stage "2b. editor unit tests (no Qt window; the fake bus answers from the Sofle fixture)"
if [ ! -d editor/tests ]; then
    skip "editor/tests does not exist yet"
elif python3 -m unittest discover -s editor/tests -t editor -p 'test_*.py'; then
    pass "editor unit tests"
else
    fail "editor unit tests"
fi

stage "2c. editor QML smoke test (offscreen: the window loads and draws the keymap)"
if [ ! -d editor/tests ]; then
    skip "editor/tests does not exist yet"
elif QT_QPA_PLATFORM=offscreen timeout 120 python3 -m unittest discover -s editor/tests -t editor -p 'smoke_*.py'; then
    pass "editor QML smoke test"
else
    fail "editor QML smoke test"
fi

stage "3. qmllint (widget, editor and test QML, plus the widget JS; no output allowed)"
mapfile -t qml_files < <(find plasmoid editor tests -name '*.qml' -o -name '*.js' 2>/dev/null | sort)
if [ "${#qml_files[@]}" -eq 0 ]; then
    skip "no widget or editor QML files yet"
elif "$QT6_BIN/qmllint" -I "$QT6_QML" "${qml_files[@]}" > "$scratch/qmllint.txt" 2>&1 \
        && [ ! -s "$scratch/qmllint.txt" ]; then
    pass "qmllint ${#qml_files[@]} file(s)"
else
    cat "$scratch/qmllint.txt"
    fail "qmllint"
fi

stage "4. qmltestrunner (tests/tst_*.qml)"
mapfile -t qml_tests < <(find tests -maxdepth 1 -name 'tst_*.qml' 2>/dev/null | sort)
if [ "${#qml_tests[@]}" -eq 0 ]; then
    skip "no tests/tst_*.qml files yet"
else
    qml_ok=1
    for test_file in "${qml_tests[@]}"; do
        # The timeout turns a frozen runner into a FAIL instead of a hung gate.
        if ! QT_QPA_PLATFORM=offscreen timeout 120 "$QT6_BIN/qmltestrunner" -platform offscreen -input "$test_file"; then
            qml_ok=0
        fi
    done
    if [ "$qml_ok" -eq 1 ]; then pass "qmltestrunner ${#qml_tests[@]} file(s)"; else fail "qmltestrunner"; fi
fi

stage "5. KWin script syntax (kwin/focus.js)"
if [ ! -f kwin/focus.js ]; then
    fail "kwin/focus.js is missing"
elif command -v node >/dev/null 2>&1; then
    if node --check kwin/focus.js; then pass "node --check"; else fail "node --check kwin/focus.js"; fi
else
    if python3 - <<'PY'
import sys
from PySide6.QtCore import QCoreApplication
from PySide6.QtQml import QJSEngine

# Qt needs an application object. The engine must stay alive while its result is read.
app = QCoreApplication.instance() or QCoreApplication([])
engine = QJSEngine()
source = open("kwin/focus.js", encoding="utf-8").read()
result = engine.evaluate("(function () {\n" + source + "\n})")
if result.isError():
    print(result.toString())
    sys.exit(1)
PY
    then pass "QJSEngine parse"; else fail "QJSEngine parse kwin/focus.js"; fi
fi

stage "6. installer and widget metadata"
if [ ! -f install.sh ]; then
    fail "install.sh is missing"
elif bash -n install.sh; then
    pass "bash -n install.sh"
    if command -v shellcheck >/dev/null 2>&1; then
        if shellcheck install.sh scripts/check.sh; then pass "shellcheck"; else fail "shellcheck"; fi
    else
        skip "shellcheck is not installed"
    fi
else
    fail "bash -n install.sh"
fi
if [ -f plasmoid/metadata.json ] && python3 -m json.tool plasmoid/metadata.json > /dev/null; then
    pass "plasmoid/metadata.json is valid JSON"
else
    fail "plasmoid/metadata.json"
fi

printf '\n'
if [ "$failures" -eq 0 ]; then
    echo "GATE: PASS"
    exit 0
fi
echo "GATE: FAIL ($failures stage(s) failed)"
exit 1
