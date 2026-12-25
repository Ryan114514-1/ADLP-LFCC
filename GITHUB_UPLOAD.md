# 上传到 GitHub（ADLP-LFCC v2.0.0）

这个文件夹就是可直接上传的仓库快照：源码、WPF 层、文档、预览图、测试、图标、安装器源码都在。
真正的 API Key、config、日志、缓存和 1.3GB 的 models/voice 模型不在里面（.gitignore 已排除模型）。

## 网页上传

1. GitHub 右上角 New repository → 名称 `ADLP-LFCC`，Public，**不要**勾 Add README / .gitignore / license（我们都有）。
2. 在空仓库页面选择 **uploading an existing file**，把这个文件夹里的所有内容拖进去（不是把外层文件夹拖成子目录）。
   注意：浏览器网页上传有时不会上传 `.gitignore` / `.github` 这样的点文件；优先用下面的 Git 方式。
3. Commit message 可写 `ADLP-LFCC v2.0.0`，提交。

## Git 命令（推荐）

```powershell
cd "<这个文件夹所在位置>\ADLP-LFCC-GitHub"
git init -b main
git add .
git commit -m "ADLP-LFCC v2.0.0"
git remote add origin https://github.com/<你的用户名>/ADLP-LFCC.git
git push -u origin main
```

`git add .` 不会带上 models/voice 的 1.3GB 模型（.gitignore 只保留了一个 README 占位）。

## 发布 GitHub Release v2.0.0

1. 仓库右侧 Releases → Draft a new release → 新 tag `v2.0.0`。
2. 标题 `ADLP-LFCC v2.0.0`，正文直接粘贴 [RELEASE_NOTES.md](RELEASE_NOTES.md)。
3. 把 `release-assets\ADLP-LFCC-Setup-2.0.0.exe` 拖进附件（需要源码包时也可加 `release-assets\ADLP-LFCC-v2.0.0.zip`）。
4. Publish release。

## 仓库信息建议

- Description: `Voice-first Windows 11 desktop companion: continuous screen, DeepSeek Live Loop and WPF HUD.`
- Topics: `windows-11`, `wpf`, `desktop-agent`, `deepseek`, `rvc`, `voice-assistant`, `screen-capture`
- 建议不要删 `docs/preview/`：README 的预览图引用它。
- `installer/ADLP-LFCC.iss` 是 Inno Setup 7 的安装器源码；它的 Source 路径指向兄弟目录的 dist，本地重打包前请先按之前的 dist 结构准备。
- 仓库里不含语音模型与 DeepSeek Key；别人克隆后需按 `docs/VOICE_SETUP.md` 和 README 配置。
