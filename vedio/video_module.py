"""供 YOLO 逐帧处理的视频文件模块骨架。

原比赛代码使用 QMediaPlayer 直接播放视频，画面无法可靠地逐帧交给 YOLO。
本考核保留原 ``vedio`` 目录名，但统一使用 OpenCV 输出 BGR 帧。
"""

from pathlib import Path
from typing import Optional, Tuple

import cv2
import numpy as np


class VideoFileSource:
    """视频文件输入源。

    打开文件、读取元数据和释放资源的框架已给出。学员需要完成逐帧读取、
    跳转与重新播放，并把进度反馈接入 UI。
    """

    kind = "video"

    def __init__(self, path: str) -> None:
        self.path = Path(path)
        if not self.path.is_file():
            raise FileNotFoundError("视频文件不存在：{}".format(self.path))
        self.display_name = str(self.path)
        self.cap = cv2.VideoCapture(str(self.path))
        if not self.cap.isOpened():
            raise RuntimeError("无法打开视频：{}".format(self.path))
        self.frame_count = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))
        self.source_fps = float(self.cap.get(cv2.CAP_PROP_FPS))
        self.duration_seconds = (
            self.frame_count / self.source_fps if self.source_fps > 0 else 0.0
        )
        self.last_error = None  # type: Optional[str]

    @property
    def current_frame(self) -> int:
        if self.cap is None:
            return 0
        return int(self.cap.get(cv2.CAP_PROP_POS_FRAMES))

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        """读取下一帧，并在读取失败时记录原因。"""
        if self.cap is None or not self.cap.isOpened():
            self.last_error = "视频资源已关闭"
            return False, None
        ok, frame = self.cap.read()
        if not ok or frame is None:
            if self.frame_count <= 0 or self.current_frame >= self.frame_count:
                self.last_error = None
            else:
                self.last_error = (
                    "视频在第 {} 帧附近解码失败".format(self.current_frame)
                )
            return False, None
        self.last_error = None
        return True, frame

    def seek_frame(self, frame_index: int) -> bool:
        """校验范围并跳转到指定帧。"""
        if isinstance(frame_index, bool) or not isinstance(frame_index, int):
            return False
        if frame_index < 0:
            return False
        if self.frame_count > 0 and frame_index >= self.frame_count:
            return False
        if self.cap is None or not self.cap.isOpened():
            return False
        moved = bool(self.cap.set(cv2.CAP_PROP_POS_FRAMES, frame_index))
        if moved:
            self.last_error = None
        return moved

    def restart(self) -> bool:
        """从第 0 帧重新播放。"""
        return self.seek_frame(0)

    def release(self) -> None:
        if self.cap is not None:
            self.cap.release()
            self.cap = None
