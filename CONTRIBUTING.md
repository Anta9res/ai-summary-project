# 贡献指南

感谢你改进 AI Summary Project。项目的核心目标是可靠地把大学课程课件转换为结构化复习笔记；知识库、QA 和思维导图仍属于 Experimental 扩展。

## 开始之前

1. 先搜索现有 Issue，避免重复报告。
2. Bug 请提供最小复现、预期行为、实际行为和脱敏日志。
3. 不要上传课程课件、API key、访问令牌或包含个人信息的输出。
4. 大型重构先开 Issue 讨论；根 `python cli.py` 和现有输出/缓存格式需要保留兼容期。

## 本地验证

```powershell
# 开发与全部可选依赖
pip install -e ".[dev,all]"

# 默认离线测试；不会调用真实模型、PaddleOCR 或知识图谱 API
D:\anaconda3\python.exe -m pytest tests/ -q

# 从干净 checkout/worktree 构建 wheel，避免历史 build/lib 污染
D:\anaconda3\python.exe -m build --wheel

# Markdown 本地链接
D:\anaconda3\python.exe scripts/check_markdown_links.py
```

安装依赖会修改本地环境，请自行确认使用正确的虚拟环境。提交前还应运行 `git diff --check`。

## Pull Request

- 一个 PR 聚焦一个问题，说明用户影响和验证证据。
- 行为修复应先补失败测试，再提交实现。
- 外部服务测试必须标记为 `external`，默认测试必须完全离线。
- 不提交 `config.yaml`、`.env`、课程文件、运行日志、知识库或生成产物。
- 若改变公共行为、配置或兼容边界，请同步 README、ADR 或相关指南。

维护者会根据可靠性、隐私、兼容性和维护成本评审变更。
