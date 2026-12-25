# Verification — ADLP-LFCC Aurora Layer / Live Loop（第二代）

更新：2026-12-25。用户明确“你可以实际测试了”之后，已完成下面的实机验证。
环境：Windows 11 build 26200，2880×1800 主屏、200% 缩放，深色主题，系统 Accent（DWM AccentColor）读出为 #617884。

## 已通过

### 离线检查

- python -X utf8 -W error -m compileall -q adlp_lfcc tests tools：通过
- python -X utf8 -m unittest discover -s tests -p "test_*.py" -q：44 tests OK
- python tools/build_native.py --selftest：构建成功，SELFTEST OK
- AuroraLayer.exe --preview 离屏渲染：PREVIEW OK（无窗口）；成品见 docs/preview/

### 实机验证（在修复下面两个核心 bug 之后）

1. 启动：pythonw run_adlp_lfcc.pyw 起 AuroraLayer.exe；枚举到 620×136 DIP 的 HUD（物理 1240×272，屏幕上方居中）和全屏 overlay。所有 ADLP 窗口默认不在 ImageGrab 截屏里（SetWindowDisplayAffinity 生效；截屏看到的是真实桌面）。测试完成后进程树已关闭，没有留在后台。
2. 全局热键：工具层 SendInput 发 Ctrl+Alt+Space → 出现 “ADLP-LFCC Type” 输入窗（640×68，位于 HUD 下方）。焦点修复后 GetForegroundWindow 返回该窗口，可以直接输入。
3. 文字问答 + 屏幕理解：在输入窗用 Unicode SendInput 输入中文并 Enter → 状态从 thinking 到 idle，约 1.2 秒看到第一段流；模型回答：“这是 DeepSeek Harness 窗口，正在处理图标 12 种配色，右侧显示青色环形图标。” 与当时真实屏幕上 DeepSeek Harness 的窗口内容一致。
4. 坐标换算 / 鼠标动作：让模型把鼠标移到屏幕正中央 — 收到 action 事件 {kind:move,nx:.5,ny:.5,label:"移过去 (720,450)"}；DPI-aware GetCursorPos() 得到物理坐标 (1440, 900)。说明 1440×900 view→2880×1800 物理的换算正确。
5. 真实点击 + 输入 E2E：新建一个 900×280 的测试文本框（ADLP Typing Lab；记录控件实际内容到文件）。让模型在其中输入 “ADLP-LFCC E2E OK” — 模型先 left_click（view 720,450），然后 type；从测试控件读回的实际文字为 “ADLP-LFCC E2E OK”，一字不差，约 5 秒完成。
6. HUD 菜单 / 设置窗口：在 HUD 处于 active 状态时，按真实屏幕物理坐标模拟点击菜单按钮（1984,160）→ 出现 “ADLP-LFCC DeepSeek Settings” 窗口，且它成为前台窗口；按 Esc 后窗口隐藏，前景回到之前的窗口。菜单点击在状态消息修复之后 WindowFromPoint 命中 HwndWrapper[AuroraLayer.exe…]（之前命中的是 Chrome，因为 panel 当时根本没被激活）。
7. VAD → ASR → 模型回合：测试期间，语音监听器真实检测到语音（voice_level 0.23）→ phase=transcribing → ASR 返回 “嗯，马上。” → thinking → idle，模型自然回复 “好，我在这儿等着，你直接说就行。”。这证实了“真实声音→VAD→ASR→新回合”的通路；但也暴露出 always-on 监听会把旁边的人声当指令（见下面）。这句是测试时环境里的语音，不是我们播放的 TTS。

8. 设置页测试/保存：UIA 调用「测试连接」→ 状态成功显示 “连接成功 · deepseek-flash、deepseek-v4-pro”；「保存设置」→ settings 窗口隐藏（700ms 后）并发 toast “设置已保存，下一句就生效。”，会话保持正常。
9. 敏感操作确认：让模型往测试文本框输入含“删除”的句子 → HUD phase thinking→confirming，出现 “ADLP-LFCC Confirmation”（960×600 物理 / 480×300 DIP），UIA 可见理由 “即将输入可能敏感的文本：请删除所有文件。”；Invoke「允许这一次」→ 模型继续并实际输入 “请删除所有文件。”。

