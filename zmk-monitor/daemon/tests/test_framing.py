import unittest

from zmkmon.framing import EOF, ESC, SOF, FrameDecoder, encode_frame


class EncodeTest(unittest.TestCase):
    def test_special_bytes_are_escaped(self) -> None:
        frame = encode_frame(bytes([SOF, ESC, EOF, 0x00]))
        self.assertEqual(frame, bytes([SOF, ESC, SOF, ESC, ESC, ESC, EOF, 0x00, EOF]))

    def test_plain_payload(self) -> None:
        self.assertEqual(encode_frame(b"\x08\x01"), bytes([SOF, 0x08, 0x01, EOF]))


class DecodeTest(unittest.TestCase):
    def test_round_trip_with_escapes(self) -> None:
        payload = bytes([SOF, ESC, EOF, 0x41, ESC, 0x42, 0xFF])
        self.assertEqual(FrameDecoder().feed(encode_frame(payload)), [payload])

    def test_split_chunks_give_the_same_frame(self) -> None:
        payload = bytes([0x01, SOF, 0x02, EOF, ESC, 0x03])
        frame = encode_frame(payload)
        decoder = FrameDecoder()
        results: list[bytes] = []
        for index in range(len(frame)):
            results.extend(decoder.feed(frame[index : index + 1]))
        self.assertEqual(results, [payload])

    def test_escape_at_chunk_boundary(self) -> None:
        frame = encode_frame(bytes([EOF]))  # AB AC AD AD
        decoder = FrameDecoder()
        self.assertEqual(decoder.feed(frame[:2]), [])
        self.assertEqual(decoder.feed(frame[2:]), [bytes([EOF])])

    def test_two_frames_in_one_chunk(self) -> None:
        data = encode_frame(b"\x01") + encode_frame(b"\x02\x03")
        self.assertEqual(FrameDecoder().feed(data), [b"\x01", b"\x02\x03"])

    def test_noise_before_a_frame_is_ignored(self) -> None:
        data = b"\x00\x01\xac\x7f" + encode_frame(b"\x09")
        self.assertEqual(FrameDecoder().feed(data), [b"\x09"])

    def test_empty_frame(self) -> None:
        self.assertEqual(FrameDecoder().feed(bytes([SOF, EOF])), [b""])

    def test_unescaped_sof_restarts_the_frame(self) -> None:
        self.assertEqual(FrameDecoder().feed(bytes([SOF, 0x01, SOF, 0x02, EOF])), [b"\x02"])

    def test_overlong_frame_is_dropped(self) -> None:
        decoder = FrameDecoder(max_payload=4)
        self.assertEqual(decoder.feed(encode_frame(bytes(10))), [])
        self.assertEqual(decoder.dropped, 1)
        self.assertEqual(decoder.feed(encode_frame(b"\x01")), [b"\x01"])


if __name__ == "__main__":
    unittest.main()
