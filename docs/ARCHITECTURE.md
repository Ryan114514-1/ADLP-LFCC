# Architecture — ADLP-LFCC Aurora Layer / Live Loop

状态：**第二代（WPF 原生渲染层）已完成离线构建、无窗口自检与核心链路实机验证。实机结果见 docs/VERIFICATION.md。**
本文件描述当前代码，不描述已经删除的第一代 Aurora Deck / Edge 网页壳。

## 1. 不变量

- **不用 Edge / 浏览器 / WebView / HTTP 服务。** Python 直接以 stdin/stdout 的 UTF-8 JSON 行与 native\AuroraLayer.exe 对话。
- **看屏幕、听声音、执行动作、调用模型都在 Python 进程。** WPF 子进程只画像素、收集窗口内点击、接收打字并显示设置/确认表单；它不调用网络、不读屏幕、不操作键鼠。
- **默认只支持单主屏。** 视图统一为 1440×900；物理分辨率通过 GetSystemMetrics 得到并换算。
- **任何回合在没提交前只是工作副本。** 被新话语或物理接管打断时，工作副本丢弃，已提交 conversation 还原。
- **API Key 不进日志。** 只在 config.json 与本地 stdin/stdout 桥里出现；write_log 仅写不含密钥的错误与状态。

## 2. 进程与线程

### Python 主进程

```
main thread      main(): enable DPI awareness → LiveRuntime.start() → wait()
ScreenStream     ScreenStream.run()                      （约 4 fps 抓屏、DVR）
VoiceListener    VoiceListener.run()                     （waveIn 轮询 + VAD）
ASR queue        LiveSession._asr_loop()                 （逐段调用 /v1/tools/asr）
Turn loop        LiveSession._turn_loop()                （流式 DeepSeek + 工具）
InputTakeover    WH_KEYBOARD_LL / WH_MOUSE_LL 消息循环
GlobalHotkey     Ctrl+Alt+Space RegisterHotKey 消息循环
state pump       LiveRuntime._sender_loop()              （约 75 ms）
UI reader        _read_ui_stdout()                       （stdout JSON 行）
UI logger        _read_ui_stderr() → logs/live.log
```

### WPF 子进程

native\AuroraLayer.exe：WPF UI 线程 + 一个 Console.In.ReadLine 线程；所有消息经 Dispatcher 到 UI 线程。
没有控制台窗口（/target:winexe，subprocess.CREATE_NO_WINDOW），标准输入输出仍是可用管道。

### 启动握手

1. app_runtime 调 enable_dpi_awareness()（SetProcessDpiAwarenessContext(-4) 等），构造 ScreenStream 时记下物理分辨率与 view/scale。
2. 启动 AuroraLayer.exe；WPF 的 Application.Startup 创建 OverlayWindow、HudWindow，随后 Show；Input/Settings/Confirm 窗口先构造不显示。
3. 每个 Window 的 SourceInitialized / Loaded 设置扩展样式并调用 SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE=0x11)。HUD 同时有 WS_EX_NOACTIVATE|WS_EX_TOOLWINDOW；overlay 再加上 WS_EX_TRANSPARENT。
4. UI 线程在 ApplicationIdle 发 {"t":"ready"}。
5. LiveRuntime.start 的 _ui_ready.wait(4.0)；成功后 screen.start()、voice.start()、watcher.start()、session.start()、hotkey.start()，再启 sender pump。
   —— 这条握手保证屏幕采样开始前 HUD 已经尝试过 WDA。
6. sender pump 第一次发 {"t":"state", …}；UI 收到 state 才显示状态。没有 Key 时 Python 在 ready 处理里发 {"t":"settings_data", …} 自动开设置。
7. **实机重要修复**：WPF 端必须用显式 UTF-8 StreamReader 包 Console.OpenStandardInput()（不能只靠 Console.In；中文 state JSON 会被按 OEM 码页解码而失效）。输入窗/设置/确认窗经 UI 的 focus_window 消息交给 Python runtime，在普通线程里 AttachThreadInput(foreground)+SetForegroundWindow 取得前台焦点；WPF UI 线程里同一调用在实机中返回 false。

