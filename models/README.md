# 模型卡与复现记录

[回到首页](../README.md) · [训练方法](../docs/training.md) · [运行参数](../speak_kit/recipe.json) · [下载清单](../speak_kit/models.lock.json)

## 模型选型

| 组件 | 用途和选型理由 | 获取方式 |
| --- | --- | --- |
| [Qwen3-TTS-12Hz-1.7B-Base](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base) | 需要参考音频、可调说话人向量和底层注意力投影。Base 支持这些输入。训练器以这个尺寸和内部结构为准 | `python -m speak_kit models download qwen`，10 个文件合计 4,544,170,288 字节 |
| [Qwen3-TTS-Tokenizer-12Hz](https://huggingface.co/Qwen/Qwen3-TTS-Tokenizer-12Hz) | 将 24 kHz 波形变成多码本表示 | 使用上面仓库内的 `speech_tokenizer/`，无需单独下载 |
| [faster-whisper-large-v3-turbo](https://huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo) | 首次校对和逐词边界。用 CTranslate2、CPU INT8、beam size 5，关闭上文条件，不向模型提供目标句 | `python -m speak_kit models download whisper`，5 个文件合计 1,621,665,983 字节 |
| [Vosk small en-us 0.15](https://alphacephei.com/vosk/models) | 第二次独立解码。先重采样为 16 kHz 单声道，保留两套结果供人比较 | `python -m speak_kit models download vosk`，压缩包 41,205,931 字节 |
| [Resemblyzer 0.1.4](https://github.com/resemble-ai/Resemblyzer) | 本地比较两条获授权音频的嵌入余弦值。不可据此认定身份或发音质量 | 可选，`pretrained.pt` 由 Python 包提供 |
| [eSpeak NG](https://github.com/espeak-ng/espeak-ng) | 用标准 en-us 共振峰合成器生成整套可公开复现语料 | `espeakng-loader==0.2.4`，仅重建示例语料时需要 |

`models download` 会自动校验。已有模型可用 `python -m speak_kit models verify qwen --dir .private/qwen` 单独复核。上游版本与每个文件的字节数、SHA-256 均在 [models.lock.json](../speak_kit/models.lock.json) 中。Resemblyzer 参考权重 SHA-256 为 `39373b86598fa3da9fcddee6142382efe09777e8d37dc9c0561f41f0070f134e`。

## 合成适配器 v0.1.0

**预期用途**是检查安装、训练、合成和回听路径。这是偏机械的合成英语，样本量不足以评价真人声线保真度、口音或平台评分。训练数据来自 [10 条原创英文句子](../tools/synthetic_corpus.py)，全部用 eSpeak NG 合成。没有采集麦克风或真人声音。

| 配置 | 数值 |
| --- | --- |
| 训练与验证 | 不同文本、不同文件，8 条训练，2 条验证，同一个合成器 |
| 调整范围 | 冻结底座，训练一个 2,048 维说话人向量和第 24 至 27 层的 `q_proj`、`v_proj` 低秩分支 |
| 可训练参数 | 116,736 个。16 个秩 4 矩阵和一个说话人向量，均为 FP32 |
| 训练过程 | Python 3.11，PyTorch 2.11，CPU FP32，6 个计算线程，3 轮，批量 2，随机种子 123 |
| 检查点 | 每轮末或每 15 步评估，按验证总损失选择，本次选中第 12 步 |
| 文件 | `adapter.safetensors`，468,344 字节。校验值见 [demo.json](demo.json) |

### 验证结果

| 验证集指标 | 初始 | 第 12 步 |
| --- | ---: | ---: |
| 总损失 | 4.56358 | 3.91354 |
| 第一组码本交叉熵 | 2.98909 | 2.31934 |
| 其余 15 组码本交叉熵 | 5.24830 | 5.31400 |

总损失是第一组交叉熵加 0.3 倍其余码本交叉熵。后者略有上升。每条音频等间距采样最多 12 帧用于计算残差项。结果来自单次小规模实验，不能据此外推实际语音质量。

### 未参与训练的试听句

> Please check the map before we leave.

示例权重以说话人向量模式、种子 400 合成 1.76 秒的 24 kHz PCM16 音频。Whisper 逐词匹配。Vosk 输出 “please check them out before we leave”，7 个词中有 2 处替换。词错误率分别为 0 和 0.28571。只有一句样本，识别结果不能用于证明自然度。

`python tools/check_demo.py .private/demo` 检查原版下载文件。自己重新训练时，硬件、依赖版本、并行计算和采样均可能影响结果。请比较校对结果和损失变化，新训练文件无需与发行包逐字节相同。

## 许可和边界

仓库中的代码采用 [MIT](../LICENSE)。示例适配器按照 [Apache-2.0](LICENSE-APACHE-2.0) 发布，详见 [NOTICE](NOTICE)。上游底座和可选组件从各自项目获取。私人录音、声线权重和说话人嵌入可用于重建个人声音，应当留在受控的本地目录。