10. 空闲设置热区：加 130×30 DIP 透明可点区，background 用 alpha=1（全透明在 layered window 上会被 WindowFromPoint 跳过 —— 第一次测试失败的地原因）。修复后从空闲 HUD 直接点顶部小方块 → settings 打开并前台，Esc 关闭，实测通过。

### 实机多步任务：Win+R → 计算器 → 128 × 37（2026-12-25 14:37）

- 新起一个（确认只有一个）AuroraLayer 实例；通过 Ctrl+Alt+Space 输入任务：“请实际操作电脑完成这个任务：用 Win+R 打开“运行”对话框，启动计算器（calc.exe），用计算器算出 128 × 37，并让结果显示在计算器窗口上。完成后用一句话告诉我结果。不要用 PowerShell 或命令行直接算，不要打开其他程序。”
- 全流程 24 秒，状态流 thinking → acting（多次，2 次 pointer action）→ idle。最终 caption：“128 × 37 = 4,736，结果已经显示在计算器窗口上了。”
- **独立复核（UIA）**：Windows 计算器窗口为前台，Automation 树里有 “表达式为 128 × 37=”“显示为 4,736”“历史记录 128 × 37= 4,736”。不是只看模型自报。
- 完成后关闭计算器窗口、终止 runtime；确认没有 AuroraLayer/pythonw 残留。
- 测试卫生发现：若旧实例未杀干净，全局热键会被旧实例抢到，新实例的调试 state 文件不会变化。清理到单实例后重跑成功；产品层尚未做单实例互斥锁。

### 实机发现的 bug 与修复（均有重测）

1. **WPF UI 收不到 state（最致命）**：Console.In 对重定向 stdin 仍使用 OEM 代码页解码；含中文 caption 的 state JSON 解码失败，被静默 continue。屏幕 HUD 永远停在初始 idle/无 panel，菜单也无反应。修复：Program.cs 用 new StreamReader(Console.OpenStandardInput(), UTF8) 显式读 stdin。修复后日志出现 HUD phase idle→thinking，HUD 正常展开/可点击。
2. **全局热键的输入窗拿不到键盘焦点**：WPF 的 Show/Activate 不能越过 Windows 前台锁；在 WPF UI 线程与 worker 线程里调用 AttachThreadInput 都返回 false。同一个 ctypes 调用从 Python 的普通线程发起则成功。修复：UI 显示输入窗后发出一条 focus_window 事件，Python runtime 用 AttachThreadInput + SetForegroundWindow 把对应窗口带到前台；设置/确认窗用同一机制。修复后 GetForegroundWindow 正确为 ADLP-LFCC Type，输入文字可用。
3. 早先的“HUD 菜单点击不中”不是另一个点击 bug，而是 1 导致的 panel 未展开 + 没有 hit-test；修复 1 后菜单可点击、settings 可打开。

## 仍未在实机验证

- Mica/Acrylic 等真实的 Windows 11 系统材质：目前是 Windows 11 Fluent dark token（#202020/#2D2D2D、Segoe UI Variable、8/4px 圆角、系统 Accent），没有调用 DwmSetWindowAttribute 的 Mica；离“原版 Windows11 设置页”的系统背板还有差距。
- look_back 的 DVR 回放；基于新话语的抢占（本轮只测过热键 takeover）；真实麦克风完整句子识别为预期文字。
- **always-on 麦克风**会捕捉旁边的普通说话（早先捕获过“嗯，马上。”）；现在播报期间会自动临时静音 VAD 并在播完 180ms 后恢复，但用户口述打断仍不可用（可用键鼠/Stop）。
- 首次开启语音播报需要后台加载 RVC 模型并 warmup：本次实机 24.3s（另一次独立 Speaker 14.9s）；这段只发生在启动/刚开启时。之后的句子到开口延迟目标 ≤2s。
- HUD 的实际观感只能用 --preview 离屏渲染查看；WDA 排除了实际截屏，所以没有实机 HUD 截图。
- 200% DPI 已由窗口物理矩形与 GetCursorPos 间接证实，但多屏/缩放变化未测。

## 实机测试后状态

应用与测试窗口（ADLP Typing Lab、尝试过的 Notepad 进程）均已关闭；测试临时状态只留在 .tmp 的测试目录，不进入交付。

## 历史（实机前）的离线发现

