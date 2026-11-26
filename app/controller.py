"""与 UI 无关的分拣控制状态机。"""

import time
from enum import Enum
from typing import Callable, Dict, Optional

from .detectors import Detection
from .protocol import Command, Packet, WasteType, WASTE_NAMES
from .transport import Transport, TransportError


class SystemState(Enum):
    IDLE = "等待识别"
    WAIT_ACK = "等待下位机确认"
    EXECUTING = "下位机执行中"
    COOLDOWN = "等待物体离开"
    COMPRESSING = "压缩中"
    PAUSED = "已暂停"
    ERROR = "通信异常"


EventCallback = Callable[[str, dict], None]


class SortingController:
    def __init__(
        self,
        transport: Transport,
        event_callback: Optional[EventCallback] = None,
        stable_frames: int = 3,
        ack_timeout: float = 2.0,
        max_retries: int = 2,
        compress_after: int = 20,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.transport = transport
        self.event_callback = event_callback or (lambda _name, _data: None)
        self.stable_frames = stable_frames
        self.ack_timeout = ack_timeout
        self.max_retries = max_retries
        self.compress_after = compress_after
        self.clock = clock
        self.counts = {item: 0 for item in WasteType}
        self.bin_full = {item: False for item in WasteType}
        self.state = SystemState.IDLE
        self.pending = None  # type: Optional[WasteType]
        self._candidate = None  # type: Optional[WasteType]
        self._stable_count = 0
        self._missing_frames = 0
        self._last_packet = None  # type: Optional[Packet]
        self._deadline = 0.0
        self._retry_count = 0
        self._compress_sent = False
        self._sequence = 0
        self._active_sequence = None  # type: Optional[int]
        self._active_command = None  # type: Optional[Command]
        self._cooldown_type = None  # type: Optional[WasteType]

    def _emit(self, name: str, **data) -> None:
        self.event_callback(name, data)

    def _set_state(self, state: SystemState) -> None:
        if state != self.state:
            self.state = state
            self._emit("state", value=state.value)

    def reset(self) -> None:
        self.counts = {item: 0 for item in WasteType}
        self.bin_full = {item: False for item in WasteType}
        self.pending = None
        self._candidate = None
        self._stable_count = 0
        self._missing_frames = 0
        self._last_packet = None
        self._retry_count = 0
        self._compress_sent = False
        self._active_sequence = None
        self._active_command = None
        self._cooldown_type = None
        self._deadline = 0.0
        self._set_state(SystemState.IDLE)
        self._emit("counts", values=self.named_counts())
        self._emit("bins", values=self.named_bins())

    def named_counts(self) -> Dict[str, int]:
        return {WASTE_NAMES[key]: value for key, value in self.counts.items()}

    def named_bins(self) -> Dict[str, bool]:
        return {WASTE_NAMES[key]: value for key, value in self.bin_full.items()}

    def recover_after_reconnect(self) -> None:
        """清除通信错误并继续工作，保留已经确认的统计结果。"""
        if self.state != SystemState.ERROR:
            return
        self.pending = None
        self._candidate = None
        self._stable_count = 0
        self._missing_frames = 0
        self._last_packet = None
        self._retry_count = 0
        self._active_sequence = None
        self._active_command = None
        self._deadline = 0.0
        self._set_state(SystemState.IDLE)
        self._emit("log", message="通信已恢复，继续等待识别")

    def process_detection(self, detection: Optional[Detection]) -> None:
        """处理稳定帧判定、冷却消抖和分类指令触发。"""
        if self.state == SystemState.ERROR:
            return

        if self.state == SystemState.COOLDOWN:
            if detection is None:
                self._missing_frames += 1
                if self._missing_frames >= self.stable_frames:
                    self._candidate = None
                    self._stable_count = 0
                    self._cooldown_type = None
                    self._set_state(SystemState.IDLE)
            else:
                # 物体仍在画面中，继续保持冷却，避免同一物体被重复分拣。
                self._missing_frames = 0
            return

        # 在等待确认、执行机械动作或压缩时，不产生新的分类请求。
        if self.state != SystemState.IDLE:
            return

        if detection is None:
            self._candidate = None
            self._stable_count = 0
            return

        if detection.waste_type == self._candidate:
            self._stable_count += 1
        else:
            self._candidate = detection.waste_type
            self._stable_count = 1

        if self._stable_count >= self.stable_frames:
            self._send_classification(detection.waste_type)

    def _send_packet(self, packet: Packet, wait_for_reply: bool = True) -> None:
        try:
            self.transport.send(packet)
        except TransportError as exc:
            self._set_state(SystemState.ERROR)
            self._emit("log", message="发送失败：{}".format(exc))
            return
        self._emit("tx", packet=packet.encode().hex(" ").upper())
        if wait_for_reply:
            self._last_packet = packet
            self._deadline = self.clock() + self.ack_timeout
            self._retry_count = 0

    def _send_classification(self, waste_type: WasteType) -> None:
        """处理满载与序号，并发送 WASTE_RESULT。"""
        self._candidate = None
        self._stable_count = 0
        self._missing_frames = 0

        if self.bin_full[waste_type]:
            self._cooldown_type = waste_type
            self._emit("log", message="{}桶已满载，已阻止分类".format(WASTE_NAMES[waste_type]))
            self._set_state(SystemState.COOLDOWN)
            return

        self.pending = waste_type
        self._cooldown_type = waste_type
        self._sequence = (self._sequence + 1) & 0xFF
        sequence = self._sequence
        self._active_sequence = sequence
        self._active_command = Command.WASTE_RESULT

        packet = Packet(
            Command.WASTE_RESULT,
            bytes((sequence, int(waste_type))),
        )
        self._set_state(SystemState.WAIT_ACK)
        self._emit(
            "log",
            message="发送分类：{}，序号={}".format(
                WASTE_NAMES[waste_type],
                sequence,
            ),
        )
        self._send_packet(packet)

    def poll(self) -> None:
        """轮询接收，并处理 ACK 和动作超时。"""
        for packet in self.transport.poll():
            self._emit("rx", packet=packet.encode().hex(" ").upper())
            self.handle_packet(packet)

        if self.state == SystemState.WAIT_ACK and self._last_packet is not None:
            if self.clock() >= self._deadline:
                if self._retry_count < self.max_retries:
                    self._retry_count += 1
                    try:
                        self.transport.send(self._last_packet)
                    except TransportError as exc:
                        self._set_state(SystemState.ERROR)
                        self._emit("log", message="重发失败：{}".format(exc))
                        return
                    self._emit("tx", packet=self._last_packet.encode().hex(" ").upper())
                    self._deadline = self.clock() + self.ack_timeout
                    self._emit(
                        "log",
                        message="等待 ACK 超时，第 {} 次重发".format(
                            self._retry_count
                        ),
                    )
                else:
                    self._set_state(SystemState.ERROR)
                    self._emit("log", message="ACK 等待超时，重发次数已用完")
        elif self.state in (SystemState.EXECUTING, SystemState.COMPRESSING):
            if self._active_sequence is not None and self.clock() >= self._deadline:
                self._set_state(SystemState.ERROR)
                self._emit("log", message="等待 ACTION_DONE 超时")

    def handle_packet(self, packet: Packet) -> None:
        """处理 ACK、ACTION_DONE、BIN_FULL 和 ERROR。"""
        if packet.command == Command.ACK:
            self._handle_ack(packet)
        elif packet.command == Command.ACTION_DONE:
            self._handle_action_done(packet)
        elif packet.command == Command.BIN_FULL:
            self._handle_bin_full(packet)
        elif packet.command == Command.ERROR:
            message = packet.payload.decode("utf-8", errors="replace")
            self._emit("log", message="下位机错误：{}".format(message or "未知错误"))
            self._set_state(SystemState.ERROR)

    def _maybe_compress(self) -> None:
        """加分项：达到阈值后发送一次 START_COMPRESS。"""
        if (
            self._compress_sent
            or self._active_command is not None
            or sum(self.counts.values()) < self.compress_after
        ):
            return

        self._compress_sent = True
        self._sequence = (self._sequence + 1) & 0xFF
        self._active_sequence = self._sequence
        self._active_command = Command.START_COMPRESS
        packet = Packet(
            Command.START_COMPRESS,
            bytes((self._active_sequence,)),
        )
        self._set_state(SystemState.WAIT_ACK)
        self._emit(
            "log",
            message="达到压缩阈值，发送压缩请求，序号={}".format(
                self._active_sequence
            ),
        )
        self._send_packet(packet)

    def _enter_cooldown(self) -> None:
        self.pending = None
        self._active_sequence = None
        self._active_command = None
        self._last_packet = None
        self._retry_count = 0
        self._deadline = 0.0
        self._missing_frames = 0
        self._set_state(SystemState.COOLDOWN)

    def _handle_ack(self, packet: Packet) -> None:
        if len(packet.payload) < 2:
            self._emit("log", message="收到格式不正确的 ACK")
            return

        original_command = packet.payload[0]
        sequence = packet.payload[1]
        if (
            self.state != SystemState.WAIT_ACK
            or self._active_command is None
            or original_command != int(self._active_command)
            or sequence != self._active_sequence
        ):
            return

        self._retry_count = 0
        self._deadline = self.clock() + self.ack_timeout
        if self._active_command == Command.WASTE_RESULT:
            self._set_state(SystemState.EXECUTING)
        else:
            self._set_state(SystemState.COMPRESSING)
        self._emit("log", message="收到 ACK，序号={}".format(sequence))

    def _handle_action_done(self, packet: Packet) -> None:
        if len(packet.payload) < 1:
            self._emit("log", message="收到格式不正确的 ACTION_DONE")
            return

        sequence = packet.payload[0]
        if (
            self._active_command is None
            or sequence != self._active_sequence
            or self.state not in (SystemState.WAIT_ACK, SystemState.EXECUTING, SystemState.COMPRESSING)
        ):
            return

        if self._active_command == Command.START_COMPRESS:
            self._emit("log", message="压缩动作完成")
            self._enter_cooldown()
            return

        waste_type = self.pending
        if waste_type is None:
            return

        self.counts[waste_type] += 1
        self._cooldown_type = waste_type
        self._emit(
            "log",
            message="{}分拣完成，累计 {} 件".format(
                WASTE_NAMES[waste_type],
                self.counts[waste_type],
            ),
        )
        self._emit("counts", values=self.named_counts())

        self.pending = None
        self._active_sequence = None
        self._active_command = None
        self._last_packet = None
        self._retry_count = 0
        self._deadline = 0.0
        self._maybe_compress()
        if self._active_command is None:
            self._enter_cooldown()

    def _handle_bin_full(self, packet: Packet) -> None:
        if len(packet.payload) < 1:
            self._emit("log", message="收到格式不正确的 BIN_FULL")
            return

        try:
            waste_type = WasteType(packet.payload[0])
        except ValueError:
            self._emit("log", message="收到未知垃圾桶类型")
            return

        self.bin_full[waste_type] = True
        self._emit("bins", values=self.named_bins())
        self._emit("log", message="{}桶已满载".format(WASTE_NAMES[waste_type]))
