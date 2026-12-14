<p align="center"><img alt="Speak Practice Kit，城市出行虚构练习的浏览器悬浮面板" src="docs/panel.svg" width="100%"></p>

# Speak Practice Kit

[English](docs/EN.md) · [平台实截图解](docs/cases.md) · [安装面板](browser/README.md) · [模型与实测](models/README.md) · [从录音到微调](docs/training.md) · [工作原理](docs/architecture.md) · [隐私](SECURITY.md)

把一段英文变成可以回听、校对、分句练习的语音。既能在本地批量生成 WAV，也能在 Windows 上通过虚拟声卡，把音频送进允许合成语音的浏览器练习环境。

**先试面板。** 下载源码或从 [Releases](../../releases) 获取 `speak-practice-panel.zip`。解压后打开 [`browser/preview.html`](browser/preview.html)。点击「只查进度」，开始后随时暂停，再点「开始或继续」。五步演示只使用虚构数据，无需登录、模型、麦克风或网络。

| 你想做什么 | 从这里开始 | 需要什么 |
| --- | --- | --- |
| 看悬浮面板怎样工作 | [离线演示与安装](browser/README.md) | Edge 或 Chrome |
| 合成第一句英语 | [下载合成示例权重](#合成第一句英语) | Python 3.11、Qwen Base、示例适配器 |
| 校对录音并训练本地声线 | [语料与训练手册](docs/training.md) | 获授权的录音、逐句文本 |
| 验证麦克风和录入流程 | [设备自检与配对](browser/README.md#连接本地声音) | Windows、VB-CABLE、支持的网页 |
| 修改脚本并验证 | [贡献指南](CONTRIBUTING.md) | Python 3.11+ 和 Node.js 22+ |

## 合成第一句英语

在项目根目录执行。建议使用 Python 3.11 的独立环境。以下为 PowerShell，macOS 或 Linux 用 `source .venv/bin/activate` 激活。CPU 模式可直接运行，有支持 BF16 的 NVIDIA 显卡时可按 [PyTorch 安装指南](https://pytorch.org/get-started/locally/) 先安装匹配的 torch 和 torchaudio，再把 `--device cpu` 改成 `--device cuda:0`。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[qwen]"
python -m speak_kit doctor
python -m speak_kit models download qwen
```

模型下载约 4.54 GB。工具从 [Qwen 官方仓库](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base) 获取指定版本的底座和内置分词器，逐文件比对 SHA-256。下载完成后可离线推理。

从本仓库 [Releases](../../releases) 下载 `speak-kit-synthetic-v0.1.0.zip`，把压缩包放在项目根目录。它包含用 eSpeak NG 合成语音训练的 457 KiB 适配器、试听样例、模型说明与许可。

```powershell
Expand-Archive .\speak-kit-synthetic-v0.1.0.zip .private\demo
python tools/check_demo.py .private/demo
python -m speak_kit say --adapter .private/demo/adapter.safetensors --text "Please check the map before we leave." --out .private/first.wav --device cpu
```

打开 `.private/first.wav` 回听。希望从头复现实验时，按[合成语料配方](docs/training.md#用合成语音复现实验)生成全部 10 条样本。个人录音、说话人向量、私人适配器、网站登录数据和真实题库均不随项目提供。

## 一次准备一套练习

[示例课件](examples/lesson.json)是一段雨天出行对话，包含两句情景故事、三个词句和两个对话回答。第一条命令只检查文本结构。第二条命令生成 7 份 24 kHz 单声道音频。

```powershell
python -m speak_kit plan examples/lesson.json
python -m speak_kit batch examples/lesson.json --adapter .private/demo/adapter.safetensors --device cpu
```

同一声线和配方下，已经完成的音频会复用。对话新回复可以优先排队，长度相近的句子最多四条一起生成。显存紧张时用 `--batch 1`。本地队列和提示词保存在 `.private/queue`。

## 浏览器悬浮面板

<p align="center"><img src="docs/images/floating-panel.png" width="490" alt="面试求职口语练习悬浮面板，已暂停"></p>

从「职业发展」选择「面试求职」，进入列表后再打开面板。[查看完整操作案例与平台截图](docs/cases.md)。

在 Edge 或 Chrome 加载 `browser/` 目录，按扩展图标显示面板。默认暂停。练习列表的「只查进度」只查一次当前分类，无需打开每张卡片。开始录入时使用浏览器当前登录状态，按网页保存结果决定续做位置。主页 AI 学伴使用逐轮确认的模式。

- **录音前**核对题目和虚拟输入。设备不明确、题目发生变化或保存失败时，面板暂停。
- **对话中**按本轮实际提问匹配本地计划。没有匹配时显示任务和提问，等待填写英文回复。
- **暂停时**让已开始的音频正常播放完，随后恢复网页原有的收音方法。「收起」只折叠界面。
- **完成后**区分已存录音、已交环节、整项完成和已出分。评分由平台提供。

详见[面板操作手册](browser/README.md)。仅用于获准使用合成语音的个人练习、演示和测试。请勿将合成录音冒充本人现场表现，或用于要求独立真人答题的考核。

## 模型与工程参考

| 项目 | 本项目采用的做法 |
| --- | --- |
| [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) | 使用 Base 模型、可复用的参考提示和批量推理，另实现秩为 4 的轻量微调 |
| [CosyVoice](https://github.com/FunAudioLLM/CosyVoice) | 分开说明模型获取、推理、训练和服务部署，让各阶段可独立运行 |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | CPU INT8 转写、逐词时间戳，记录运行条件和可复核的结果 |
| [Whisper](https://github.com/openai/whisper) · [Vosk](https://alphacephei.com/vosk/models) | 独立解码并保留差异，方便回听原句 |
| [Resemblyzer](https://github.com/resemble-ai/Resemblyzer) · [eSpeak NG](https://github.com/espeak-ng/espeak-ng) | 可选的声线相似度比较，以及独立合成的示例语料 |

代码采用 [MIT](LICENSE)。示例适配器采用 [Apache-2.0](models/LICENSE-APACHE-2.0)，各上游模型、依赖和虚拟声卡沿用各自许可。项目为独立社区实现。遇到问题请先查看[排障指南](docs/troubleshooting.md)，提交反馈前请读[隐私说明](SECURITY.md)。
