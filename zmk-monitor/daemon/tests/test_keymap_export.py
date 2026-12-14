"""Export of the live keymap (backup JSON) into the repo's sofle.keymap text.

The fixtures in tests/data are the live backup of the Sofle and the repo keymap at HEAD.
The check that each binding re-parses to the same behavior and parameters uses a small
parser of its own (parse_cell below), not the exporter's code.
"""

import copy
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from zmkmon import hid
from zmkmon.keymap_export import ExportError, export_keymap, render_bindings

DAEMON_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = Path(__file__).resolve().parent / "data"
BACKUP_PATH = DATA_DIR / "sofle-live-backup.json"
REPO_PATH = DATA_DIR / "sofle.keymap"

# Studio display name -> devicetree label, written out by hand for this test.
EXPECTED_LABEL = {
    "Key Press": "&kp",
    "Mouse Key Press": "&mkp",
    "mouse_move": "&mmv",
    "mouse_scroll": "&msc",
    "Transparent": "&trans",
    "None": "&none",
    "Momentary Layer": "&mo",
    "Toggle Layer": "&tog",
    "To Layer": "&to",
    "Layer-Tap": "&lt",
    "Mod-Tap": "&mt",
    "Sticky Key": "&sk",
    "Sticky Layer": "&sl",
    "Key Toggle": "&kt",
    "Key Repeat": "&key_repeat",
    "Caps Word": "&caps_word",
    "Grave/Escape": "&gresc",
    "Bluetooth": "&bt",
    "Output Selection": "&out",
    "External Power": "&ext_power",
    "Reset": "&sys_reset",
    "Bootloader": "&bootloader",
    "Studio Unlock": "&studio_unlock",
    "enc_key_press": "&inc_dec_kp",
    "hold_preferred": "&hp",
    "tap_preferred": "&tp",
    "home_row_mod_left": "&hml",
    "home_row_mod_right": "&hmr",
}
BT_VALUES = {"BT_CLR": 0, "BT_NXT": 1, "BT_PRV": 2, "BT_SEL": 3, "BT_CLR_ALL": 4, "BT_DISC": 5}
LAYER_SLOT_LABELS = {"&mo", "&tog", "&to", "&sl", "&lt"}


def load_backup() -> dict:
    return json.loads(BACKUP_PATH.read_text(encoding="utf-8"))


def load_repo() -> str:
    return REPO_PATH.read_text(encoding="utf-8")


def split_cells(block: str) -> list[list[str]]:
    """Cells of a rendered block: each cell starts with a behavior token that begins with '&'."""
    cells: list[list[str]] = []
    for token in block.split():
        if token.startswith("&"):
            cells.append([token])
        else:
            cells[-1].append(token)
    return cells


def parse_cell(cell: list[str], defines: dict[str, int], layer_ids: list[int]) -> tuple[str, int, int]:
    """(label, param1, param2) of one rendered cell."""
    label, tokens = cell[0], cell[1:]
    if len(tokens) > 2:
        raise AssertionError(f"too many parameters in {cell!r}")
    values = []
    for slot, token in enumerate(tokens):
        if label == "&bt" and slot == 0:
            values.append(BT_VALUES[token])
        elif label in LAYER_SLOT_LABELS and slot == 0:
            index = defines[token] if token in defines else int(token)
            values.append(layer_ids[index])
        elif token.isdigit():
            values.append(int(token))
        else:
            values.append(hid.encode(token))
    values += [0] * (2 - len(values))
    return label, values[0], values[1]


def layer_defines() -> dict[str, int]:
    return {name: int(value) for name, value in re.findall(r"^#define (\w+) (\d+)$", load_repo(), re.M)}


def without_layer_values(text: str) -> str:
    text = re.sub(r"bindings = <.*?>;", "bindings = <>;", text, flags=re.S)
    return re.sub(r'display-name = ".*?";', 'display-name = "";', text)


class ExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.backup = load_backup()
        cls.repo = load_repo()
        cls.text = export_keymap(cls.backup, cls.repo)
        cls.blocks = render_bindings(cls.backup, cls.repo)

    def test_real_backup_exports_without_error(self) -> None:
        self.assertIn("keymap {", self.text)
        self.assertEqual(sorted(self.blocks), ["adjust", "default", "lower", "raise"])

    def test_every_live_binding_reparses_to_the_same_behavior_and_parameters(self) -> None:
        defines = layer_defines()
        layer_ids = [layer["id"] for layer in self.backup["keymap"]["layers"]]
        behaviors = self.backup["behaviors"]
        checked = 0
        for layer in self.backup["keymap"]["layers"]:
            cells = split_cells(self.blocks[layer["name"]])
            self.assertEqual(len(cells), 60, layer["name"])
            for key, binding in enumerate(layer["bindings"]):
                expected = (
                    EXPECTED_LABEL[behaviors[str(binding["behaviorId"])]["displayName"]],
                    binding["param1"],
                    binding["param2"],
                )
                with self.subTest(layer=layer["name"], key=key):
                    self.assertEqual(parse_cell(cells[key], defines, layer_ids), expected)
                checked += 1
        self.assertEqual(checked, 240)

    def test_default_key_zero_is_grave_esc_hold_tap(self) -> None:
        self.assertEqual(split_cells(self.blocks["default"])[0], ["&tp", "GRAVE", "ESC"])

    def test_tog_adjust_is_on_the_raise_and_adjust_layers(self) -> None:
        for name in ("raise", "adjust"):
            with self.subTest(layer=name):
                self.assertIn(["&tog", "ADJUST"], split_cells(self.blocks[name]))

    def test_momentary_raise_and_lower_are_on_the_default_layer(self) -> None:
        cells = split_cells(self.blocks["default"])
        self.assertIn(["&mo", "RAISE"], cells)
        self.assertIn(["&mo", "LOWER"], cells)

    def test_repo_spelling_is_kept_when_the_value_is_the_same(self) -> None:
        self.assertIn(["&kp", "K_CMENU"], split_cells(self.blocks["raise"]))

    def test_rows_follow_the_physical_layout(self) -> None:
        lines = self.blocks["default"].splitlines()
        self.assertEqual([len(split_cells(line)) for line in lines], [12, 12, 12, 14, 10])

    def test_columns_are_aligned(self) -> None:
        lines = self.blocks["raise"].splitlines()
        starts = [[m.start() for m in re.finditer(r"&", line)] for line in lines]
        for column in range(10):
            with self.subTest(column=column):
                self.assertEqual({row[column] for row in starts}, {starts[0][column]})

    def test_export_keeps_everything_but_the_layer_values(self) -> None:
        self.assertEqual(without_layer_values(self.text), without_layer_values(self.repo))
        self.assertIn("#define ADJUST 3", self.text)
        self.assertIn("sensor-bindings = <&inc_dec_kp C_PREV C_NEXT", self.text)

    def test_export_sets_the_live_layer_names(self) -> None:
        for name in ("default", "lower", "raise", "adjust"):
            self.assertIn(f'display-name = "{name}";', self.text)

    def test_export_is_stable_when_run_again(self) -> None:
        self.assertEqual(export_keymap(self.backup, self.text), self.text)

    def test_layer_name_is_escaped(self) -> None:
        backup = copy.deepcopy(self.backup)
        backup["keymap"]["layers"][1]["name"] = 'lo"wer\\'
        text = export_keymap(backup, self.repo)
        self.assertIn('display-name = "lo\\"wer\\\\";', text)


class ExportErrorTest(unittest.TestCase):
    def setUp(self) -> None:
        self.backup = load_backup()
        self.repo = load_repo()

    def test_unknown_behavior_names_the_key_layer_and_behavior(self) -> None:
        self.backup["keymap"]["layers"][0]["bindings"][5]["behaviorId"] = 99
        with self.assertRaises(ExportError) as caught:
            export_keymap(self.backup, self.repo)
        message = str(caught.exception)
        self.assertIn("layer 'default' (index 0), key 5, behavior 99 (not in the backup)", message)

    def test_unknown_usage_page_names_the_parameters(self) -> None:
        self.backup["keymap"]["layers"][1]["bindings"][1]["param1"] = 0x00080004
        with self.assertRaises(ExportError) as caught:
            render_bindings(self.backup, self.repo)
        message = str(caught.exception)
        self.assertIn("layer 'lower' (index 1), key 1, behavior 6 (Key Press)", message)
        self.assertIn("params (0x00080004, 0x00000000)", message)
        self.assertIn("usage page 0x08", message)

    def test_behavior_without_metadata_and_parameters_is_refused(self) -> None:
        self.backup["keymap"]["layers"][0]["bindings"][0]["behaviorId"] = 2
        with self.assertRaises(ExportError) as caught:
            export_keymap(self.backup, self.repo)
        self.assertIn("key 0, behavior 2 (mouse_move)", str(caught.exception))
        self.assertIn("no parameter metadata", str(caught.exception))

    def test_every_bad_binding_is_listed(self) -> None:
        self.backup["keymap"]["layers"][0]["bindings"][0]["behaviorId"] = 99
        self.backup["keymap"]["layers"][3]["bindings"][7]["param2"] = 1
        with self.assertRaises(ExportError) as caught:
            export_keymap(self.backup, self.repo)
        lines = str(caught.exception).splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn("layer 'adjust' (index 3), key 7", lines[1])

    def test_layer_count_mismatch_is_refused(self) -> None:
        self.backup["keymap"]["layers"].pop()
        with self.assertRaises(ExportError) as caught:
            export_keymap(self.backup, self.repo)
        self.assertIn("has 4 layer nodes, the keyboard has 3 layers", str(caught.exception))

    def test_repo_without_a_keymap_node_is_refused(self) -> None:
        with self.assertRaises(ExportError):
            export_keymap(self.backup, "/ { };\n")


class CommandLineTest(unittest.TestCase):
    def run_export(self, *extra: str, backup: Path = BACKUP_PATH) -> subprocess.CompletedProcess:
        command = [
            sys.executable, "-m", "zmkmon", "export-keymap",
            "--backup", str(backup), "--repo-keymap", str(REPO_PATH), *extra,
        ]
        return subprocess.run(command, cwd=DAEMON_DIR, capture_output=True, text=True, check=False)

    def test_prints_the_export_to_stdout(self) -> None:
        expected = export_keymap(load_backup(), load_repo())
        result = self.run_export()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, expected)

    def test_writes_the_export_to_out(self) -> None:
        expected = export_keymap(load_backup(), load_repo())
        with tempfile.TemporaryDirectory() as scratch:
            out = Path(scratch) / "sofle.keymap"
            result = self.run_export("--out", str(out))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(out.read_text(encoding="utf-8"), expected)

    def test_bad_backup_exits_with_one_and_an_error(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            bad = Path(scratch) / "bad.json"
            backup = load_backup()
            backup["keymap"]["layers"][2]["bindings"][0]["behaviorId"] = 77
            bad.write_text(json.dumps(backup), encoding="utf-8")
            result = self.run_export(backup=bad)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("behavior 77", result.stderr)


if __name__ == "__main__":
    unittest.main()
