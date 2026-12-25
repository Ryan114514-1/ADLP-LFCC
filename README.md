<div align="center">

<img src="assets/adlp_lfcc.png" width="132" alt="ADLP-LFCC icon">

# ADLP-LFCC

**一个一直看着你屏幕、会听也会说的 Windows 桌面搭档。**

Windows 11 · 原生 WPF 界面 · DeepSeek API · 语音输入 / 自定义音色语音输出

`v2.0.0` · MIT · 44 automated tests

</div>

![ADLP-LFCC Windows 11 Fluent HUD 离屏预览](docs/preview/aurora_action_preview.png)

> 这是 WPF 离屏渲染预览（背景是假桌面）；实际运行时 HUD 会从屏幕截图中排除自己。

ADLP-LFCC 是一个常驻在 Windows 屏幕顶部的实时桌面搭档：**它一直看着你的主屏，你可以直接开口说话，它边看边动手；你一开口改口、按下键鼠或按停止，它立刻把控制权还给你。**

它不是一个聊天网页，也不是把截图丢给模型等回答的接力脚本。Python 负责屏幕、声音、屏幕差异和 Win32 操作，界面由自带的 WPF（.NET Framework 4.8）渲染——没有 Edge、WebView、Electron、HTTP 服务或前端打包。

> 灵感来自 OpenAI 的 Skydive 演示；代码、界面与交互是独立实现，与 OpenAI / DeepSeek 没有隶属、认可或合作关系。

## 为什么值得看

- **Voice-first**：不用先打开聊天窗。说话即可，HUD 上的字幕跟随；也可以 `Ctrl+Alt+Space` 打字。
- **一直在看**：4 fps 连续抓屏；每次给模型最新的 1440×900 截图，外加最近 1.5 秒的 6 帧时间带。
- **边听边做**：VAD 检测到你开口约 450ms 后，先把未说完的音频送给 ASR；之后每 650ms 更新一次。转写出来就立刻开始做，不等整句结束。
- **能按住键**：`key_down` / `key_up` / `hold`、`mouse_down` / `mouse_up`、`move_relative`；还可把最多 20 步时序列进一次 `sequence` 调用。
- **可以打断**：新的话会中断旧回合；物理键鼠、Stop 按钮都能接管；敏感操作（删除、支付、发送、卸载……）先弹确认卡。
- **本地声音**：回复可由 Windows SAPI 源音 → 本地 RVC v2 → 48k 播放；实测字幕到开口约 1.26 秒。
- **看得见的反馈**：动作前有 Fluent 角标，动作后有变化框；最近的屏幕还有 20 秒 DVR，可 `look_back`。
- **Windows 11 原生观感**：深色 Fluent tokens、系统 Accent、Segoe UI Variable、8/4px 圆角；无声时屏幕顶部只剩一条细线。

## 快速开始

**要求**：Windows 10/11 x64、Python 3.11+、Pillow、pywin32；WPF 层使用 Windows 自带的 .NET Framework 4.8。

```powershell
git clone <your-repo-url> ADLP-LFCC
cd ADLP-LFCC
python -m pip install -r requirements.txt
python -m adlp_lfcc
```

也可以直接双击 `ADLP-LFCC.exe` 或 `start_adlp_lfcc.cmd`。

