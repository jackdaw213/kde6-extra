"""Frame layer of the ZMK Studio link.

A frame is SOF, the payload (each SOF, ESC or EOF byte preceded by ESC), then
EOF. FrameDecoder accepts the byte stream in any split: a GATT value can end in
the middle of a frame.
"""

SOF = 0xAB
ESC = 0xAC
EOF = 0xAD
MAX_PAYLOAD = 64 * 1024

_SPECIAL = frozenset((SOF, ESC, EOF))


def encode_frame(payload: bytes) -> bytes:
    out = bytearray([SOF])
    for byte in payload:
        if byte in _SPECIAL:
            out.append(ESC)
        out.append(byte)
    out.append(EOF)
    return bytes(out)


class FrameDecoder:
    """Stateful decoder. feed() returns the payloads that completed in that chunk."""

    def __init__(self, max_payload: int = MAX_PAYLOAD) -> None:
        self._max_payload = max_payload
        self._buffer = bytearray()
        self._in_frame = False
        self._escaped = False
        self.dropped = 0  # frames abandoned because they grew past max_payload

    def feed(self, chunk: bytes) -> list[bytes]:
        payloads: list[bytes] = []
        for byte in chunk:
            if not self._in_frame:
                if byte == SOF:
                    self._start()
                continue
            if self._escaped:
                self._escaped = False
                self._append(byte)
            elif byte == ESC:
                self._escaped = True
            elif byte == SOF:
                self._start()
            elif byte == EOF:
                payloads.append(bytes(self._buffer))
                self._reset()
            else:
                self._append(byte)
        return payloads

    def _start(self) -> None:
        self._buffer.clear()
        self._in_frame = True
        self._escaped = False

    def _reset(self) -> None:
        self._buffer.clear()
        self._in_frame = False
        self._escaped = False

    def _append(self, byte: int) -> None:
        if len(self._buffer) >= self._max_payload:
            self.dropped += 1
            self._reset()
            return
        self._buffer.append(byte)
