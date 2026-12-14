"""Editor tests. zmkmon.hid and the daemon test fixtures live in zmk-monitor/daemon."""

import sys
from pathlib import Path

DAEMON_DIR = Path(__file__).resolve().parents[2] / "daemon"
if str(DAEMON_DIR) not in sys.path:
    sys.path.insert(0, str(DAEMON_DIR))