### 退出

- UI「退出 ADLP-LFCC」→ {"t":"quit"} 并 app.Shutdown()；Python reader 取到 EOF → request_stop()。
- Python shutdown() → 各线程 stop → 发 {"t":"quit"} → proc.wait(2.5) → 必要时 kill。
- UI 崩溃导致 stdout EOF：reader 同样 request_stop()；这样不会留孤儿屏幕/语音线程。

## 3. 坐标与视图

- ScreenStream.physical_width/height = get_screen_size()（Win32 GetSystemMetrics，返回物理像素；本机 2880×1800）。
- view_width=1440，view_height = round(1440 * ph / pw)（本机 900）。
- scale_x = pw / view_width = 2、scale_y = ph / view_height = 2。
- 传给模型的截图是 view 大小；上一代实测里模型按 1440×900 输出坐标——这与本代统一视图一致。
- ToolExecutor(view_size=(1440,900))：验证 0 ≤ x < 1440，0 ≤ y < 900；然后 round(x * scale_x) 得物理坐标，传给 Win32。返回值仍是 view 坐标。
- 动作事件：nx = x / 1440，ny = y / 900；WPF 的覆盖层用 ActualWidth/ActualHeight（DIP）乘 normalized 得自己的位置。在 200% 缩放的主屏上 DIP 是 1440×900，这与 view 相同。
- 连续键鼠：tools.py 的 key_down/key_up/hold 用 SendInput 的 KEYEVENTF_KEYUP，mouse_down/mouse_up 支持 left/right/middle/x1/x2；move_relative 用 MOUSEEVENTF_MOVE（dx、dy 按 view→physical 缩放，可 duration 分步，Windows 指针加速会让实际位移有偏差）；_HELD_VKS/_HELD_BUTTONS 追踪按住状态，live_session 在 finally 与打断路径里 release_all_inputs()。
- sequence：ToolExecutor 内部循环执行最多 20 个子动作（禁止嵌套，每步检查 cancel_event；任一步失败 release_all_inputs 后抛出）；它是纯本地循环、一次模型往返，用来降低多次 thinking 带来的延迟。sensitivity_reason 会递归扫描 sequence 内的 type。
- 变化框：changedetect 返回 1440×900 视图坐标；app_runtime 转成 nx/ny/nw/nh 再发给 UI。

## 4. ScreenStream

- threading.Thread daemon；循环周期 1/fps（4 fps → 250 ms）。
- capture.grab_primary_screen() 取原图 → LANCZOS.resize(view) → RGB。
- 指纹：缩到约 120 宽灰图（约 9000 字节），与上次逐字节平均绝对差 > 2.5 算 changed，更新 last_sig/last_change。
- _latest（PIL Image）、_latest_id、_latest_at、_last_change_at、_change_count。
- **DVR**：每次采样把 view 存成 JPEG quality=64 放入 deque，maxlen = int(fps*20)=80；元素 (monotonic_time, frame_id, jpeg_bytes)。look_back(seconds_ago) 用最接近目标时间的元素，返回 (jpeg, actual_age, frame_id)。实际内存约每张数十到百余 KB。
- latest(timeout) 等首帧；wait_for_newer(prev_id, timeout) 到有更新帧（条件变量 wait_for；超时返回最新）。
- 异常只记 log 并继续，不崩溃。停止：_stop_event + cond.notify_all。

## 5. 语音链路

### 采集：audio.WinMicrophone

ctypes 调 winmm：
- waveInOpen(WAVE_MAPPER, WAVEFORMATEX: PCM, 1 channel, 16000 Hz, 16 bit)
- 4 个 90 ms 缓冲（2880 bytes each），waveInPrepareHeader/AddBuffer，waveInStart
- 定时 poll WHDR_DONE 的 header；复制 dwBytesRecorded 字节 → waveInUnprepareHeader → 重新 prepare/add → 继续
- close: waveInStop/Reset → unprepare → close。

