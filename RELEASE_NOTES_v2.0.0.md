# ADLP-LFCC v2.0.0

Windows 11 Fluent 深色 HUD · 原生 WPF（.NET Framework 4.8）· DeepSeek Live Loop

## 这一版

- 常驻顶部 HUD：系统 Accent、Segoe UI Variable、8/4px 圆角；空闲只留一条细线。
- 连续屏幕：4 fps、20s DVR、look_back；每次给模型最新截图 + 最近 1.5s/6 帧时间带。
- 语音：VAD + partial ASR 边说边做；可选本地 RVC 48k 音色播报（模型不随仓库分发）。
- Win32 工具：点击/拖拽/滚动、Unicode 输入、key_down/up/hold、mouse_down/up、move_relative、sequence 最多 20 步。
- 打断与安全：物理键鼠接管、Stop、敏感确认、自动 release_all_inputs。
- 界面预览：[docs/preview](docs/preview/)；验证记录：[docs/VERIFICATION.md](docs/VERIFICATION.md)。
- 44 个离线单元测试通过；真机跑过 Win+R → 计算器 128×37 → 4,736。

## 安装

- Windows 10/11 x64，Python 3.11+，`python -m pip install -r requirements.txt`。
- 下载 release-assets 的 Setup，或直接运行目录里的 `ADLP-LFCC.exe`。
- 首次启动在设置窗口填 DeepSeek API Key。语音模型不包含，见 docs/VOICE_SETUP.md。

## 已知边界

- 4fps 抓帧 + 帧带，不是原生视频 token；ASR 是分段请求；TTS 播报时暂静音麦克风。
- 单主屏、Windows only；没有 OSWorld/Skydive 同条件基准。
