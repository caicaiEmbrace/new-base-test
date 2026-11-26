import unittest

from app.controller import SortingController, SystemState
from app.detectors import Detection
from app.protocol import Command, Packet, WasteType
from app.transport import MemoryTransport


class FakeClock:
    def __init__(self):
        self.value = 10.0

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += seconds


class ControllerEdgeCaseTests(unittest.TestCase):
    def setUp(self):
        self.transport = MemoryTransport()
        self.transport.connect()
        self.clock = FakeClock()
        self.controller = SortingController(
            self.transport,
            clock=self.clock,
        )
        self.detection = Detection(
            WasteType.RECYCLABLE,
            "plasticbottle",
            0.9,
            (1, 2, 3, 4),
        )

    def _complete_one_cycle(self):
        for _ in range(3):
            self.controller.process_detection(self.detection)
        sent = self.transport.sent[-1]
        sequence = sent.payload[0]
        self.transport.feed(
            Packet(Command.ACK, bytes((Command.WASTE_RESULT, sequence)))
        )
        self.controller.poll()
        self.transport.feed(Packet(Command.ACTION_DONE, bytes((sequence,))))
        self.controller.poll()
        return sequence

    def test_visible_object_enters_cooldown_before_another_request(self):
        sequence = self._complete_one_cycle()

        for _ in range(10):
            self.controller.process_detection(self.detection)

        self.assertEqual(len(self.transport.sent), 1)
        self.assertEqual(self.controller.counts[WasteType.RECYCLABLE], 1)
        self.assertEqual(self.controller.state, SystemState.COOLDOWN)
        self.assertEqual(self.transport.sent[0].payload[0], sequence)

    def test_object_must_be_absent_before_a_new_request(self):
        first_sequence = self._complete_one_cycle()
        for _ in range(3):
            self.controller.process_detection(None)
        self.assertEqual(self.controller.state, SystemState.IDLE)

        for _ in range(3):
            self.controller.process_detection(self.detection)

        self.assertEqual(len(self.transport.sent), 2)
        self.assertEqual(
            self.transport.sent[1].payload[0],
            (first_sequence + 1) & 0xFF,
        )

    def test_changed_class_resets_stable_frame_count(self):
        kitchen = Detection(WasteType.KITCHEN, "potato", 0.8, (1, 2, 3, 4))

        self.controller.process_detection(self.detection)
        self.controller.process_detection(self.detection)
        self.controller.process_detection(kitchen)
        self.controller.process_detection(kitchen)
        self.assertEqual(self.transport.sent, [])

        self.controller.process_detection(kitchen)
        self.assertEqual(len(self.transport.sent), 1)
        self.assertEqual(self.transport.sent[0].payload[1], WasteType.KITCHEN)

    def test_wrong_sequence_ack_does_not_finish_waiting(self):
        for _ in range(3):
            self.controller.process_detection(self.detection)
        sequence = self.transport.sent[0].payload[0]

        self.transport.feed(
            Packet(Command.ACK, bytes((Command.WASTE_RESULT, sequence ^ 0xFF)))
        )
        self.controller.poll()

        self.assertEqual(self.controller.state, SystemState.WAIT_ACK)
        self.clock.advance(2.1)
        self.controller.poll()
        self.assertEqual(len(self.transport.sent), 2)

    def test_duplicate_action_done_is_not_counted_twice(self):
        sequence = self._complete_one_cycle()
        self.transport.feed(Packet(Command.ACTION_DONE, bytes((sequence,))))
        self.controller.poll()

        self.assertEqual(self.controller.counts[WasteType.RECYCLABLE], 1)

    def test_compression_runs_once_after_threshold(self):
        self.controller.counts[WasteType.OTHER] = self.controller.compress_after - 1
        sequence = self._complete_one_cycle()

        compression = self.transport.sent[-1]
        self.assertEqual(compression.command, Command.START_COMPRESS)
        self.assertEqual(self.controller.state, SystemState.WAIT_ACK)
        compression_sequence = compression.payload[0]

        self.transport.feed(
            Packet(
                Command.ACK,
                bytes((Command.START_COMPRESS, compression_sequence)),
            )
        )
        self.controller.poll()
        self.assertEqual(self.controller.state, SystemState.COMPRESSING)

        self.transport.feed(
            Packet(Command.ACTION_DONE, bytes((compression_sequence,)))
        )
        self.controller.poll()
        self.assertEqual(self.controller.state, SystemState.COOLDOWN)
        self.assertEqual(sequence + 1, compression_sequence)

    def test_reconnect_recovers_error_without_erasing_counts(self):
        self.controller.counts[WasteType.KITCHEN] = 4
        self.controller.handle_packet(Packet(Command.ERROR, b"serial-fault"))
        self.assertEqual(self.controller.state, SystemState.ERROR)

        self.controller.recover_after_reconnect()

        self.assertEqual(self.controller.state, SystemState.IDLE)
        self.assertEqual(self.controller.counts[WasteType.KITCHEN], 4)


if __name__ == "__main__":
    unittest.main()