### VAD：audio.VoiceListener

- 把设备数据拼成 30 ms 帧（960 bytes），rms_level = sqrt(mean(sample²))/32768。
- level = min(1, rms*8)，state 里给 UI 的 voice_level 取两位小数。
- 底噪：quiet 时 noise = noise*0.985 + level*0.015；threshold = max(0.022, noise*3.2)。
- 起始：level > threshold 时把 12 帧 pre-roll 加入句子；结束：600 ms 连续低于 threshold*0.72 且句子 ≥240 ms，或 25 s 上限。
- 完整句 → wav_bytes_from_pcm (RIFF 16k mono) → session.submit_audio() 的 queue。
- muted：_level=0，不收集；stats(): status（starting/listening/error/stopped）、level、speech、muted、error。
- 采集线程在出错时 log 并终止；UI 以 mic_status=error 提示“麦克风不可用 · 可打字”。

### ASR：api.DeepSeekClient.transcribe

- endpoint: api_root(base_url) + /v1/tools/asr（若 base 已 /v1 则加 /tools/asr）。
- multipart/form-data，字段 file，filename speech.wav，Content-Type audio/wav；Authorization Bearer，accept json。
- 返回 JSON text/duration_ms；空 text 不提交。异常/超时→phase=error caption“没听清：…”。
- **文档已确认该接口一次发送整段 WAV，返回全文，不支持流式。** 600ms 尾静默是端点延迟，不冒充流式。

### TTS（可选，默认关）

