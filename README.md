<p align="center"><img alt="Speak Practice Kit，城市出行虚构练习的浏览器悬浮面板" src="docs/panel.svg" width="100%"></p>

# Speak Practice Kit

[English](README.en.md) · [**在线体验面板演示**](https://lounthinker-hash.github.io/speak-practice-kit/browser/preview.html) · [平台实截图解](docs/cases.md) · [安装面板](browser/README.md) · [模型与实测](models/README.md) · [从录音到微调](docs/training.md) · [工作原理](docs/architecture.md) · [隐私](SECURITY.md)

> 把一段英文在本地生成可回听、能用 Whisper/Vosk 校对、分句排队的练习语音；配合 Edge / Chrome 悬浮面板与 Windows 虚拟声卡，也能将音频送入允许使用合成语音的浏览器练习页。

`457 KiB 秩 4 轻量适配器` · `全程可离线推理与转写` · `代码 MIT / 示例适配器 Apache-2.0`

---

## 两条上手路径

| 路径 | 适合谁 | 需要准备什么 | 从哪里开始 |
| --- | --- | --- | --- |
| **A. 30 秒看悬浮面板（零配置）** | 先看交互与状态机逻辑 | 浏览器（无需登录、模型、麦克风或网络） | 打开 [**在线体验面板演示**](https://lounthinker-hash.github.io/speak-practice-kit/browser/preview.html)，或从 [Releases](../../releases) 下载 `speak-practice-panel.zip` 解压打开 [`browser/preview.html`](browser/preview.html) |
| **B. 跑通本地 TTS 合成与校对** | 想在本地合成英语、微调声线或测试音频 | Python 3.11+、Qwen3-TTS Base（约 4.54 GB）、示例适配器 | 按下方[合成第一句英语](#合成第一句英语)执行 |

> **面板五步离线预览怎么玩**：打开页面后点「只查进度」，开始后可随时暂停，再点「开始或继续」，全部使用虚构数据。需要查看音频输入与设备配对、自行修改脚本或完整训练说明，可阅读[面板与设备自检](browser/README.md#连接本地声音)、[语料与训练手册](docs/training.md)和[贡献指南](CONTRIBUTING.md)。

---

## 合成第一句英语

在项目根目录执行，建议使用 Python 3.11 独立环境。以下为 PowerShell 命令（macOS 或 Linux 用 `source .venv/bin/activate` 激活）。CPU 模式可直接运行；如有支持 BF16 的 NVIDIA 显卡，先按 [PyTorch 安装指南](https://pytorch.org/get-started/locally/) 安装匹配的 `torch` 与 `torchaudio`，再将 `--device cpu` 改为 `--device cuda:0`。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[qwen]"
python -m speak_kit doctor
python -m speak_kit models download qwen
```

底座模型下载约 4.54 GB，工具从 [Qwen 官方仓库](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base) 获取指定版本的底座与内置分词器并逐文件比对 SHA-256，下载完成后可完全离线推理。

接着从本仓库 [Releases](../../releases) 下载 `speak-kit-synthetic-v0.1.0.zip` 放到项目根目录（内含用 eSpeak NG 合成语料训练的 457 KiB 适配器、试听样例、模型说明与许可）：

```powershell
Expand-Archive .\speak-kit-synthetic-v0.1.0.zip .private\demo
python tools/check_demo.py .private/demo
python -m speak_kit say --adapter .private/demo/adapter.safetensors --text "Please check the map before we leave." --out .private/first.wav --device cpu
```

打开 `.private/first.wav` 即可回听。如需从零生成全部 10 条 eSpeak NG 合成样本复现实验，见[合成语料配方](docs/training.md#用合成语音复现实验)。**个人录音、说话人向量、私人适配器、网站登录数据和真实题库均不随项目提供。**

---

## 一次准备一套练习

[示例课件](examples/lesson.json)是一段雨天出行对话，包含两句情景故事、三个词句和两个对话回答。第一条命令只检查文本结构，第二条命令批量生成 7 份 24 kHz 单声道音频：

```powershell
python -m speak_kit plan examples/lesson.json
python -m speak_kit batch examples/lesson.json --adapter .private/demo/adapter.safetensors --device cpu
```

同一声线和配方下，已完成的音频会自动复用；对话新回复优先排队，长度相近的句子最多四条一起生成（显存紧张时加 `--batch 1`）。本地队列与提示词保存在 `.private/queue`。

---

## 浏览器悬浮面板与合规边界

<p align="center"><img src="docs/images/floating-panel.png" width="490" alt="面试求职口语练习悬浮面板，已暂停"></p>

从「职业发展」选择「面试求职」，进入列表后再打开面板（[查看完整操作案例与平台截图](docs/cases.md)）。

在 Edge 或 Chrome 加载 `browser/` 目录，点击扩展图标显示面板（默认暂停）。练习列表的「只查进度」只查一次当前分类，无需打开每张卡片；开始录入时沿用浏览器当前登录状态，按网页保存结果决定续做位置；主页 AI 学伴采用逐轮确认模式。

- **录音前**：核对题目与虚拟输入；设备不明确、题目变化或保存失败时面板自动暂停。
- **对话中**：按本轮实际提问匹配本地计划；无匹配时显示任务和提问，等待填写英文回复。
- **暂停时**：让已开始的音频正常播完，随后恢复网页原有收音方法；「收起」仅折叠界面。
- **完成后**：区分已存录音、已交环节、整项完成和已出分（评分由平台提供）。

详见[面板操作手册](browser/README.md)。**合规提示：** 本工具仅用于获准使用合成语音的个人练习、演示与测试，请勿将合成录音冒充本人现场表现，或用于要求独立真人答题的考核。

---

## 模型与工程参考

| 项目 | 本项目采用的做法 |
| --- | --- |
| [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) | 使用 Base 模型、可复用的参考提示和批量推理，另实现秩为 4 的轻量微调 |
| [CosyVoice](https://github.com/FunAudioLLM/CosyVoice) | 分开说明模型获取、推理、训练和服务部署，让各阶段可独立运行 |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | CPU INT8 转写、逐词时间戳，记录运行条件和可复核的结果 |
| [Whisper](https://github.com/openai/whisper) · [Vosk](https://alphacephei.com/vosk/models) | 独立解码并保留差异，方便回听原句 |
| [Resemblyzer](https://github.com/resemble-ai/Resemblyzer) · [eSpeak NG](https://github.com/espeak-ng/espeak-ng) | 可选的声线相似度比较，以及独立合成的示例语料 |

代码采用 [MIT](LICENSE) 许可，示例适配器采用 [Apache-2.0](models/LICENSE-APACHE-2.0) 许可，各上游模型、依赖和虚拟声卡沿用各自许可。本项目为独立社区实现；遇到问题请先查看[排障指南](docs/troubleshooting.md)，提交反馈前请阅读[隐私说明](SECURITY.md)。
