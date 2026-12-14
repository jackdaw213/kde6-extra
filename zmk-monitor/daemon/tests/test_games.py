import tempfile
import unittest
from pathlib import Path

from zmkmon.games import MAX_ANCESTORS, LinuxProc, classify

from .fakes import FakeProc, FakeProcess

# A browser started from a shell: browser -> bash -> konsole -> systemd --user (pid 1000 is init here)
SHELL_TREE = [
    FakeProcess(pid=500, ppid=490, comm="firefox", environ={"HOME": "/home/jackdaw"}),
    FakeProcess(pid=490, ppid=480, comm="bash", environ={"HOME": "/home/jackdaw"}),
    FakeProcess(pid=480, ppid=1, comm="konsole", environ={}),
]


def tree(*extra: FakeProcess) -> FakeProc:
    return FakeProc([*SHELL_TREE, *extra])


class LauncherAndClassTest(unittest.TestCase):
    def test_no_pid_is_not_a_game(self) -> None:
        info = classify(0, "steam_app_440", tree())
        self.assertFalse(info.is_game)
        self.assertEqual(info.reason, "no pid")

    def test_launcher_windows_are_never_games(self) -> None:
        env_tree = tree(
            FakeProcess(pid=700, ppid=1, comm="steam", environ={"SteamAppId": "440"}),
        )
        for window_class in ("steam", "steamwebhelper", "lutris", "net.lutris.Lutris", "heroic",
                             "com.heroicgameslauncher.hgl"):
            with self.subTest(window_class=window_class):
                info = classify(700, window_class, env_tree)
                self.assertFalse(info.is_game)
                self.assertEqual(info.reason, "launcher window")

    def test_steam_app_window_class_is_a_steam_game(self) -> None:
        info = classify(12345, "steam_app_440", tree())
        self.assertEqual((info.is_game, info.kind), (True, "steam"))

    def test_window_class_match_ignores_case(self) -> None:
        self.assertEqual(classify(12345, "STEAM_APP_440", tree()).kind, "steam")
        self.assertFalse(classify(700, "STEAM", tree()).is_game)

    def test_unreadable_process_is_not_a_game(self) -> None:
        info = classify(500, "firefox", FakeProc([FakeProcess(pid=500, readable=False)]))
        self.assertEqual((info.is_game, info.reason), (False, "unreadable"))

    def test_missing_process_is_not_a_game(self) -> None:
        info = classify(4242, "firefox", tree())
        self.assertEqual((info.is_game, info.reason), (False, "unreadable"))

    def test_browser_from_a_shell_is_not_a_game(self) -> None:
        info = classify(500, "firefox", tree())
        self.assertEqual((info.is_game, info.kind, info.reason), (False, None, "no game marker"))


class EnvironmentTest(unittest.TestCase):
    def test_steam_app_ids_other_than_zero_are_steam(self) -> None:
        for key in ("SteamAppId", "SteamGameId", "STEAM_COMPAT_APP_ID"):
            with self.subTest(key=key):
                proc = tree(FakeProcess(pid=800, ppid=1, environ={key: "440"}))
                info = classify(800, "game.exe", proc)
                self.assertEqual((info.is_game, info.kind, info.reason), (True, "steam", f"env {key}"))

    def test_zero_or_empty_steam_ids_are_not_a_game(self) -> None:
        for value in ("0", "", "  0 "):
            with self.subTest(value=value):
                proc = tree(FakeProcess(pid=800, ppid=1, environ={"SteamAppId": value, "SteamGameId": value}))
                self.assertFalse(classify(800, "browser", proc).is_game)

    def test_compat_data_path_is_proton(self) -> None:
        proc = tree(FakeProcess(pid=800, ppid=1, environ={"STEAM_COMPAT_DATA_PATH": "/x/compatdata/1"}))
        info = classify(800, "game.exe", proc)
        self.assertEqual((info.is_game, info.kind), (True, "proton"))

    def test_lutris_game_uuid_is_lutris(self) -> None:
        proc = tree(FakeProcess(pid=800, ppid=1, environ={"LUTRIS_GAME_UUID": "abc"}))
        self.assertEqual(classify(800, "game", proc).kind, "lutris")

    def test_empty_compat_path_is_not_a_game(self) -> None:
        proc = tree(FakeProcess(pid=800, ppid=1, environ={"STEAM_COMPAT_DATA_PATH": ""}))
        self.assertFalse(classify(800, "game", proc).is_game)


