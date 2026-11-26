"""YOLO 模型加载与检测结果适配。"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np

from .protocol import WasteType


@dataclass
class Detection:
    waste_type: WasteType
    class_name: str
    confidence: float
    box: Tuple[int, int, int, int]


class Detector(ABC):
    @abstractmethod
    def detect(self, frame: np.ndarray) -> List[Detection]:
        raise NotImplementedError


class YoloDetector(Detector):
    """加载指定权重，并把模型原始类别映射到四类垃圾。"""

    DEFAULT_CLASS_MAP = {
        "bottolad": WasteType.RECYCLABLE,
        "plasticbottle": WasteType.RECYCLABLE,
        "box": WasteType.RECYCLABLE,
        "can": WasteType.RECYCLABLE,
        "papercup": WasteType.RECYCLABLE,
        "yangleduo": WasteType.RECYCLABLE,
        "potato": WasteType.KITCHEN,
        "carrot": WasteType.KITCHEN,
        "qincarrot": WasteType.KITCHEN,
        "redcarrot": WasteType.KITCHEN,
        "whitcarrot": WasteType.KITCHEN,
        "battery": WasteType.HAZARDOUS,
        "drug": WasteType.HAZARDOUS,
        "cobblestone": WasteType.OTHER,
        "porcelain": WasteType.OTHER,
    }

    def __init__(
        self,
        weights: Optional[str] = None,
        model=None,
        confidence: float = 0.50,
        device: Optional[str] = None,
    ) -> None:
        if not 0.0 < confidence <= 1.0:
            raise ValueError("置信度阈值必须在 (0, 1] 范围内")
        if model is None:
            if not weights:
                raise ValueError("必须指定 YOLO 权重文件")
            weight_path = Path(weights)
            if not weight_path.is_file():
                raise FileNotFoundError("YOLO 权重不存在：{}".format(weight_path))
            try:
                import torch
                from ultralytics import YOLO
            except ImportError as exc:
                raise RuntimeError("未安装 YOLO 运行环境") from exc
            self.device = device or ("cuda:0" if torch.cuda.is_available() else "cpu")
            self.model = YOLO(str(weight_path))
        else:
            self.model = model
            self.device = device or "cpu"

        self.confidence = confidence
        model_names = getattr(self.model, "names", {})
        names = model_names.values() if isinstance(model_names, dict) else model_names
        unknown = sorted(set(names) - set(self.DEFAULT_CLASS_MAP))
        if unknown:
            raise ValueError("权重中存在未配置类别：{}".format(", ".join(unknown)))

    def detect(self, frame: np.ndarray) -> List[Detection]:
        """调用模型并返回按置信度从高到低排列的检测结果。"""
        results = self.model.predict(
            source=frame,
            conf=self.confidence,
            device=self.device,
            verbose=False,
        )
        detections = []  # type: List[Detection]

        for result in results or ():
            boxes = getattr(result, "boxes", None)
            if boxes is None:
                continue
            names = getattr(result, "names", None)
            if names is None:
                names = getattr(self.model, "names", {})

            for box in boxes:
                confidence = self._scalar_value(box.conf)
                if confidence < self.confidence:
                    continue

                class_index = int(self._scalar_value(box.cls))
                try:
                    class_name = names[class_index]
                except (IndexError, KeyError, TypeError) as exc:
                    raise ValueError(
                        "模型返回了无效的类别编号：{}".format(class_index)
                    ) from exc

                waste_type = self.DEFAULT_CLASS_MAP.get(class_name)
                if waste_type is None:
                    raise ValueError("模型返回了未配置类别：{}".format(class_name))

                coordinates = self._box_coordinates(box.xyxy)
                x1, y1, x2, y2 = (int(round(value)) for value in coordinates)
                detections.append(
                    Detection(
                        waste_type=waste_type,
                        class_name=str(class_name),
                        confidence=float(confidence),
                        box=(x1, y1, x2, y2),
                    )
                )

        detections.sort(key=lambda item: item.confidence, reverse=True)
        return detections

    @staticmethod
    def _scalar_value(value):
        """把 PyTorch 标量或普通 Python 数字统一成 Python 数值。"""
        if hasattr(value, "item"):
            return value.item()
        return value

    @staticmethod
    def _box_coordinates(raw_coordinates):
        """兼容 Ultralytics tensor 和测试中使用的轻量对象。"""
        coordinates = raw_coordinates
        if hasattr(coordinates, "cpu"):
            coordinates = coordinates.cpu()
        if hasattr(coordinates, "numpy"):
            coordinates = coordinates.numpy()
        else:
            try:
                first = coordinates[0]
            except (IndexError, KeyError, TypeError):
                first = None
            if hasattr(first, "cpu"):
                first = first.cpu()
            if hasattr(first, "numpy"):
                coordinates = first.numpy()

        array = np.asarray(coordinates)
        if array.ndim == 2 and array.shape[0] == 1:
            array = array[0]
        if array.ndim != 1 or array.size != 4:
            raise ValueError("检测框必须包含 x1、y1、x2、y2 四个坐标")
        return array.tolist()
