import unittest

import numpy as np

from app.detectors import YoloDetector
from app.protocol import WasteType


class _Box:
    def __init__(self, confidence, class_index, coordinates):
        self.conf = np.array([confidence])
        self.cls = np.array([class_index])
        self.xyxy = np.array([coordinates])


class _Result:
    def __init__(self, names, boxes):
        self.names = names
        self.boxes = boxes


class _Model:
    names = {0: "battery", 1: "potato"}

    def __init__(self, result):
        self.result = result

    def predict(self, **kwargs):
        return [self.result]


class YoloAdapterEdgeCaseTests(unittest.TestCase):
    def test_boxes_are_converted_and_sorted_by_confidence(self):
        result = _Result(
            {0: "battery", 1: "potato"},
            [
                _Box(0.65, 1, [20, 30, 60, 90]),
                _Box(0.92, 0, [1, 2, 8, 9]),
            ],
        )
        detections = YoloDetector(model=_Model(result)).detect(
            np.zeros((100, 100, 3), dtype=np.uint8)
        )

        self.assertEqual([item.class_name for item in detections], ["battery", "potato"])
        self.assertEqual(detections[0].waste_type, WasteType.HAZARDOUS)
        self.assertEqual(detections[0].box, (1, 2, 8, 9))
        self.assertEqual(detections[1].waste_type, WasteType.KITCHEN)

    def test_no_boxes_returns_empty_list(self):
        detector = YoloDetector(model=_Model(_Result({0: "battery", 1: "potato"}, [])))

        self.assertEqual(
            detector.detect(np.zeros((10, 10, 3), dtype=np.uint8)),
            [],
        )

    def test_unknown_runtime_class_is_rejected(self):
        result = _Result({0: "unexpected"}, [_Box(0.9, 0, [1, 2, 3, 4])])
        detector = YoloDetector(model=_Model(result))

        with self.assertRaisesRegex(ValueError, "unexpected"):
            detector.detect(np.zeros((10, 10, 3), dtype=np.uint8))


if __name__ == "__main__":
    unittest.main()
