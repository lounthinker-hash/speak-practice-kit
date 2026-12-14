# 从音频校对到自定义声线

[模型卡](../models/README.md) · [模型参数](../speak_kit/recipe.json) · [隐私约定](../SECURITY.md)

## 用合成语音复现实验

以下命令在仓库根目录、已激活的 Python 3.11 环境运行。`.private/` 下的输出默认被 Git 忽略。首次下载完成后训练和推理使用本地文件。预先准备至少约 5 GB 的模型空间，另给 Python、缓存和训练留出空间。

```powershell
python -m pip install -e ".[qwen,synthetic]"
python -m speak_kit models download qwen
python tools/synthetic_corpus.py
python -m speak_kit check .private/formant/manifest.jsonl
python -m speak_kit train .private/formant/manifest.jsonl --device cpu --out .private/trained
python -m speak_kit say --adapter .private/trained/adapter.safetensors --text "Please check the map before we leave." --out .private/test.wav --device cpu
```

如果已下载底座，第二行可用 `models verify qwen`。在本次 CPU 复现中，设置 `OMP_NUM_THREADS=6` 和 `MKL_NUM_THREADS=6`，两次训练均选中第 12 步，适配器 SHA-256 相同。精确字节复现受机器和库版本影响。命令拒绝覆盖已有训练目录，第二次运行请指定新的 `--out`。

## 使用自己的录音

只导入本人或获得明确授权的单一说话人音频。通过录音设备或平台允许的导出功能保存到自己的目录，不要保存账户响应、网页缓存或带签名的远程音频地址。下面假定两次独立录音分别命名为 `reel-one.wav` 和 `reel-two.wav`，放在 `.private/source/`。

### 1. 生成独立转写

```powershell
python -m pip install -e ".[hub,review]"
python -m speak_kit models download whisper
python -m speak_kit models download vosk
python -m speak_kit review .private/source/reel-one.wav --vosk .private/vosk --out .private/source/reel-one.json
python -m speak_kit review .private/source/reel-two.wav --vosk .private/vosk --out .private/source/reel-two.json
python tools/draft_cuts.py --train .private/source/reel-one.wav --valid .private/source/reel-two.wav --out .private/source/cuts.tsv
```

Whisper 输出带逐词时间的分段，Vosk 在同一个 JSON 内保留独立全文。删除 `--vosk .private/vosk` 即可仅运行 Whisper。需要检查某个已知句子的词错误率，可再传 `--expected "要比较的英文"`。目标文本只在解码后用于比较。

### 2. 校订和切分

参照 [cuts.tsv 示例](../examples/cuts.tsv)，用制表符分隔。`audio` 相对表格目录，`start` 和 `end` 单位为秒。每条原始录音使用固定的匿名 `source`，一个源文件只能放在一个集合内。

逐句回听。修正人名、数字、停顿和转写偏差，保留实际说出的内容。删除背景音乐、合成提示音、他人声音、重叠说话和不确定片段。调整边界，保留开头辅音和尾音。自动时间戳需要人工检查。用独立录制的验证集检查泛化，避免相同原声切片同时出现在两组。

```powershell
python -m speak_kit prepare .private/source/cuts.tsv --out .private/clips
python -m speak_kit check .private/clips/manifest.jsonl
```

切片转换为 24 kHz 单声道 PCM16。检查器拒绝跨集合的同源标识、完全相同的波形、重复编号、越界路径、明显静音、截断音频和时长不在 0.4–30 秒的切片。它不能识别被改名、变速或重编码后的所有重复片段。

### 3. 训练和比较

```powershell
python -m speak_kit train .private/clips/manifest.jsonl --out .private/personal --epochs 3 --batch 2 --device cpu
python -m speak_kit say --adapter .private/personal/baseline.safetensors --text "A quiet street is a good place to start." --out .private/before.wav
python -m speak_kit say --adapter .private/personal/adapter.safetensors --text "A quiet street is a good place to start." --out .private/after.wav
```

训练前先从训练集提取说话人向量均值。冻结底座，仅在最后四层的查询与值投影上加入秩为 4 的分支，并更新说话人向量。训练使用 AdamW、梯度范数裁剪和验证集选点。`loss.json` 记录评估历史，`metrics.json` 记录训练前后分项损失。`baseline.safetensors` 含初始说话人向量，同样属于私人文件。

同一文本、同一采样种子下回听前后两条 WAV。检查错词、漏词、停顿和音色。可在独立环境安装 `python -m pip install -e ".[similarity]"`，然后用 `python -m speak_kit compare .private/before.wav .private/after.wav` 得到相似度。保留几条训练之外的句子用于盲听，单一分数无法替代回听。

### 4. 参考语音与批量生成

`--reference` 接受本人或已获授权的本地音频。搭配 UTF-8 对应原文 `--transcript` 启用上下文提示（ICL）。可以单用参考音频，也可以加 `--adapter` 覆盖提示里的说话人向量。参考片段请选训练集内干净、自然的一句。

```powershell
python -m speak_kit say --adapter .private/personal/adapter.safetensors --reference .private/ref.wav --transcript .private/ref.txt --text "Do we have time for a walk?" --out .private/with-reference.wav
python -m speak_kit batch examples/lesson.json --adapter .private/personal/adapter.safetensors --reference .private/ref.wav --transcript .private/ref.txt --batch 2
```

用同样参数将 `batch examples/lesson.json` 改成 `serve` 即可在 Windows 启动面板服务。切勿把语料、参考音频、推理输出、适配器或模型缓存放进公开仓库。
