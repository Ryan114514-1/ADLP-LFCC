# 本地语音模型（RVC）

语音播报是可选的。模型文件约 1.3GB，因体积与授权原因**不随发布包 / Git 仓库分发**。

## 放置结构

```text
models/voice/
├─ baiz.pth                  # 自己的 RVC v2 48k/f0 权重
├─ baiz.index                # 可选：FAISS 索引（不使用时忽略）
├─ contentvec/
│  ├─ config.json
│  ├─ preprocessor_config.json
│  └─ model.safetensors       # ContentVec HuBERT，~377MB
└─ rmvpe/
   ├─ config.json
   └─ model.safetensors       # RMVPE F0，~362MB
```

`adlp_lfcc/rvc_voice.py` 顶部有四个默认路径常量（模型、索引、contentvec、rmvpe）。如果你的文件名不同，改这四个常量即可。

## 可选依赖

```powershell
pip install torch transformers safetensors librosa soundfile faiss-cpu
```

这些库只在语音播报开启时才导入；不装 / 加载失败时会用回 Windows SAPI 声音。

## 支持模型从哪来

- 你自备 RVC v2 48k / f0 的 `.pth`（含 config、weight）和同名 `.index`。
- ContentVec：Hugging Face `safe-models/ContentVec` 的 `config.json`, `preprocessor_config.json`, `model.safetensors`。
- RMVPE：Hugging Face `safe-models/RMVPE` 的 `config.json`, `model.safetensors`。

## 开启方式

设置窗口里的「语音播报回复」开关（`tts_enabled`）即全部入口。开启后会后台加载并 GPU warmup（约 15–24 秒）；
HUD 显示「语音预载中…」和进度条，期间不接收输入、不执行操作。完成后就能直接用 ADLP-LFCC 的音色说话。

## 预期效果与注意

- 源音：Windows SAPI（Huihui 中文）；随后本地 RVC 48k 音色转换 → 48k 播放。
- 预热后一句实测约 1.26 秒；长句按标点切块。
- 播报时临时静音麦克风，播完 180ms 后恢复，防止自听循环。
- 2GB 显存（MX550）可跑；CPU 回退可用但会慢很多。
- 模型授权归各自作者；请勿公开转发无授权的音色。
