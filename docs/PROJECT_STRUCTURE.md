# 项目结构与运行数据边界

## 当前兼容结构

本版本优先修复可安装性，同时保留至少一个大版本的根入口兼容：

```text
AI-summary-project/
├── cli.py                       # python cli.py 兼容入口；也进入 wheel
├── qwen_client.py               # 模型边界；进入 wheel
├── config/                      # 配置与提示词
├── core/                        # 核心 PDF → 笔记 → 整合 Pipeline
├── extensions/                  # Experimental 扩展
├── utils/                       # 通用文件、日志和统计工具
├── scripts/                     # 不进入 wheel 的本地运维/PPT 工具
├── tests/                       # 不进入 wheel；offline/external 通过 marker 隔离
├── lib/                         # 历史已跟踪 PyVis vendor 资产；不再新增
└── docs/                        # 架构、审计和使用文档
```

`pyproject.toml` 是唯一依赖清单。`requirements.txt` 仅保留 `.[all]`，用于兼容原有安装命令。wheel 显式包含 `cli.py` 和 `qwen_client.py`，排除 `tests/` 与 `scripts/`。

## 运行数据

新运行建议使用以下边界：

```text
var/
├── output/                      # raw_texts、notes、聚合笔记、run_manifest
├── knowledge_bases/             # Experimental 知识库
└── logs/                        # 运行日志

courses/                         # 本地课件；不提交 Git
```

示例：

```powershell
D:\anaconda3\python.exe cli.py --input courses/网络 --output var/output/网络
```

为保持兼容，本版本不会自动移动或删除现有 `Finished/`、`raw_texts/`、`knowledge_bases/`、课程目录、PDF 旁缓存或其他本地数据。`.gitignore` 已覆盖新的通用目录；旧的课程名规则仅作为本地兼容保留。

## 已停止产生的仓库污染

- 默认 pytest 排除真实外部服务测试，测试输出使用临时目录。
- `tests/test_output/` 的新生成文件被忽略；已有被跟踪文件不在本轮自动删除或改写。
- PyVis 的普通和聚类 HTML 路径都使用内联静态资源，不再向仓库根目录写新的 `lib/`；现有已跟踪 `lib/` 是历史遗留，本轮不自动删除。
- `paddleocr` extra 只覆盖 Python 适配器依赖，外部 skill 仍由能力预检管理；`ppt` extra 服务于源码仓库内的 Windows 工具，不作为 wheel 入口发布。
- 构建产物、egg-info、缓存和运行清单均不进入 wheel。

## 下一大版本目标

最终目标仍是把可安装源码集中到 `src/ai_summary/`，并将测试明确拆成 `tests/unit/` 与 `tests/integration/`。由于现有脚本和用户代码直接导入 `core`、`config`、`utils`、`qwen_client`，本版本不进行一次性物理迁移；迁移时应提供弃用包装层、导入告警和一个完整大版本的兼容期。
