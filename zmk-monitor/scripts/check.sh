#!/usr/bin/env bash
# THE GATE for zmk-monitor (PLAN.md "Gate"). Exits 0 only if every stage passes.
# Stages whose files do not exist yet print SKIP and do not fail.
# Hermetic: config and runtime dirs point at a temp dir (~/.config is read-only in the sandbox).
set -u

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)" || exit 2
cd "$root" || exit 2

scratch="$(mktemp -d)" || exit 2
trap 'rm -rf "$scratch"' EXIT
export XDG_CONFIG_HOME="$scratch/config" XDG_RUNTIME_DIR="$scratch/runtime"
mkdir -p "$XDG_CONFIG_HOME" "$XDG_RUNTIME_DIR" && chmod 700 "$XDG_RUNTIME_DIR" || exit 2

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

stage "3. qmllint (widget and editor QML)"
mapfile -t qml_files < <(find plasmoid editor -name '*.qml' 2>/dev/null | sort)
if [ "${#qml_files[@]}" -eq 0 ]; then
    skip "no widget or editor QML files yet"
elif qmllint "${qml_files[@]}"; then
    pass "qmllint ${#qml_files[@]} file(s)"
else
    fail "qmllint"
fi

stage "4. qmltestrunner (tests/tst_*.qml)"
mapfile -t qml_tests < <(find tests -maxdepth 1 -name 'tst_*.qml' 2>/dev/null | sort)
if [ "${#qml_tests[@]}" -eq 0 ]; then
    skip "no tests/tst_*.qml files yet"
else
    qml_ok=1
    for test_file in "${qml_tests[@]}"; do
        if ! QT_QPA_PLATFORM=offscreen qmltestrunner -platform offscreen -input "$test_file"; then
            qml_ok=0
        fi
    done
    if [ "$qml_ok" -eq 1 ]; then pass "qmltestrunner ${#qml_tests[@]} file(s)"; else fail "qmltestrunner"; fi
fi

stage "5. KWin script syntax (kwin/focus.js)"
if [ ! -f kwin/focus.js ]; then
    skip "kwin/focus.js does not exist yet"
elif command -v node >/dev/null 2>&1; then
    if node --check kwin/focus.js; then pass "node --check"; else fail "node --check kwin/focus.js"; fi
else
    if python3 - <<'PY'
import sys
from PySide6.QtQml import QJSEngine

source = open("kwin/focus.js", encoding="utf-8").read()
result = QJSEngine().evaluate("(function () {\n" + source + "\n})")
if result.isError():
    print(result.toString())
    sys.exit(1)
PY
    then pass "QJSEngine parse"; else fail "QJSEngine parse kwin/focus.js"; fi
fi

printf '\n'
if [ "$failures" -eq 0 ]; then
    echo "GATE: PASS"
    exit 0
fi
echo "GATE: FAIL ($failures stage(s) failed)"
exit 1