1. 首次启动没有 API Key 时会自动打开 **DeepSeek 设置**。填入 Key，或设置 `DEEPSEEK_API_KEY` 环境变量。
2. 默认模型 `deepseek-flash`；可换 `deepseek-v4-pro`，并调整思考强度与单轮步数。
3. 直接说话；或按 `Ctrl+Alt+Space`（空闲时点击顶部小方块也行）。
4. 配置与日志位于 `%APPDATA%\ADLP-LFCC\`。

## 它能做什么

| 能力 | 说明 |
| --- | --- |
| 看屏幕 | 4 fps、1440×900 主屏采样；20 秒内存 JPEG DVR；变化检测；`look_back(seconds_ago)` |
| 听声音 | 16kHz 单声道 waveIn + 30ms 能量 VAD（自适应底噪、300ms pre-roll、600ms 尾静音）；未说完分片 ASR |
| 语音播报 | 一个开关：SAPI 中文源音 → RVC v2 48k 音色 → 48k 播放；预载期间 HUD 显示进度条并锁定输入 |
| 鼠标 | 点击、双击、右键、中键、绝对移动、拖拽、滚动（纵/横）、`mouse_down/up`（含 x1/x2）、`move_relative` |
| 键盘 | 组合键、Unicode 文字输入、`key_down/key_up`、定时 `hold` |
| 连续动作 | `sequence`：一次模型调用本地执行最多 20 步键鼠动作；出错自动放开按住的输入 |
| 安全 | 敏感操作确认卡；物理接管；Stop；`release_all_inputs()` 防止粘键 |
| 画面反馈 | 四角标指示即将点击的位置；前后帧 diff 框出变化；系统 Accent 的 HUD 状态条 |

### 坐标与操作

模型始终按 **1440×900** 的视图坐标出坐标；执行器检查边界后按当前屏幕物理分辨率（例如 2880×1800）缩放，再调用 Win32。动作完成后的结果文本会告诉模型“屏幕是否有变化”，并附上新截图和连续帧带；模型不会在没做的情况下猜自己完成了。

### 中断与接管

- 说话或打字的新指令到达：正在进行的 SSE 流和未完成的本轮工作对话被丢弃。
- 任务进行时，任何**真实**键盘按下 / 鼠标按键 / 滚轮都会触发 takeover；自动注入的输入有标记并有 automation 事件保护，不会被误判。
- 敏感文字、URL 会在执行前询问。确认卡按 `Esc` 等同拒绝。

## 工作方式

```
 ScreenStream (4 fps) ── frame + 6-frame time strip ──┐
 VoiceListener (VAD → partial/final ASR) ────────────┤
                                                     ▼
                                             LiveSession (DeepSeek SSE)
                                                     │ tool calls
                                                     ▼
                                      ToolExecutor (Win32 / look_back)
                                                     │
            snapshot · action · change · confirm ──JSONL──▶ AuroraLayer.exe (WPF)
