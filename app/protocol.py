"""上位机二进制通信协议。

帧格式见仓库根目录的 ``PROTOCOL.md``。解析器按流式数据处理，不假设
一次 ``recv`` 恰好得到一帧。
"""

from dataclasses import dataclass
from enum import IntEnum
from typing import List


HEADER = b"\xAA\x55"
MAX_BODY_LENGTH = 64


class Command(IntEnum):
    WASTE_RESULT = 0x01
    ACK = 0x02
    ACTION_DONE = 0x03
    BIN_FULL = 0x04
    START_COMPRESS = 0x05
    HEARTBEAT = 0x06
    ERROR = 0x7F


class WasteType(IntEnum):
    HAZARDOUS = 0x01
    OTHER = 0x02
    RECYCLABLE = 0x03
    KITCHEN = 0x04


WASTE_NAMES = {
    WasteType.RECYCLABLE: "可回收垃圾",
    WasteType.KITCHEN: "厨余垃圾",
    WasteType.HAZARDOUS: "有害垃圾",
    WasteType.OTHER: "其他垃圾",
}


@dataclass(frozen=True)
class Packet:
    command: Command
    payload: bytes = b""

    def encode(self) -> bytes:
        """按协议生成完整二进制帧，并检查长度与参数类型。"""
        try:
            command = int(self.command)
        except (TypeError, ValueError) as exc:
            raise ValueError("命令字必须是有效的 Command") from exc
        if command < 0 or command > 0xFF:
            raise ValueError("命令字必须是一个字节")

        try:
            payload = bytes(self.payload)
        except (TypeError, ValueError) as exc:
            raise ValueError("PAYLOAD 必须是字节数据") from exc

        # LENGTH 包含 COMMAND 和 PAYLOAD，因此最大 PAYLOAD 长度是 63。
        body = bytes((command,)) + payload
        if not 1 <= len(body) <= MAX_BODY_LENGTH:
            raise ValueError(
                "LENGTH 必须在 1～{} 字节范围内".format(MAX_BODY_LENGTH)
            )

        length = len(body)
        # 校验范围从 LENGTH 字段开始，因此必须把长度字节本身也算进去。
        checksum = (length + sum(body)) & 0xFF
        return HEADER + bytes((length,)) + body + bytes((checksum,))


class StreamParser:
    """把任意分片的 TCP/串口字节流增量解析为 Packet。"""

    def __init__(self) -> None:
        self._buffer = bytearray()
        self.error_count = 0

    def reset(self) -> None:
        self._buffer.clear()
        self.error_count = 0

    def feed(self, data: bytes) -> List[Packet]:
        """把任意分片的数据流转换为完整数据包。"""
        self._buffer.extend(data)
        packets = []  # type: List[Packet]

        while True:
            header_index = self._buffer.find(HEADER)
            if header_index < 0:
                # 只保留末尾孤立的 AA，它可能是下一段数据中帧头的前半部分。
                if self._buffer and self._buffer[-1] == HEADER[0]:
                    del self._buffer[:-1]
                else:
                    self._buffer.clear()
                break

            if header_index:
                del self._buffer[:header_index]

            # 帧头之后还需要 LENGTH 字段，当前片段可能尚未到齐。
            if len(self._buffer) < 3:
                break

            length = self._buffer[2]
            if not 1 <= length <= MAX_BODY_LENGTH:
                self.error_count += 1
                del self._buffer[0]
                continue

            frame_length = len(HEADER) + 1 + length + 1
            if len(self._buffer) < frame_length:
                break

            body = bytes(self._buffer[3 : 3 + length])
            expected_checksum = sum(self._buffer[2 : 3 + length]) & 0xFF
            actual_checksum = self._buffer[3 + length]
            if expected_checksum != actual_checksum:
                self.error_count += 1
                # 只丢掉一个字节，再从后面寻找下一个 AA 55 帧头。
                del self._buffer[0]
                continue

            try:
                command = Command(body[0])
            except ValueError:
                self.error_count += 1
            else:
                packets.append(Packet(command, body[1:]))

            del self._buffer[:frame_length]

        return packets