2026-12-25 下午：为游戏/连续桌面操作新增 `key_down` / `key_up` / `hold` / `mouse_down` / `mouse_up` / `move_relative` / `middle_click` / 横向滚动；`sequence` 支持一次模型调用内本地顺序执行最多 20 步键鼠动作（含敏感输入扫描、嵌套禁止、出错自动松开），44 项测试通过；Tk 测试窗口的事件验证了按住 W 约 493ms、Shift 约 315ms、鼠标右键约 302ms 后松开；相对移动成功改变光标（Windows 指针加速会让精确倍率不固定），42 项离线测试通过。

离线阶段还发现并修复过：最右按钮超出面板、TTS/配色改版前的布局问题、鼠标坐标换算 (1440×900 → 2880×1800) 等。硬件/屏幕/WDA/焦点在本轮之前并未实机验证；现在以上面的实机结果为准。

## ADLP-LFCC 语音播报实机（2026-12-25 16:52）

- 用户给的 `baiz.pth`（RVC v2，48k，f0，109 spk，epoch 54）和 `baiz.index`（FAISS IndexIVFFlat 26269×768）已复制到 `models/voice/`。另下载 ContentVec HuBERT (377MB) + RMVPE (362MB) 到 `models/voice/`；无需联网即可运行后续语音。
- BaizVoice 在 MX550 2GB GPU 上加载：`synthesizer` strict 缺的 103 个键全在训练用的 `enc_q`，推理路径权重完整；ContentVec/RMVPE 加载后 `infer` 正常。
- 用 SAPI 生成测试句后做 RVC 转换：输出 48k/5.96s；ASR 回读语义一致，仅一个同音字不同——语音可懂。
- 端到端开启设置按钮 tts_enabled 后：真实 app 发 “只回复：你好。”，从 caption 最终 idle（state._time 1798188771.605）到 mic_muted 变 true 的第一条 state（1798188772.869）= **1.264s**；播放中 mic_muted 为临时 true，之后自动恢复 false；期间没有新的 transcribing 自激回合。
- 预热后同句重现：20 字的句子 SAPI→RVC→开场 1.71s（独立 Speaker）。与默认不启用时相比没有新前端页面，只有一个已有的「语音播报回复（ADLP-LFCC 的声音）」开关。
- 未处理：实际听感未由人耳评价（只能由 ASR/日志/回调验证），云端 GPU 也未使用（用了本机 CUDA）。

### 预载门控实测（补）

- 预载期间（约 24s）：state phase=preloading，HUD 主字幕“语音预载中…”、左侧状态“请稍候”，面板展开；字幕下方是 3px 高的 Windows 11 Fluent 式细线进度条（#3A3A3A 轨道 + Accent 滑块，1.9s ease-in-out）。此时按 Ctrl+Alt+Space 不出现输入窗，submit_text/VAD 被拒绝，状态不会进入 thinking，也不会有任何 tool action。完成后 phase 回 idle，caption“语音已就绪”，输入恢复。
- 离线 `--preview` 已渲染 `wpf_hud_preloading.png` 目视确认进度条与 caption 不重叠、圆角/颜色与深色 Fluent 面板一致。

## 连续画面 + 边说边做（2026-12-25 晚）

- 新增 `ScreenStream.recent_frames` / `build_video_sheet`，6 帧 / 1.5s，3×2 contact sheet，旧→新、带相对时间。`LiveSession._video_sheet_parts` 在首条 user 消息及每次动作后的最新屏幕后附加。真实 app 在 tts 预载完成后发“只回复 OK。”→ 正常 thinking→idle，无 `video sheet failed` 日志；图片输入请求被 API 正常接受（2 张图：当前全尺寸截图 + 6 帧帧带）。
- 边说边做通过手动给 LiveSession 喂 SAPI 产生的前 1.15s 未说完 WAV（submit_audio partial=True）测得：1.01s 后 state=thinking，heard=“请把鼠标。”（还没有 final）；随后喂完整 WAV：transcribing→thinking→acting 移过去 (720,450)。说明 partial 先开始回合、final 到达后接力。真实麦克风→VAD partial 回调这一步还没在本次用真人语音验证（无法人工发声），但 SAPI→WAV→LiveSession 路径与单元逻辑都通过。
- 44 tests OK（新增 video sheet 尺寸/旧→新过滤测试）。
