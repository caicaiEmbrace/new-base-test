# 智能垃圾分拣上位机

这是一个可无硬件运行的智能垃圾分拣闭环项目：OpenCV 逐帧读取视频或摄像头，
YOLO 识别垃圾类别，分拣状态机通过二进制协议与模拟下位机通信，界面只在下位机
返回 `ACTION_DONE` 后更新统计。

```text
视频 / 摄像头
      ↓ OpenCV 逐帧读取
YOLO Detect（Predict/best.pt）
      ↓ 类别、置信度、检测框
三帧稳定判定 → WASTE_RESULT
      ↓ TCP（普通电脑）或串口（Nano）
ACK → 执行动作 → ACTION_DONE
      ↓
计数、满载状态与 TX/RX 日志
```

## 已实现功能

- 导入本地视频、打开摄像头、切换输入源、暂停和重新播放。
- 长视频逐帧读取、帧进度显示和拖动跳转。
- 调用真实 `Predict/best.pt`，显示检测框、类别和置信度。
- 将模型原始类别映射为可回收、厨余、有害和其他垃圾。
- 实现协议封包、流式拆包、半包、粘包、噪声和坏校验恢复。
- 连续 3 帧稳定识别后发送一次分类请求。
- ACK 超时重发、动作超时错误、断线恢复和请求序号校验。
- 仅在 `ACTION_DONE` 后计数，通过冷却避免同一物体重复计数。
- 处理 `BIN_FULL`，累计数量达到阈值后发送一次压缩动作。
- 后台线程处理视频和推理，退出时释放视频、摄像头和通信资源。

## 项目结构

```text
app/
  controller.py       分拣控制状态机
  detectors.py        YOLO 模型适配和结果转换
  frame_sources.py    视频与摄像头输入工厂
  main.py             程序入口
  protocol.py         二进制协议封包与拆包
  transport.py        TCP、串口和测试内存传输
  ui.py               PyQt5 界面
  worker.py           视频读取、推理和通信后台线程
vedio/
  video_module.py     OpenCV 视频文件输入
simulator/
  lower_simulator.py  TCP 模拟下位机
tests/
  公开测试与边界测试
```

## Docker 运行

推荐使用 Docker，避免本机 Python、Qt 和 YOLO 依赖版本不一致。

```bash
docker compose up --build
```

浏览器打开：

```text
http://localhost:6080/vnc.html?autoconnect=1&resize=scale
```

Compose 会同时启动主程序和 `lower-sim` 模拟下位机。停止容器：

```bash
docker compose down
```

## 本机运行

参考环境为 Python 3.8，也可以使用兼容的 Python 3.10 环境。

```bash
python -m pip install -r requirements-local.txt
```

先启动模拟下位机：

```bash
python -m simulator.lower_simulator
```

再打开另一个终端启动界面：

```bash
python -m app.main --auto-start
```

只处理视频中的少量帧时，也可以在启动参数中切换图像源：

```text
--source video
--source-value assets/assessment_demo.mp4
--source camera
--source-value 0
```

## 通信协议摘要

完整定义见 [PROTOCOL.md](PROTOCOL.md)。

```text
AA 55 | LENGTH | COMMAND | PAYLOAD | CHECKSUM
```

- `LENGTH` 为 `COMMAND + PAYLOAD` 的字节数，范围 1～64。
- `CHECKSUM` 为 `LENGTH`、`COMMAND` 和 `PAYLOAD` 的累加和低 8 位。
- 新动作使用递增的 8 位序号；超时重发沿用原序号。
- 下位机重复收到已完成序号时，只确认，不重复执行机械动作。

分类请求示例：

```text
AA 55 03 01 11 03 18
```

## 状态机

```text
IDLE → WAIT_ACK → EXECUTING → COOLDOWN → IDLE
             ↘ ERROR（重发耗尽或动作超时）
```

- `IDLE`：等待连续稳定识别。
- `WAIT_ACK`：等待下位机确认收到。
- `EXECUTING`：等待机械动作完成。
- `COOLDOWN`：等待目标离开画面，避免重复计数。
- `ERROR`：通信失败；连接恢复后保留已有计数继续运行。

## 测试

```bash
python -m unittest discover -s tests -v
```

测试覆盖协议封装和流式解析、稳定帧、ACK 与完成状态、超时重发、请求序号、
冷却防重复、满载、压缩、断线恢复、视频跳转、YOLO 结果转换和边界输入。

本地 Windows 验证结果：

- 27 个自动测试全部通过。
- 使用真实 `Predict/best.pt` 完成完整演示视频闭环。
- 演示结果：可回收 3、厨余 1、有害 1、其他 1。
- 日志包含 `TX → ACK → ACTION_DONE → 计数更新`。

## 已知问题

- 当前开发机器没有 Docker，因此没有在本机重新执行 `docker compose up --build`；
  Docker 文件保持仓库原始配置，最终提交前应在安装 Docker 的环境复测。
- 普通 CPU 推理速度取决于电脑性能，低性能设备可能低于视频原始帧率。
- 当前使用“连续帧 + 目标离开”防重复，没有实现跨帧目标 ID 跟踪；物体完全离开前
  连续出现多个同类物体时，需要逐个完成离开过程。
- 真实 Jetson Nano、摄像头和串口驱动不能由普通电脑模拟完全替代，需在目标板卡上
  额外验证。

## 提交材料

任务书要求提交运行录屏、设计说明 PPT 和可访问的 GitHub 仓库。最终提交前应确认
三项材料中的功能均能由仓库代码复现。
