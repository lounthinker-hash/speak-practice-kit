# 贡献指南

感谢改进语音质量、校对方式、浏览器兼容性与隐私保护。一次提交尽量只解决一类问题。修复缺陷时请给出不含真实账户数据的失败样例和回归测试。

## 本地检查

基础测试使用 Python 3.11 以上和 Node.js 22 以上，无需模型、驱动或登录账户。桥接测试只使用回环网络和模拟播放器。

```sh
python -m unittest discover -s tests
node --test tests/panel.test.cjs
python -m speak_kit plan examples/lesson.json
python tools/check_public.py
python tools/build_extension.py
```

最后一条命令生成 `dist/speak-practice-panel.zip`。目标已存在时请用 `--out` 换一个文件名。若要格式化 Python，安装 Ruff 后运行 `ruff check .` 和 `ruff format --check .`。

## 浏览器变更

1. 手动打开 `browser/preview.html`，确认初始暂停，查看进度时不会播放音频。
2. 依次测试开始、暂停、继续、收起和展开。重复加载不应出现两个面板。
3. 使用模拟页面验证网站请求不会把站点凭据带往本机服务。请勿在 CI 中登录真实账号、调用评分服务或上传任何录音。
4. 设备不可识别、对话不匹配、题目更新或保存未确认时，默认停止。不要用固定等待冒充保存确认。

## 模型变更

单独记录上游版本、校验值、运行设备类别、精度、训练和验证拆分以及局限。只使用合成示例做公开对照。若调整模型配方，请更新 `speak_kit/recipe.json`、模型卡和相应测试。

提交前执行 [隐私检查](SECURITY.md)，确认暂存文件、提交署名和所有附件都适合公开。不要提交个人录音或适配器。