- speech.Speaker：仍是同一个 tts_enabled 开关，没有新页面。开启后后台加载语音模型 baiz.pth/.index + ContentVec HuBERT + RMVPE（models/voice），并做一次 GPU warmup（冷载+预热约 15–24s，仅启动一次）。
- 每句：SAPI Huihui 合成 22.05k源 WAV → BaizVoice（RVC v2 48k f0，FAISS index_rate 0.75，GPU）→ 48k 播放。预热后实测字幕到开口约 1.26–1.71s。预载完成前：LiveRuntime 进入 phase=preloading，HUD 显示「语音预载中…」并展开；全局热键、submit_text、VAD/ASR 输入全被拒绝（VAD 临时静音），不发起回合、不执行任何操作；完成后回 idle、「语音已就绪」。若加载失败才退回 SAPI 声音。preloading 时 HUD caption=「语音预载中…」、左侧状态=「请稍候」；caption 下方有 Windows 11 Fluent 细线进度条：3px 高圆角 track(#3A3A3A, 285×3) + 96×3 Accent 滑块，1.9s ease-in-out 来回滑动，只有 preloading 时显示。
- 播放前回调 _on_tts_active(True)：临时 set_muted(True) 防止自己的声音被 VAD/ASR 当新话；播完等 180ms 再恢复。HUD 状态显示「正在说…」。没有回声消除/双工 barge-in；可随时用键鼠/停止接管。

## 6. LiveSession 回合机

### 状态

phase ∈ idle, preempting, transcribing, thinking, acting, confirming, takeover, error。
snapshot() 在锁内返回：
phase、caption、heard、assistant、busy（transcribing/thinking/acting/confirming/preempting）、
action（{seq,kind,x,y,label}）、action_seq、change（{seq,boxes}）、change_seq、pending_confirm（{id,reason}）。

### 输入

- submit_text(text)：设置 _pending_text、_takeover=False、_interrupt.set()、_ack_confirm_locked(False)；若 idle/error/takeover 则 phase=preempting；notify cond。
- request_takeover()：清 _pending_text、_takeover=True、_interrupt.set()、清 confirm；若正忙 phase=takeover、caption=已停下。
- resolve_confirm(id, allow)：匹配 pending id 后设 decision/event。
- submit_audio(wav)：放入 ASR queue，由 _asr_loop 处理，不阻塞 VAD 线程。

### _turn_loop / _run_turn

- 等待 _pending_text、取走 text 并 _interrupt.clear()（同一 Condition 临界区）。
- _run_turn：
  1. 取最新 frame；encode_screenshot(frame.image, quality=84)（JPEG）；deepcopy(self.conversation) 成 working；prune_old_screenshots 保留最新 4 张。
  2. 追加 user message：text + 当前屏幕 W×H + _cursor_anchor() + image_part(shot)。
     _cursor_anchor 用 GetCursorPos / scale 与 GetForegroundWindow/GetWindowTextW，把鼠标 view 坐标和前台窗口标题附给模型。
  3. for step 1..max_steps：
     - chat_stream(working, LIVE_TOOL_SCHEMAS, cancel_event=_interrupt, on_delta=…)。on_delta 的 content 增量立即更新 caption/assistant；tool_calls 增量在 api 里累加。
     - 本轮 assistant message 写入 working（content + reasoning_content + tool_calls）。
     - 无 tool_calls：_commit(working, final) → conversation=working，phase=idle，caption=回复，可能 TTS，return。
     - 有 tool_calls：逐个解析参数；
       - look_back → screen.look_back(seconds_ago 0..20)，result + image bytes。
       - sensitivity_reason 非空 → _ask_confirm → UI 确认事件 → 未允许则 result ok=False。
       - 否则 _signal_action（指针类动作发 action_seq，UI 叠准星）、caption=describe_tool、必要时取 before_action_image、automation.set() → ToolExecutor.execute → automation.clear()。
       - 若 _signal_action 返回 True（指针类动作），要 _interrupt.wait(0.16) 后再真正执行，让准星先出现。
     - 所有 tool 结果完成后：等 0.10 s（_interrupt.wait 可唤醒）→ latest → wait_for_newer(…1.1 s) → _check_interrupt。
       - before_action_image 与 new frame → diff_boxes → 若有变化 → _publish_change（change_seq+1）。
       - 最后一条 tool message 附带最新 view 截图并注明变化数量；若该 call 是 look_back，附带历史的 DVR JPEG。
       - 追加 tool messages；step++。
  4. step 上限：_commit(working,"先做到这里。你可以接着说。")。
- 在任意阶段 _interrupt.is_set() / _stop.is_set() → _check_interrupt → Interrupted → 丢弃 working；按 _takeover/_pending_text 设状态。新话留待下一轮；takeover 回 idle。
- 抛 DeepSeekAPIError / 其他 Exception：phase=error caption；working 丢弃，已提交 conversation 不变。
- 提交：prune_old_screenshots(keep_images=4) 后 self.conversation = working。
  未 commit 时已发到真实桌面的动作无法撤回；模型工作记忆不保留半截 tool_calls 不闭合的消息。
- 消息结构与 Chat Completions 一致：assistant 带 tool_calls → 每个 tool_call 对应 tool 消息。

### 流式客户端（api.chat_stream）

- POST /chat/completions，payload 含 stream:true、tools+tool_choice auto；headers Accept: text/event-stream。
- 逐行解析 data: {json}；[DONE] 结束；choice.delta 的 content/reasoning_content 拼接，tool_calls 用 index 累加 function.name/arguments 分片（id/type 也补）。on_delta(delta) 被调用。
- 每读到一行先检查 cancel_event → 抛 CancelledError。当前实现不是绝对即时的 socket 强制关闭，而是“读完一帧 SSE 就停”。
- HTTPError → DeepSeekAPIError(status)。chat 有 429/5xx 的 3 次重试（cancel 可打断）；chat_stream 目前不重试。

### look_back

- schema 名 look_back，参数 seconds_ago (number 0–20)。
- 结果 {"ok":true,"seconds_ago":actual_age,"frame_id":…,"note":"这是本地屏幕 DVR 回放，不是最新屏幕。"} + 历史 JPEG。
- 仅当有 history 才 ok；空则 error。纯本地只读，绕过 ToolExecutor 与 sensitivity。

### 确认

_ask_confirm(reason)：新建 ConfirmationNeeded(event,decision)；_confirm_seq+1、id="confirm-N"、phase="confirming"、caption=想确认；wait(0.2) 循环只看 interrupt/stop；UI 发 resolve_confirm 或新话自动拒绝 → 返回 decision。

### 灵敏度

tools.sensitivity_reason：目前只在 computer action=="type" 的 text 上做正则搜索（删除/支付/发送/提交/格式化/卸载/关机/付款/转账/购买/…）。是启发式，不是权限控制；设置可关（confirm_sensitive）。

## 7. 变化检测 changedetect.diff_boxes

- before/after 同尺寸；convert L 再 4×下采样（约 360×225）。
- ImageChops.difference → bytes → threshold 24 → 8-neighbor BFS 连通域，面积 ≥5。
- 按面积降序，在 ±6 格内重叠就合并；最多 5 个框；转回原 1440 坐标并扩 1 格，clip。
- 空 diff → []；尺寸不同 → []。UI 最多显示 5 个，1.75 s 淡出。

## 8. 物理接管与热键

- takeover.InputTakeover：独立线程 SetWindowsHookExW(WH_KEYBOARD_LL=13 / WH_MOUSE_LL=14)，GetMessageW 循环。
  - 只在 active（LiveSession 整轮 begin_turn..end_turn）且 automation 未设置时触发。
  - 键盘：WM_KEYDOWN / WM_SYSKEYDOWN 且 flags & LLKHF_INJECTED == 0 → on_takeover。
  - 鼠标：按键/WHEEL/XBUTTON 且 LLMHF_INJECTED == 0 → on_takeover。没有用鼠标移动。
  - _fired 在每次 begin_turn 清零。
  - automation 在每次 ToolExecutor 调用周围 set，SendInput 的点击/输入不会打断。
  - 若 hook 装不上，日志记载；HUD Stop 仍可用。
- hotkey.GlobalHotkey 是 Ctrl+Alt+Space（MOD_CONTROL|MOD_ALT|MOD_NOREPEAT，VK_SPACE=0x20）。回调 _on_hotkey：若 session.snapshot.busy → request_takeover()，随后发 {"t":"hotkey"}。UI 收到 hotkey 切换 input.IsVisible → InputWindow。
- Stop 按钮 -> {"t":"takeover"} → session.request_takeover。

## 9. WPF 渲染层

源码在 native/，用内置 C# 4.8 csc 编译（不下载）：
- Theme.cs：颜色、用 Material 路径画 mic/keyboard/stop/menu/send/close 的 Vector Viewbox 图标、圆角 ControlTemplate；当前 HUD/overlay 不使用渐变、阴影或光晕。
- Win32.cs：DPI awareness，GWL_EXSTYLE、SetWindowDisplayAffinity、SetWindowPos。
- 配色：**Windows 11 Fluent dark tokens**——base #202020、控件 #2D2D2D、边线 #3D3D3D、文字 #FFFFFF/#C5C5C5；Accent 从 HKCU\Software\Microsoft\Windows\DWM\AccentColor 读（ABGR→RGB，本机 #617884），用于状态条、角标中心点、主按钮/选择/开关。字体 Segoe UI Variable Text / Display，中文回退 Microsoft YaHei UI。圆角：面板/窗口 8、按钮与字段 4。无 Mica/Acrylic API，未使用渐变/光晕/投影。
- HudWindow.cs：620×136 DIP，top center，Top=8。
  - 空闲：54×2 短细线 + 6×6 系统 Accent 小方块；无标题、无面板。周围有 130×30 DIP 的透明热区（background alpha=1；layered 窗口必须非零 alpha 才会命中），左键点击直接 settings_request。实机已验证。
  - panel 600×82 Top=31，圆角10、1px 边线、实色 #F2131210（不是玻璃），无任何 Effect。Opacity 0→1（容差 0.004），Translate -7→0。
  - 左：3px 系统 Accent 状态竖条（高度随 voice level 16→34）；x=32 的 12.2px ADLP-LFCC wordmark + 9.6px 状态文字；x=144 divider；x=156 的 285px caption 14.2px。右侧四枚 28×28 透明按钮（left 462/494/526/558，y=27，扁平 hover 8% 白）；stop 仅 busy 时可见。
  - 33 ms DispatcherTimer：只做微弱 alpha 呼吸、状态竖条高度、toast 时长；无 scale/旋转/blur。
  - Busy 或 activeUntil（idle 后 8s、error/takeover 后 12s、voice_level>0.06 后 1.1s、toast 3.5s）才展开；不可见时 panel.IsHitTestVisible=false；状态文字统一暖灰，不用彩色状态字。
- OverlayWindow.cs：全屏，AllowsTransparency，WS_EX_TRANSPARENT|NOACTIVATE|TOOLWINDOW，IsHitTestVisible=false，WDA。
  - ShowAction：扁平四角标（40×40 选择框，8 条 1.4px 短线）+ 中心 4×4 系统 Accent 点 + 8% 平面填充。没有渐变、光晕、圆环、射线、十字刻度、标签、缩放动画。0.10s 淡入，0.72s 后淡出，共 1.25s。
  - ShowChange：归一化框转 1.1px 白色细边、4px 小圆角、约 4% 白色填充的 Border；无 glow，无标签。最多 5 个，1.5s 淡出。
- InputWindow.cs：640×68 DIP，Top=163；圆角 10，无阴影实色面板；TextBox + placeholder + 发送按钮；Enter 提交、Esc 隐藏；ShowInput() Show/Activate/Focus 并把 CaretIndex 放末尾；提交后清空。
- SettingsWindow.cs：600×640 DIP，无边框、圆角 8 的扁平实色面板；API Key PasswordBox、Base URL、ChoiceGroup（Flash·快/V4 Pro·强）、思考强度（关闭/轻/高/极致）、步数、3 个 ToggleSwitch、状态行、测试连接/保存设置/退出/新会话、关闭×。ShowSettings 从 settings_data 预填；Test→test_connection；Save→save_settings；OnSaved 700ms 后隐藏；Esc 隐藏；标题区域可拖。
- ConfirmWindow.cs：480×300 DIP，圆角 8 扁平实色面板；Esc=拒绝；允许→confirm allow:true，拒绝→false；ShowConfirm(id,reason) / Clear()。
- 每个窗口 SourceInitialized/Loaded 尝试 SetWindowDisplayAffinity(0x11)。HUD/overlay 用 NOACTIVATE；设置/确认/输入用常规 Show+Activate 获取焦点。
- 自检与预览：Preview.cs 用 RenderTargetBitmap 离屏渲染；AuroraLayer.exe --selftest 不调用 Show，只实例化所有窗口、调 ApplyState/ShowAction/ShowChange，再退出打印 SELFTEST OK。不验证实际像素/焦点/WDA。

### 窗口与输入注意

- HUD background=null、AllowsTransparency=true；Opacity=0 时 panel.IsHitTestVisible=false。窗口仍是 Topmost 的 620×136，空区域 null background 的 WM_NCHITTEST 行为需实机验证。
- 覆盖层 WS_EX_TRANSPARENT 与 IsHitTestVisible=false 双保险。
- 文本用 Microsoft YaHei UI / Segoe UI Variable；DPI awareness 由 C# Main 开启（per-monitor v2），200% 下 SystemParameters.PrimaryScreenWidth = 1440。
- 没有 tray / 多屏 / 窗口拖动 HUD；退出走设置窗口。

## 10. JSON 行协议

Python → UI：

| t | 载荷 |
| --- | --- |
| state | phase, caption, heard, busy, has_key, voice_enabled, mic_status, mic_muted, voice_speaking, voice_level, frames, changes, history_seconds |
| action | seq, kind, nx, ny, label |
| change | seq, boxes:[{nx,ny,nw,nh}] |
| confirm | id, reason |
| confirm_clear | — |
| settings_data | config {api_key,key_source,base_url,model,reasoning_effort,max_steps,confirm_sensitive,voice_enabled,tts_enabled,models,efforts} |
| test_result | ok, text |
| settings_saved | — |
| settings_error | text |
| toast | text |
| hotkey | — |
| quit | — |

UI → Python：

| t | 载荷 |
| --- | --- |
| ready | — |
| submit_text | text |
| takeover | — |
| toggle_voice | — |
| settings_request | — |
| test_connection | config |
| save_settings | config |
| confirm | id, allow |
| clear_conversation | — |
| quit | — |

JSON 由 C# JavaScriptSerializer / Python json.dumps(ensure_ascii=False,separators)。每行一个对象。state 仅在变化时发；pump 75ms；说话时约 10–15Hz 有更新。api_key 只出现在 settings_data / save_settings / test_connection 的 config 中，未写日志。

## 11. 配置

config.AppConfig / %APPDATA%\ADLP-LFCC\config.json：
api_key, base_url(default https://api.deepseek.com), model(default deepseek-flash), reasoning_effort(default low), max_steps(default 24,1..60), confirm_sensitive(default true), auto_screen(遗留字段，未在 UI 用), voice_enabled(default true), tts_enabled(default false)。

有效 key：环境变量 DEEPSEEK_API_KEY / ADLP_LFCC_API_KEY > 本地 api_key。
测试连接：DeepSeekClient.test_connection() 先 GET /models；404/405 时 tiny chat。设置窗口 test/save 都走后台线程并把结果回送 UI。

## 12. 已知风险 / 待实机确认

1. WPF 窗口在 200% DPI 下的实际 DIP 尺寸、Topmost z-order、是否抢占焦点。
2. SetWindowDisplayAffinity 是否真的让 ImageGrab 看不到 HUD/overlay；以及 ready 时是否已生效。
3. 透明 WPF 窗口空区域的点击是否穿透（特别 HUD 620×136）。
4. 覆盖层 WS_EX_TRANSPARENT 是否点击穿透；ShowAction 的归一坐标是否与光标/实际点击吻合。
5. 语音 VAD 阈值是否适合本机麦克风；ASR 真实延迟/费用。
6. 物理 LowLevel hook 能否收到真实键盘鼠标事件并只抑制自己的注入。
7. WPF DispatcherTimer 的帧率/CPU 占用与拖影性能。
8. run 后 config.json 旧字段（无 voice_enabled）是否用默认值读取。
9. 真实 DeepSeek streaming 的 chunk 形态/延迟/超时；chat_stream 无重试。
10. 实机已验证位置/尺寸（HUD 物理 1240×272）与指针坐标；因 WDA 挡住截屏，实机 HUD 实际观感仍以 --preview 离屏渲染为准。

在实机验收前，本文件任何“效果”均只能视为设计意图与离线构造验证，不是已完成体验的证词。

## 24. 连续画面与边说边做（2026-12-25 晚）

- ScreenStream.recent_frames(seconds=1.5, max_frames=6) 从 4fps 的 JPEG DVR 里取出最近 6 帧；build_video_sheet() 做 3×2 的 1448×604 contact sheet：左上→右下从旧到新，每格标 `-1.25s … now`，最新格有白框。
- LiveSession._video_sheet_parts() 在初始 user 消息和每个 tool 结果的“最新屏幕”后都附上这张帧带 + `[连续帧带：…]` 说明，并保留更多旧图（keep_images=6）。保留完整 1440×900 最新截图作细节来源。这是 DeepSeek Chat（图片输入、非视频 token）下的连续时间窗近似，不是 30fps 视频流。
- VoiceListener（audio.py）在 speech_ms>=450 后每 650ms 通过 on_partial 传当前累积的 WAV；末尾仍以 on_utterance 传完整 WAV。LiveRuntime._on_voice_partial → LiveSession.submit_audio(partial=True)。
- LiveSession._audio_serial 单调递增；_asr_loop 在转写前后丢弃 serial 小于当前值的旧 partial；每个不同的 partial 文本调用 submit_text（会中断旧工作副本），最终句与最后 partial 相同则不重复打断。这样在用户还没说完时模型已开始第一动作。实际仍是请求式 ASR，不是音频 token 流。
