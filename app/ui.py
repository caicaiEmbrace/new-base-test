"""PyQt desktop UI for the smart waste sorting assessment."""

import datetime
from pathlib import Path
from typing import Dict

from PyQt5 import QtCore, QtGui, QtWidgets

from .detectors import Detection
from .protocol import WASTE_NAMES, WasteType
from .worker import SortingWorker


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, worker: SortingWorker, auto_start: bool = False) -> None:
        super().__init__()
        self.worker = worker
        self._processing = False
        self._progress_total = 0
        self._last_image = None
        self.count_labels = {}  # type: Dict[str, QtWidgets.QLabel]
        self.bin_labels = {}  # type: Dict[str, QtWidgets.QLabel]
        self._build_ui()
        self._connect_signals()
        self._auto_start = auto_start
        QtCore.QTimer.singleShot(50, self._initialize_worker)

    @QtCore.pyqtSlot()
    def _initialize_worker(self) -> None:
        try:
            self.worker.prepare_model()
        except Exception as exc:
            self.model_label.setText("加载失败")
            self.state_label.setText("运行异常")
            self.append_log("YOLO 模型加载失败：{}".format(exc))
            self.start_button.setEnabled(False)
            return
        self.worker.start()
        if self._auto_start:
            QtCore.QTimer.singleShot(500, self.toggle_processing)

    def _build_ui(self) -> None:
        self.setWindowTitle("智能垃圾分拣系统 · 招新考核")
        self.resize(1280, 820)
        self.setMinimumSize(900, 600)
        central = QtWidgets.QWidget()
        central.setObjectName("centralWidget")
        self.setCentralWidget(central)
        root = QtWidgets.QVBoxLayout(central)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(14)

        header_card = QtWidgets.QFrame()
        header_card.setObjectName("headerCard")
        header = QtWidgets.QHBoxLayout(header_card)
        header.setContentsMargins(22, 16, 22, 16)
        title_box = QtWidgets.QVBoxLayout()
        title_box.setSpacing(2)
        title = QtWidgets.QLabel("智能垃圾分拣上位机")
        title.setObjectName("titleLabel")
        title.setFont(QtGui.QFont("Microsoft YaHei", 20, QtGui.QFont.Bold))
        subtitle = QtWidgets.QLabel("YOLO 视觉识别 · 下位机闭环控制")
        subtitle.setObjectName("subtitleLabel")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header.addLayout(title_box)
        header.addStretch(1)
        header.addWidget(QtWidgets.QLabel("系统状态："))
        self.state_label = QtWidgets.QLabel("等待启动")
        self.state_label.setObjectName("statusPill")
        self.state_label.setMinimumWidth(130)
        header.addWidget(self.state_label)
        header.addWidget(QtWidgets.QLabel("下位机："))
        self.connection_label = QtWidgets.QLabel("未连接")
        self.connection_label.setObjectName("statusPill")
        self.connection_label.setMinimumWidth(75)
        header.addWidget(self.connection_label)
        header.addWidget(QtWidgets.QLabel("FPS："))
        self.fps_label = QtWidgets.QLabel("0")
        self.fps_label.setObjectName("fpsLabel")
        self.fps_label.setMinimumWidth(35)
        header.addWidget(self.fps_label)
        root.addWidget(header_card)

        status_group = QtWidgets.QGroupBox("输入与模型")
        status_group.setObjectName("panelCard")
        status_layout = QtWidgets.QGridLayout(status_group)
        status_layout.setHorizontalSpacing(18)
        status_layout.setVerticalSpacing(8)
        status_layout.addWidget(QtWidgets.QLabel("当前输入"), 0, 0)
        self.source_label = QtWidgets.QLabel("正在打开默认考核视频…")
        self.source_label.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        status_layout.addWidget(self.source_label, 0, 1)
        status_layout.addWidget(QtWidgets.QLabel("YOLO 模型"), 1, 0)
        self.model_label = QtWidgets.QLabel("等待加载…")
        status_layout.addWidget(self.model_label, 1, 1)
        root.addWidget(status_group)

        splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        vision_group = QtWidgets.QGroupBox("目标检测画面")
        vision_group.setObjectName("panelCard")
        vision_layout = QtWidgets.QVBoxLayout(vision_group)
        self.camera_label = QtWidgets.QLabel("导入视频或打开摄像头，然后点击“开始识别”")
        self.camera_label.setObjectName("videoStage")
        self.camera_label.setAlignment(QtCore.Qt.AlignCenter)
        self.camera_label.setMinimumSize(480, 300)
        self.camera_label.setFrameShape(QtWidgets.QFrame.Box)
        vision_layout.addWidget(self.camera_label)
        progress_layout = QtWidgets.QHBoxLayout()
        self.progress_slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.progress_slider.setRange(0, 0)
        self.progress_slider.setEnabled(False)
        self.progress_label = QtWidgets.QLabel("视频进度：0 / 0 帧")
        self.progress_label.setMinimumWidth(150)
        progress_layout.addWidget(self.progress_slider, 1)
        progress_layout.addWidget(self.progress_label)
        vision_layout.addLayout(progress_layout)
        splitter.addWidget(vision_group)

        information = QtWidgets.QWidget()
        information.setObjectName("infoColumn")
        information.setMinimumWidth(320)
        info_layout = QtWidgets.QVBoxLayout(information)

        result_group = QtWidgets.QGroupBox("当前 YOLO 识别结果")
        result_group.setObjectName("panelCard")
        result_layout = QtWidgets.QFormLayout(result_group)
        self.class_label = QtWidgets.QLabel("—")
        self.waste_label = QtWidgets.QLabel("—")
        self.confidence_label = QtWidgets.QLabel("—")
        result_layout.addRow("模型类别", self.class_label)
        result_layout.addRow("垃圾分类", self.waste_label)
        result_layout.addRow("置信度", self.confidence_label)
        info_layout.addWidget(result_group)

        stats_group = QtWidgets.QGroupBox("下位机确认后的分类统计")
        stats_group.setObjectName("panelCard")
        stats_layout = QtWidgets.QGridLayout(stats_group)
        stats_layout.addWidget(QtWidgets.QLabel("垃圾类别"), 0, 0)
        stats_layout.addWidget(QtWidgets.QLabel("数量"), 0, 1)
        stats_layout.addWidget(QtWidgets.QLabel("桶状态"), 0, 2)
        for row, waste_type in enumerate(
            (WasteType.RECYCLABLE, WasteType.KITCHEN, WasteType.HAZARDOUS, WasteType.OTHER),
            start=1,
        ):
            name = WASTE_NAMES[waste_type]
            stats_layout.addWidget(QtWidgets.QLabel(name), row, 0)
            count = QtWidgets.QLabel("0")
            count.setAlignment(QtCore.Qt.AlignCenter)
            status = QtWidgets.QLabel("正常")
            status.setAlignment(QtCore.Qt.AlignCenter)
            self.count_labels[name] = count
            self.bin_labels[name] = status
            stats_layout.addWidget(count, row, 1)
            stats_layout.addWidget(status, row, 2)
        info_layout.addWidget(stats_group)

        communication_group = QtWidgets.QGroupBox("下位机通信日志（TX / RX）")
        communication_group.setObjectName("panelCard")
        communication_layout = QtWidgets.QVBoxLayout(communication_group)
        self.log_browser = QtWidgets.QPlainTextEdit()
        self.log_browser.setReadOnly(True)
        self.log_browser.setMaximumBlockCount(500)
        communication_layout.addWidget(self.log_browser)
        info_layout.addWidget(communication_group, 1)
        splitter.addWidget(information)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        root.addWidget(splitter, 1)

        controls = QtWidgets.QGroupBox("运行控制")
        controls.setObjectName("panelCard")
        controls_layout = QtWidgets.QHBoxLayout(controls)
        self.video_button = QtWidgets.QPushButton("导入视频")
        self.camera_button = QtWidgets.QPushButton("打开摄像头")
        self.start_button = QtWidgets.QPushButton("开始识别")
        self.reset_button = QtWidgets.QPushButton("重置统计")
        self.quit_button = QtWidgets.QPushButton("退出")
        self.video_button.setObjectName("quietButton")
        self.camera_button.setObjectName("quietButton")
        self.start_button.setObjectName("primaryButton")
        self.reset_button.setObjectName("quietButton")
        self.quit_button.setObjectName("dangerButton")
        controls_layout.addWidget(self.video_button)
        controls_layout.addWidget(self.camera_button)
        controls_layout.addStretch(1)
        controls_layout.addWidget(self.start_button)
        controls_layout.addWidget(self.reset_button)
        controls_layout.addWidget(self.quit_button)
        root.addWidget(controls)

        self.setStyleSheet(
            "QMainWindow, QWidget#centralWidget { background: #eef2f7; color: #1e293b; }"
            "QFrame#headerCard { background: #0f172a; border-radius: 16px; }"
            "QLabel { color: #1e293b; }"
            "QFrame#headerCard QLabel { color: #cbd5e1; }"
            "#titleLabel { color: #ffffff; }"
            "#subtitleLabel { color: #94a3b8; font-size: 12px; }"
            "QLabel#statusPill { background: #1e293b; color: #e2e8f0;"
            " border-radius: 10px; padding: 5px 10px; font-weight: 600; }"
            "QLabel#fpsLabel { background: #164e63; color: #cffafe;"
            " border-radius: 10px; padding: 5px 10px; font-weight: 700; }"
            "QGroupBox#panelCard { background: #ffffff; border: 1px solid #dbe3ee;"
            " border-radius: 12px; margin-top: 10px; padding: 15px 12px 12px 12px;"
            " font-weight: 600; color: #334155; }"
            "QGroupBox#panelCard::title { subcontrol-origin: margin; left: 14px;"
            " padding: 0 6px; background: #ffffff; }"
            "QLabel#videoStage { background: #0b1220; color: #94a3b8;"
            " border: 1px solid #1e293b; border-radius: 10px; }"
            "QPushButton { min-width: 108px; min-height: 36px; border-radius: 8px;"
            " padding: 4px 12px; font-weight: 600; border: 1px solid #cbd5e1;"
            " background: #ffffff; color: #334155; }"
            "QPushButton:hover { background: #f8fafc; border-color: #94a3b8; }"
            "QPushButton:pressed { background: #e2e8f0; }"
            "QPushButton#primaryButton { background: #0f766e; border-color: #0f766e;"
            " color: #ffffff; }"
            "QPushButton#primaryButton:hover { background: #0d9488; }"
            "QPushButton#dangerButton { color: #b91c1c; border-color: #fecaca; }"
            "QPushButton#dangerButton:hover { background: #fef2f2; }"
            "QPushButton#quietButton { background: #f8fafc; }"
            "QSlider::groove:horizontal { height: 6px; background: #e2e8f0;"
            " border-radius: 3px; }"
            "QSlider::sub-page:horizontal { background: #0f766e; border-radius: 3px; }"
            "QSlider::handle:horizontal { background: #ffffff; border: 2px solid #0f766e;"
            " width: 16px; margin: -6px 0; border-radius: 8px; }"
            "QPlainTextEdit { background: #0f172a; color: #d7e4f5; border: none;"
            " border-radius: 8px; padding: 8px; font-family: Consolas, monospace; }"
            "QSplitter::handle { background: transparent; width: 8px; }"
        )

    def _connect_signals(self) -> None:
        self.video_button.clicked.connect(self.import_video)
        self.camera_button.clicked.connect(self.open_camera)
        self.start_button.clicked.connect(self.toggle_processing)
        self.reset_button.clicked.connect(self.worker.request_reset)
        self.quit_button.clicked.connect(self.close)
        self.progress_slider.sliderReleased.connect(self.seek_video)
        self.worker.frame_ready.connect(self.update_frame)
        self.worker.state_changed.connect(self.update_state)
        self.worker.counts_changed.connect(self.update_counts)
        self.worker.bins_changed.connect(self.update_bins)
        self.worker.detection_changed.connect(self.update_detection)
        self.worker.model_changed.connect(self.model_label.setText)
        self.worker.source_changed.connect(self.source_label.setText)
        self.worker.source_finished.connect(self.on_source_finished)
        self.worker.source_error.connect(self.show_source_error)
        self.worker.log_message.connect(self.append_log)
        self.worker.connection_changed.connect(self.update_connection)
        self.worker.fps_changed.connect(lambda value: self.fps_label.setText("{:.0f}".format(value)))
        self.worker.progress_changed.connect(self.update_progress)

    @QtCore.pyqtSlot()
    def import_video(self) -> None:
        """选择视频文件并请求后台切换图像源。"""
        default_dir = str(Path.cwd() / "assets")
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            "选择待识别视频",
            default_dir,
            "视频文件 (*.mp4 *.avi *.mov *.mkv);;所有文件 (*)",
        )
        if not path:
            return
        if not Path(path).is_file():
            QtWidgets.QMessageBox.warning(self, "视频不存在", "所选视频文件不存在。")
            return

        self._set_processing(False)
        self.worker.request_source("video", path)
        self.append_log("准备导入视频：{}".format(path))

    @QtCore.pyqtSlot()
    def open_camera(self) -> None:
        """选择摄像头编号并请求后台打开实时输入。"""
        camera_index, accepted = QtWidgets.QInputDialog.getInt(
            self,
            "打开摄像头",
            "摄像头编号：",
            0,
            0,
            16,
            1,
        )
        if not accepted:
            return

        self._set_processing(False)
        self.worker.request_source("camera", str(camera_index))
        self.append_log("准备打开摄像头 {}".format(camera_index))

    def _set_processing(self, enabled: bool) -> None:
        self._processing = enabled
        if enabled:
            self.worker.start_processing()
            self.start_button.setText("暂停识别")
        else:
            self.worker.pause_processing()
            self.start_button.setText("开始识别")

    @QtCore.pyqtSlot()
    def toggle_processing(self) -> None:
        self._set_processing(not self._processing)
        self.append_log("视觉识别已{}".format("启动" if self._processing else "暂停"))

    @QtCore.pyqtSlot()
    def on_source_finished(self) -> None:
        self._processing = False
        self.start_button.setText("重新播放")

    @QtCore.pyqtSlot(str)
    def show_source_error(self, message: str) -> None:
        self._processing = False
        self.start_button.setText("开始识别")
        QtWidgets.QMessageBox.warning(self, "图像源错误", message)

    @QtCore.pyqtSlot()
    def seek_video(self) -> None:
        if self._progress_total > 0:
            self.worker.request_seek(self.progress_slider.value())

    @QtCore.pyqtSlot(int, int)
    def update_progress(self, current: int, total: int) -> None:
        self._progress_total = total
        if total <= 0:
            self.progress_slider.setEnabled(False)
            self.progress_slider.setRange(0, 0)
            self.progress_label.setText("视频进度：实时画面")
            return

        maximum = max(0, total - 1)
        shown = min(max(0, current), maximum)
        self.progress_slider.setEnabled(True)
        self.progress_slider.setRange(0, maximum)
        self.progress_slider.blockSignals(True)
        self.progress_slider.setValue(shown)
        self.progress_slider.blockSignals(False)
        self.progress_label.setText(
            "视频进度：{} / {} 帧".format(shown, total)
        )

    @QtCore.pyqtSlot(QtGui.QImage)
    def update_frame(self, image: QtGui.QImage) -> None:
        self._last_image = image
        self._render_frame()

    def _render_frame(self) -> None:
        if self._last_image is None:
            return
        pixmap = QtGui.QPixmap.fromImage(self._last_image)
        self.camera_label.setPixmap(
            pixmap.scaled(
                self.camera_label.size(),
                QtCore.Qt.KeepAspectRatio,
                QtCore.Qt.SmoothTransformation,
            )
        )

    @QtCore.pyqtSlot(object)
    def update_detection(self, detection: Detection) -> None:
        if detection is None:
            self.class_label.setText("—")
            self.waste_label.setText("—")
            self.confidence_label.setText("—")
            return
        self.class_label.setText(detection.class_name)
        self.waste_label.setText(WASTE_NAMES[detection.waste_type])
        self.confidence_label.setText("{:.1f}%".format(detection.confidence * 100))

    @QtCore.pyqtSlot(object)
    def update_counts(self, values: dict) -> None:
        for name, value in values.items():
            if name in self.count_labels:
                self.count_labels[name].setText(str(value))

    @QtCore.pyqtSlot(object)
    def update_bins(self, values: dict) -> None:
        for name, is_full in values.items():
            if name in self.bin_labels:
                label = self.bin_labels[name]
                label.setText("满载" if is_full else "正常")
                label.setStyleSheet("color: #c62828;" if is_full else "color: #2e7d32;")

    @QtCore.pyqtSlot(str)
    def append_log(self, message: str) -> None:
        timestamp = datetime.datetime.now().strftime("%H:%M:%S")
        self.log_browser.appendPlainText("[{}] {}".format(timestamp, message))

    @QtCore.pyqtSlot(str)
    def update_state(self, text: str) -> None:
        self.state_label.setText(text)
        if "异常" in text or "错误" in text:
            background, foreground = "#7f1d1d", "#fecaca"
        elif "暂停" in text:
            background, foreground = "#78350f", "#fde68a"
        elif "完成" in text:
            background, foreground = "#1e3a8a", "#dbeafe"
        else:
            background, foreground = "#134e4a", "#ccfbf1"
        self.state_label.setStyleSheet(
            "background: {}; color: {}; border-radius: 10px;"
            " padding: 5px 10px; font-weight: 600;".format(background, foreground)
        )

    @QtCore.pyqtSlot(bool)
    def update_connection(self, connected: bool) -> None:
        self.connection_label.setText("已连接" if connected else "未连接")
        background = "#14532d" if connected else "#7f1d1d"
        foreground = "#dcfce7" if connected else "#fecaca"
        self.connection_label.setStyleSheet(
            "background: {}; color: {}; border-radius: 10px;"
            " padding: 5px 10px; font-weight: 600;".format(background, foreground)
        )

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        super().resizeEvent(event)
        self._render_frame()

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        self.worker.stop()
        if not self.worker.wait(10000):
            self.append_log("工作线程未在规定时间内退出")
        event.accept()
