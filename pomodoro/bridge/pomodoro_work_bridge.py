#!/usr/bin/env python3
"""Native-messaging host exposing the Pomodoro work-today state to Screen Time Manager.

Each run handles one request: a 4-byte little-endian uint32 length followed by
UTF-8 JSON on stdin, answered with the same framing on stdout.

Requests:
  {"type": "workToday"}  -> {"dayKey", "workedMinutes", "updatedAt"} from the state
                            file, or {"dayKey": null, "workedMinutes": 0,
                            "updatedAt": 0} if the file is missing or invalid.
  anything else          -> {"error": "unsupported"}

State file (read-only): $POMODORO_WORK_STATE, else $XDG_STATE_HOME/pomodoro/
work-today.json, else ~/.local/state/pomodoro/work-today.json.
"""

import json
import math
import os
import re
import struct
import sys

MAX_REQUEST_BYTES = 1024 * 1024
DAY_KEY_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")  # used with fullmatch
EMPTY_WORK = {"dayKey": None, "workedMinutes": 0, "updatedAt": 0}
UNSUPPORTED = {"error": "unsupported"}


def state_path():
    """Return the path of the Pomodoro work-today state file."""
    override = os.environ.get("POMODORO_WORK_STATE")
    if override:
        return override
    xdg_state = os.environ.get("XDG_STATE_HOME")
    if xdg_state:
        return os.path.join(xdg_state, "pomodoro", "work-today.json")
    return os.path.expanduser("~/.local/state/pomodoro/work-today.json")


def _reject_constant(name):
    """Refuse NaN and Infinity, which json accepts by default."""
    raise ValueError(f"non-finite JSON constant: {name}")


def _is_nonneg_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if isinstance(value, float) and not math.isfinite(value):
        return False
    return value >= 0


def read_work_today():
    """Return the validated state file contents, or the empty state if unusable."""
    try:
        with open(state_path(), encoding="utf-8") as handle:
            data = json.loads(handle.read(), parse_constant=_reject_constant)
    except (OSError, ValueError, RecursionError):
        return dict(EMPTY_WORK)
    if not isinstance(data, dict):
        return dict(EMPTY_WORK)

    day_key = data.get("dayKey")
    minutes = data.get("workedMinutes")
    updated = data.get("updatedAt")
    valid = (
        isinstance(day_key, str)
        and DAY_KEY_RE.fullmatch(day_key) is not None
        and _is_nonneg_number(minutes)
        and _is_nonneg_number(updated)
    )
    if not valid:
        return dict(EMPTY_WORK)
    return {"dayKey": day_key, "workedMinutes": minutes, "updatedAt": updated}


def dispatch(body):
    """Turn one raw request body into the reply object."""
    try:
        message = json.loads(body.decode("utf-8"), parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        return UNSUPPORTED
    if isinstance(message, dict) and message.get("type") == "workToday":
        return read_work_today()
    return UNSUPPORTED


def main():
    header = sys.stdin.buffer.read(4)
    if len(header) < 4:
        return 0  # no request on stdin
    (length,) = struct.unpack("<I", header)
    if length > MAX_REQUEST_BYTES:
        reply = UNSUPPORTED
    else:
        reply = dispatch(sys.stdin.buffer.read(length))

    payload = json.dumps(reply).encode("utf-8")
    sys.stdout.buffer.write(struct.pack("<I", len(payload)) + payload)
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
