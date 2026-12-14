"""Decode the four real Sofle responses captured in docs/sofle-probe-frames.hex.

Each line is an unframed zmk.studio.Response payload for request ids 1..4:
get_device_info, get_lock_state, get_physical_layouts, list_all_behaviors.
"""

import unittest
from pathlib import Path

from zmkmon import messages as m
from zmkmon.framing import encode_frame, FrameDecoder
from zmkmon.proto import decode, encode

FRAMES_FILE = Path(__file__).resolve().parents[2] / "docs" / "sofle-probe-frames.hex"


def load_payloads() -> list[bytes]:
    return [bytes.fromhex(line) for line in FRAMES_FILE.read_text(encoding="ascii").split()]


class RealFrameTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.payloads = load_payloads()
        cls.responses = [decode(m.StudioResponse, p) for p in cls.payloads]

    def test_there_are_four_frames(self) -> None:
        self.assertEqual(len(self.payloads), 4)

    def test_every_frame_is_a_request_response_with_its_id(self) -> None:
        for number, response in enumerate(self.responses, start=1):
            self.assertIsNotNone(response.request_response)
            self.assertEqual(response.request_response.request_id, number)

    def test_device_info(self) -> None:
        info = self.responses[0].request_response.core.get_device_info
        self.assertEqual(info.name, "Sofle")
        self.assertEqual(len(info.serial_number), 8)

    def test_lock_state_is_unlocked(self) -> None:
        state = self.responses[1].request_response.core.get_lock_state
        self.assertEqual(state, m.LockState.UNLOCKED)

    def test_physical_layout_is_named_sofle_with_keys(self) -> None:
        layouts = self.responses[2].request_response.keymap.get_physical_layouts
        self.assertEqual(len(layouts.layouts), 1)
        layout = layouts.layouts[0]
        self.assertEqual(layout.name, "Sofle")
        self.assertGreater(len(layout.keys), 50)
        self.assertEqual((layout.keys[0].width, layout.keys[0].height), (100, 100))

    def test_behavior_ids_are_listed(self) -> None:
        behaviors = self.responses[3].request_response.behaviors.list_all_behaviors
        self.assertTrue(behaviors.behaviors)
        self.assertEqual(behaviors.behaviors[0], 1)

    def test_canonical_frames_re_encode_to_the_same_bytes(self) -> None:
        for index in (0, 1, 2):
            self.assertEqual(encode(self.responses[index]), self.payloads[index], f"frame {index + 1}")

    def test_frames_survive_framing(self) -> None:
        stream = b"".join(encode_frame(p) for p in self.payloads)
        self.assertEqual(FrameDecoder().feed(stream), self.payloads)


if __name__ == "__main__":
    unittest.main()