class AncestorTest(unittest.TestCase):
    def game_under(self, parent: FakeProcess) -> FakeProc:
        """A window process (pid 900) whose parent is the given process."""
        return tree(FakeProcess(pid=900, ppid=parent.pid, comm="game.exe"), parent)

    def test_gamescope_ancestor(self) -> None:
        proc = self.game_under(FakeProcess(pid=850, ppid=1, comm="gamescope-wl"))
        info = classify(900, "game", proc)
        self.assertEqual((info.is_game, info.kind), (True, "gamescope"))

    def test_proton_wine_lutris_heroic_and_umu_ancestors(self) -> None:
        cases = {
            "proton": "proton",
            "umu-run": "proton",
            "wineserver": "wine",
            "lutris": "lutris",
            "heroic": "heroic",
            "legendary": "heroic",
            "gogdl": "heroic",
            "nile": "heroic",
        }
        for name, kind in cases.items():
            with self.subTest(name=name):
                proc = self.game_under(FakeProcess(pid=850, ppid=1, comm=name))
                self.assertEqual(classify(900, "game", proc).kind, kind)

    def test_wine_preloader_is_found_by_argv0_when_comm_is_cut(self) -> None:
        # The kernel keeps 15 bytes of comm: "wine64-preloader" shows as "wine64-preloade".
        proc = self.game_under(
            FakeProcess(pid=850, ppid=1, comm="wine64-preloade", argv=["/usr/lib/wine/wine64-preloader"])
        )
        info = classify(900, "game", proc)
        self.assertEqual((info.kind, info.reason), ("wine", "ancestor wine64-preloader"))

    def test_cut_comm_alone_still_matches_by_prefix(self) -> None:
        proc = self.game_under(FakeProcess(pid=850, ppid=1, comm="wine64-preloade"))
        self.assertEqual(classify(900, "game", proc).kind, "wine")

    def test_ancestor_is_found_through_several_levels(self) -> None:
        proc = tree(
            FakeProcess(pid=900, ppid=880, comm="game.exe"),
            FakeProcess(pid=880, ppid=870, comm="sh"),
            FakeProcess(pid=870, ppid=850, comm="wineserver"),
            FakeProcess(pid=850, ppid=1, comm="steam"),
        )
        self.assertEqual(classify(900, "game", proc).kind, "wine")

    def test_walk_reaches_at_most_32_ancestors(self) -> None:
        # Ancestor k (k = 1..) is pid 900 - k. The wine process is the k-th ancestor.
        def chain(wine_at: int) -> FakeProc:
            processes = [FakeProcess(pid=900, ppid=900 - 1, comm="game.exe")]
            for k in range(1, MAX_ANCESTORS + 2):
                pid = 900 - k
                name = "wineserver" if k == wine_at else "sh"
                processes.append(FakeProcess(pid=pid, ppid=pid - 1, comm=name))
            return FakeProc(processes)

        self.assertEqual(classify(900, "game", chain(MAX_ANCESTORS)).kind, "wine")
        self.assertFalse(classify(900, "game", chain(MAX_ANCESTORS + 1)).is_game)

    def test_walk_stops_at_pid_one(self) -> None:
        proc = tree(FakeProcess(pid=900, ppid=1, comm="game.exe"))
        self.assertFalse(classify(900, "game", proc).is_game)

    def test_unreadable_ancestor_stops_the_walk(self) -> None:
        proc = tree(
            FakeProcess(pid=900, ppid=850, comm="game.exe"),
            FakeProcess(pid=850, ppid=840, comm="sh", readable=False),
            FakeProcess(pid=840, ppid=1, comm="wineserver"),
        )
        self.assertFalse(classify(900, "game", proc).is_game)

    def test_parent_cycle_ends_the_walk(self) -> None:
        proc = tree(
            FakeProcess(pid=900, ppid=901, comm="game.exe"),
            FakeProcess(pid=901, ppid=900, comm="sh"),
        )
        self.assertFalse(classify(900, "game", proc).is_game)


class LinuxProcTest(unittest.TestCase):
    def test_reads_the_proc_files_of_one_process(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            pid_dir = Path(root) / "4321"
            pid_dir.mkdir()
            (pid_dir / "environ").write_bytes(b"HOME=/home/jackdaw\0SteamAppId=440\0\0")
            (pid_dir / "comm").write_text("wine64-preloade\n", encoding="utf-8")
            (pid_dir / "cmdline").write_bytes(b"/usr/lib/wine/wine64\0game.exe\0")
            (pid_dir / "status").write_text("Name:\twine\nPPid:\t77\nUid:\t1000\n", encoding="utf-8")
            proc = LinuxProc(Path(root))
            self.assertEqual(proc.environ(4321), {"HOME": "/home/jackdaw", "SteamAppId": "440"})
            self.assertEqual(proc.comm(4321), "wine64-preloade")
            self.assertEqual(proc.cmdline(4321), ["/usr/lib/wine/wine64", "game.exe"])
            self.assertEqual(proc.ppid(4321), 77)

    def test_missing_process_raises_os_error(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(OSError):
                LinuxProc(Path(root)).environ(99)

    def test_status_without_ppid_raises_os_error(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            pid_dir = Path(root) / "5"
            pid_dir.mkdir()
            (pid_dir / "status").write_text("Name:\tx\n", encoding="utf-8")
            with self.assertRaises(OSError):
                LinuxProc(Path(root)).ppid(5)


if __name__ == "__main__":
    unittest.main()