```

- **Aurora Layer**（C# WPF）：620×136 HUD、全屏点击穿透 overlay、输入条、设置窗、确认窗。
- **Live Loop**（Python）：连续屏幕、语音 VAD、ASR、流式回合、工具执行、中断。
- 两者由 stdin/stdout 的 UTF-8 行 JSON 通信——没有端口，没有 WebView。
- 更多设计细节见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 语音：本地音色与预载

语音播报是设置窗口里的一个开关（**语音播报回复**，不新增页面）。开启后使用你本地提供的 RVC v2 48k 音色：SAPI 先合成源 WAV，再由本地 GPU 上的 RVC 转成 ADLP-LFCC 的声音；完整模型约 1.3GB，**不随 GitHub 仓库分发**；文件结构与可选依赖见 [docs/VOICE_SETUP.md](docs/VOICE_SETUP.md)。

```text
models/voice/                # 需要在本地自备，已被 .gitignore 排除
├─ baiz.pth                  # RVC v2 48k/f0 权重
├─ baiz.index                # FAISS 声学检索索引
├─ contentvec/               # HuBERT 内容特征（config + safetensors）
└─ rmvpe/                    # RMVPE 基频模型（config + safetensors）
```

- 首次启用会后台加载 + GPU warmup，约 15–24 秒；此时 HUD 显示“语音预载中…”及 Fluent 进度条，**不接受输入，也不执行操作**。
- 预热完成后，实测字幕到开口约 **1.26 秒**；长于一句的文本按标点切块。
- 播报期间自动临时静音麦克风并在结束后 180ms 恢复，避免自己的声音触发下一回合。
- 缺模型或加载失败时会退回 Windows SAPI 中文声，不影响文字使用。

## 实测与测试

| 项目 | 结果 |
| --- | --- |
| 单元测试 | **44 tests OK**（`python -X utf8 -m unittest discover -s tests -p "test_*.py" -q`） |
| 原生界面 | `python tools/build_native.py --selftest` → `SELFTEST OK` |
| 真实任务 | `Win+R` → 计算器 → `128×37` → 计算器窗口真的显示 `4,736`（24 秒） |
| 坐标/输入 | 视图 `(720,450)` → 物理 `(1440,900)`；真实点击后在测试文本框输入 `ADLP-LFCC E2E OK` |
| 安全流程 | 测试连接、保存设置、敏感确认「允许这一次」、Esc 关闭均已实机通过 |
| 语音 | RVC 48k 输出 5.96s；ASR 回读语义一致；字幕→开口 1.26s |
| 系统 | Windows 11 build 26200 / 2880×1800 @200% / 深色主题 |

更完整的“测了什么、没测什么、修过什么”见 [docs/VERIFICATION.md](docs/VERIFICATION.md)。

## 诚实的边界

- 目前是 Windows 单主屏、可用的早期版本；没有跨平台。
- **不是 Skydive 那一代实时 token 架构**：DeepSeek Chat Completions 是图片输入而不是视频 token 流；这里是 4fps 抓屏 + 每步 6 帧/1.5 秒帧带（`contact sheet`）。
- ASR 仍是按段请求，不是音频 token 流；当前 TTS 播报时会暂时静音麦克风，所以不能用说话打断她，只能键鼠/Stop。
- 没有 OSWorld 分数、没有和 Skydive 的同条件对照；不要把自测任务当成通用智能保证。
- 麦克风 always-on：实测会把附近的人声当指令；不使用时请静音或退出。
- 多屏、锁屏/UAC 安全桌面、Mica/Acrylic、无人值守的长期自动化尚未支持。
- 屏幕、音频与发送内容会进入你的 DeepSeek API（和所选 ASR）请求；不要在有敏感信息的屏幕上随意使用。API 用量由你的账号承担。

## 项目结构

```text
adlp_lfcc/
├─ app_runtime.py      # 线程、WPF JSON 行桥、状态泵、设置
├─ live_session.py     # 流式回合、中断、确认、look_back、连续帧带
├─ screen_stream.py    # 4fps 抓屏、20s DVR、contact sheet
├─ audio.py            # waveIn、VAD、partial/final WAV
├─ api.py              # DeepSeek Chat SSE / ASR 客户端
├─ tools.py            # Win32 复杂键鼠、坐标缩放、safety heuristic
├─ takeover.py         # WH_KEYBOARD_LL / WH_MOUSE_LL 物理接管
├─ speech.py / rvc_voice.py # RVC 音色与播报
├─ rvc/                # vendored MIT zero-rvc 推理模块 + LICENSE
└─ ...
native/                 # WPF 渲染层 C# 源码 + AuroraLayer.exe
tests/                  # 44 个离线单元测试（不触屏、不调用真实 API）
tools/build_native.py   # 用 Windows 自带 csc 重建 WPF 层
docs/                   # 架构与验证记录
models/voice/           # 本地语音模型，不入 Git
```

重建与测试：

```powershell
python -X utf8 -m unittest discover -s tests -p "test_*.py" -q
python -X utf8 tools/build_native.py --selftest
python -m adlp_lfcc
```

## 致谢与许可

本项目以 MIT 许可发布（见 [LICENSE](LICENSE)）。RVC 推理部分借用了 MIT 的 zero-rvc 实现；对应的 RVC 模型权重、ContentVec、RMVPE 及其许可属于各自作者。Skydive 是 OpenAI 的产品，本项目与之无关联。
