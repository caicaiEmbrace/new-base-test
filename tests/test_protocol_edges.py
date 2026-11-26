import unittest

from app.protocol import (
    HEADER,
    MAX_BODY_LENGTH,
    Command,
    Packet,
    StreamParser,
    WasteType,
)


class ProtocolEdgeCaseTests(unittest.TestCase):
    def test_protocol_document_example(self):
        packet = Packet(
            Command.WASTE_RESULT,
            bytes((0x11, WasteType.RECYCLABLE)),
        )
        self.assertEqual(packet.encode().hex(" ").upper(), "AA 55 03 01 11 03 18")

    def test_split_header_is_kept_until_next_feed(self):
        packet = Packet(Command.HEARTBEAT)
        encoded = packet.encode()
        parser = StreamParser()

        self.assertEqual(parser.feed(encoded[:1]), [])
        self.assertEqual(parser.feed(encoded[1:]), [packet])

    def test_unknown_command_is_skipped_and_next_frame_is_parsed(self):
        unknown_body = bytes((0x55,))
        unknown_frame = (
            HEADER
            + bytes((len(unknown_body),))
            + unknown_body
            + bytes(((len(unknown_body) + sum(unknown_body)) & 0xFF,))
        )
        valid = Packet(Command.ACK, b"\x01\x11")
        parser = StreamParser()

        self.assertEqual(parser.feed(unknown_frame + valid.encode()), [valid])
        self.assertEqual(parser.error_count, 1)

    def test_length_limits_are_enforced(self):
        Packet(Command.ERROR, bytes(MAX_BODY_LENGTH - 1)).encode()
        with self.assertRaises(ValueError):
            Packet(Command.ERROR, bytes(MAX_BODY_LENGTH)).encode()

    def test_invalid_length_can_resynchronise(self):
        invalid = HEADER + b"\x00\x01\x01"
        valid = Packet(Command.HEARTBEAT)
        parser = StreamParser()

        self.assertEqual(parser.feed(invalid + valid.encode()), [valid])
        self.assertGreaterEqual(parser.error_count, 1)


if __name__ == "__main__":
    unittest.main()
