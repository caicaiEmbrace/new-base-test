import unittest

from vedio.video_module import VideoFileSource


class VideoFileSourceEdgeCaseTests(unittest.TestCase):
    def test_invalid_seek_targets_are_rejected(self):
        source = VideoFileSource("vedio/dep.mp4")
        try:
            self.assertFalse(source.seek_frame(-1))
            self.assertFalse(source.seek_frame(source.frame_count))
            self.assertFalse(source.seek_frame("100"))
        finally:
            source.release()

    def test_released_source_is_safe_to_use_again(self):
        source = VideoFileSource("vedio/dep.mp4")
        source.release()
        source.release()

        self.assertFalse(source.read()[0])
        self.assertFalse(source.seek_frame(1))
        self.assertEqual(source.current_frame, 0)


if __name__ == "__main__":
    unittest.main()
