# 口语练习悬浮面板

[回到首页](../README.md) · [平台实截图解](../docs/cases.md) · [脚本源码](practice-runner.js) · [排障](../docs/troubleshooting.md)

![城市出行演示面板](../docs/panel.svg)

## 先离线试用

下载并解压 `speak-practice-panel.zip` 或打开源码中的 `browser` 目录。双击 `preview.html`，点击右下角的「只查进度」「开始或继续」「暂停」和「收起」。演示使用与正式面板相同的控件、独立的五步模拟状态和禁止联网的页面策略。刷新即重置，不会触碰练习账户。

## 两种加载方式

**扩展方式**适合日常使用。

1. 打开 `edge://extensions` 或 `chrome://extensions`，启用开发人员模式。
2. 点击「加载解压缩的扩展」，选择直接包含 `manifest.json` 的目录。源码版选 `browser/`，发行版选解压后的面板目录。[Edge 官方操作说明](https://learn.microsoft.com/en-us/microsoft-edge/extensions/getting-started/extension-sideloading)
3. 在 [51 汇说](https://speak.51learning.com.cn/practice) 自行登录，选一个练习分类，进入带有 `parentId` 的练习列表页。点击工具栏中的扩展图标。插件仅在点击时使用 [activeTab](https://developer.chrome.com/docs/extensions/develop/concepts/activeTab) 与 [scripting](https://developer.chrome.com/docs/extensions/reference/api/scripting) 权限，未申请常驻全站访问。
4. 在普通的其他网页点击图标会打开离线演示。浏览器内置受限页面可能禁止扩展执行。

**单文件方式**适合调试。在 Edge 开发人员工具的「源代码 → 代码片段」创建片段，阅读并粘贴本仓库的 [practice-runner.js](practice-runner.js)，在目标练习页运行。刷新后需要重新加载。不要执行来历不明的控制台片段。扩展与脚本任选其一。

## 面板操作

| 操作 | 行为 |
| --- | --- |
| 只查进度 | 在当前登录会话内读取本分类列表。结果中会区分已保存的录音和已提交的环节。不会连接语音服务、开始录音或打开新题 |
| 开始或继续 | 先说明合成语音的使用方式并等待确认。默认选本分类第一项未完成练习。已有完整存档的句子会跳过 |
| 按提问匹配已准备的 AI 对话录音 | 仅匹配本轮提问和本地配置的短语。没有匹配或未配置计划时，会显示回复输入框。可以关闭匹配，改为逐轮确认 |
| 暂停 | 收尾正在播放的一句，停止后续步骤并恢复原有网页录音方法。再次开始前重新读取服务器进度 |
| 收起 | 折叠面板，不停止任务。点击「展开练习」恢复 |

**在评测或课堂中使用前，先确认允许合成音频和自动录入。** 选择开始并确认后，程序会通过网页的录音和提交按钮保存结果，可能改变账户上的真实进度。仅需查看或演示时，请使用「只查进度」或离线页。

## 连接本地声音

1. 在 Windows 安装并确认 [VB-CABLE](https://vb-audio.com/Cable/) 工作正常。`CABLE Input` 是播放器写入的输出端，`CABLE Output` 是网页读取的输入端。无需改系统默认麦克风或扬声器。
2. 按[首页](../README.md#合成第一句英语)准备好模型和一个 WAV。运行 `python -m speak_kit devices` 核对播放设备。仅在本机查看设备列表。
3. 打开 [mic-check.html](mic-check.html)。在浏览器站点设置里允许此测试页使用麦克风，确保设备名称可见。点击「开始本地收音」后，在终端执行下面第一行命令。停止后回听，确认句首和句尾完整。测试页只接受唯一匹配的虚拟输入，不会自动回退到物理麦克风。
4. 退出自检，在终端运行第二行命令，保持窗口打开。

```powershell
python -m speak_kit play .private/first.wav
python -m speak_kit serve --adapter .private/demo/adapter.safetensors --device cpu
```

5. 允许目标网站访问虚拟麦克风，在面板点击「开始或继续」。当网页请求连接本机时，核对站点后按需允许。只使用终端显示的本次配对码。不要输入网站密码、Cookie 或访问令牌。
6. 如果网站要求真人录音，请停在此处，使用本地 WAV 自学。若已获许可，核对本轮题目、对话角色及网页的保存提示。关闭服务用 `Ctrl+C`，重启后请重新配对。

## 给对话配置回答

没有内置答题库。发生未匹配提问时，面板显示当前任务、角色与提问。可以手填合适的英文，点击「生成并录入这一轮」，对话完成后使用网页的「结束对话」。新提问到达后，旧草稿不会被自动发送。

如需批量准备自己写好的回答，可在已加载面板的页面控制台调用下列接口。`7` 是虚构练习编号，须换成当前练习编号。`contains` 是大小写不敏感的字面短语列表，每一项至少三个字符。同一计划项只在匹配到时录入一次。列表耗尽后会请求网页结束对话，计划应覆盖全部预期轮次。

```js
window.speakPracticeKit.addPlan(7, [
  { contains: ["where would you go"], text: "I would visit the museum." },
  { contains: ["get there"], text: "I would take the train." }
])
```

`window.speakPracticeKit.check()` 只读查询。`window.speakPracticeKit.start([7])` 启动指定列表并弹出确认，可传入多个已获准练习的编号。`pause()`、`show()` 和 `snapshot()` 也可通过同一对象调用。刷新会清空内存中的计划，已使用的匹配编号保留在当前标签页会话中。改变回答内容时请使用独立的工作目录，避免沿用旧键。

## 首页 AI 学伴

在 [首页](https://speak.51learning.com.cn/home) 的话题页打开扩展。用户选择话题、查看实际问题，填入英文并点击「准备本轮语音」。等提示就绪后，在网页点录音，再点「网页已开始录音，播放」。待播放完成，在网页结束录音并核对保存状态。逐轮重复。页面换路由后需重新加载面板。

## 兼容性

面板依赖特定站点当前的题目结构、中文控件名称和录音状态。站点升级、权限变化或网络超时都可能使功能暂停。先核实服务器存档，再决定是否继续。平台分数可能异步产生。项目没有更改时长、伪造成绩或绕过登录的接口。
