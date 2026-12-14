"""Game classifier: is the focused window a game? Pure rules over an injectable /proc reader.

classify() reads only what it needs: the window class, the environment of the window
process, and the parent chain (PPid, comm, argv0). Tests pass a fake tree (see tests/fakes.py).

Order of the rules (the first match wins):
  1. pid 0 or below: not a game ("no pid")
  2. launcher windows (Steam, Lutris, Heroic clients): never a game
  3. window class starts with steam_app_: steam
  4. environment of the window process cannot be read: not a game ("unreadable")
  5. SteamAppId / SteamGameId / STEAM_COMPAT_APP_ID with a value other than 0: steam
  6. STEAM_COMPAT_DATA_PATH: proton; LUTRIS_GAME_UUID: lutris
  7. an ancestor (PPid chain, at most 32 steps, stops at pid 1) runs gamescope, proton, wine, lutris or heroic
"""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

LAUNCHER_CLASSES = frozenset(
    {
        "steam",
        "steamwebhelper",
        "lutris",
        "net.lutris.lutris",
        "heroic",
        "com.heroicgameslauncher.hgl",
    }
)
STEAM_CLASS_PREFIX = "steam_app_"
STEAM_ENV_KEYS = ("SteamAppId", "SteamGameId", "STEAM_COMPAT_APP_ID")
MAX_ANCESTORS = 32
COMM_MAX_LENGTH = 15  # the kernel cuts comm to 15 bytes
ANCESTOR_KINDS = {
    "gamescope": "gamescope",
    "gamescope-wl": "gamescope",
    "proton": "proton",
    "umu-run": "proton",
    "wine": "wine",
    "wine64": "wine",
    "wine-preloader": "wine",
    "wine64-preloader": "wine",
    "wineserver": "wine",
    "lutris": "lutris",
    "heroic": "heroic",
    "legendary": "heroic",
    "gogdl": "heroic",
    "nile": "heroic",
}


@dataclass(frozen=True)
class GameInfo:
    is_game: bool
    kind: str | None
    reason: str


@dataclass(frozen=True)
class Focus:
    resource_class: str
    game: GameInfo


class ProcReader(Protocol):
    """Reads /proc/<pid>. Every method raises OSError when the value cannot be read."""

    def environ(self, pid: int) -> Mapping[str, str]: ...

    def comm(self, pid: int) -> str: ...

    def cmdline(self, pid: int) -> list[str]: ...

    def ppid(self, pid: int) -> int: ...


class LinuxProc:
    """The real /proc. Parse errors are reported as OSError, like a failed read."""

    def __init__(self, root: Path = Path("/proc")) -> None:
        self._root = root

    def _read(self, pid: int, name: str) -> bytes:
        return (self._root / str(pid) / name).read_bytes()

    def environ(self, pid: int) -> dict[str, str]:
        env: dict[str, str] = {}
        for entry in self._read(pid, "environ").split(b"\0"):
            key, sep, value = entry.partition(b"=")
            if sep and key:
                env[key.decode("utf-8", "replace")] = value.decode("utf-8", "replace")
        return env

    def comm(self, pid: int) -> str:
        return self._read(pid, "comm").decode("utf-8", "replace").strip("\n")

    def cmdline(self, pid: int) -> list[str]:
        raw = self._read(pid, "cmdline").rstrip(b"\0")
        return [part.decode("utf-8", "replace") for part in raw.split(b"\0")] if raw else []

    def ppid(self, pid: int) -> int:
        for line in self._read(pid, "status").decode("utf-8", "replace").splitlines():
            if line.startswith("PPid:"):
                try:
                    return int(line.partition(":")[2].strip())
                except ValueError as exc:
                    raise OSError(f"bad PPid line for {pid}: {line}") from exc
        raise OSError(f"no PPid line for {pid}")


def classify(pid: int, resource_class: str, proc: ProcReader) -> GameInfo:
    if pid <= 0:
        return GameInfo(False, None, "no pid")
    window_class = resource_class.lower()
    if window_class in LAUNCHER_CLASSES:
        return GameInfo(False, None, "launcher window")
    if window_class.startswith(STEAM_CLASS_PREFIX):
        return GameInfo(True, "steam", "window class steam_app_")
    try:
        env = proc.environ(pid)
    except OSError:
        return GameInfo(False, None, "unreadable")
    for key in STEAM_ENV_KEYS:
        if env.get(key, "").strip() not in ("", "0"):
            return GameInfo(True, "steam", f"env {key}")
    if env.get("STEAM_COMPAT_DATA_PATH"):
        return GameInfo(True, "proton", "env STEAM_COMPAT_DATA_PATH")
    if env.get("LUTRIS_GAME_UUID"):
        return GameInfo(True, "lutris", "env LUTRIS_GAME_UUID")
    ancestor = _game_ancestor(pid, proc)
    if ancestor is not None:
        kind, name = ancestor
        return GameInfo(True, kind, f"ancestor {name}")
    return GameInfo(False, None, "no game marker")


def _game_ancestor(pid: int, proc: ProcReader) -> tuple[str, str] | None:
    current = pid
    for _ in range(MAX_ANCESTORS):
        try:
            parent = proc.ppid(current)
        except OSError:
            return None
        if parent <= 1 or parent == current:
            return None
        found = _kind_of_process(parent, proc)
        if found is not None:
            return found
        current = parent
    return None


def _kind_of_process(pid: int, proc: ProcReader) -> tuple[str, str] | None:
    """The kind and the matched process name of one process, from comm or argv0."""
    try:
        comm = proc.comm(pid)
    except OSError:
        comm = ""
    try:
        argv = proc.cmdline(pid)
    except OSError:
        argv = []
    if comm:
        found = _kind_of_name(comm, prefix_match=len(comm) == COMM_MAX_LENGTH)
        if found is not None:
            return found
    if argv and argv[0]:
        found = _kind_of_name(argv[0].rsplit("/", 1)[-1], prefix_match=False)
        if found is not None:
            return found
    return None


def _kind_of_name(name: str, *, prefix_match: bool) -> tuple[str, str] | None:
    """Look up a process name. A comm cut at 15 bytes may match the start of a longer name."""
    name = name.lower()
    if name in ANCESTOR_KINDS:
        return ANCESTOR_KINDS[name], name
    if prefix_match:
        for key, kind in ANCESTOR_KINDS.items():
            if key.startswith(name):
                return kind, key
    return None
