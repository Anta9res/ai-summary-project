# 实验性知识库与思维导图指南

> 状态：**Experimental**。本目录下的知识库、检索问答和思维导图能力尚未达到核心笔记 Pipeline 的可靠性等级，接口和存储格式可能在后续版本调整。请勿把检索输出或“检索支持度”视为答案正确性证明。

## 能力边界

当前扩展包含三类相互关联但并不等价的能力：

1. **知识库构建**：将生成的 `*_笔记.md` 交给 LightRAG，提取实体、关系和向量索引。
2. **检索问答**：通过 Function Calling 查询知识库。结果报告的是检索证据对答案的支持情况，不是事实正确率或考试命中率。
3. **笔记目录思维导图**：读取笔记文件名和二级标题，生成 Mermaid、Markmap 或 HTML。它当前**不读取知识图谱实体和关系**，因此不是知识图谱可视化。

知识库使用两条独立、显式的外部路由：`knowledge_graph.llm` 和 `knowledge_graph.embedding`。它们不会借用核心 `model` 路由、`OPENCODE_API_KEY`、`DASHSCOPE_API_KEY` 或 `API_KEY`，也不会跨 provider 回退。必须分别通过配置字段或 `KG_LLM_API_KEY`、`KG_EMBEDDING_API_KEY` 提供密钥。知识库命令中的 `--provider`、`--model`、`--endpoint` 只覆盖知识库 LLM，不改变 Embedding 路由。

## 快速开始

先用核心 Pipeline 生成笔记，再构建知识库：

```powershell
D:\anaconda3\python.exe cli.py --build-kg --subject Fall-Network --input FN_output/notes/
```

只更新一个明确指定的笔记：

```powershell
D:\anaconda3\python.exe cli.py --update-kg --subject Fall-Network --new-notes FN_output/notes/第20讲_笔记.md
```

同一文件内容未变化时会跳过。内容变化时先以内容版本 ID 插入新文档并原子提交清单，再清理旧 ID；未完成清理会记录在 `pending_deletions`，后续运行继续恢复。`README.md`、普通 `.md` 草稿和其他非 `*_笔记.md` 文件不会被导入。历史失败记录会保留到对应文件成功处理，任一未解决失败或待清理文档存在时，知识库不会标记为 `ready`。

旧版知识库若已有文档但没有 `imported_documents` 清单，系统会返回 `rebuild_required`，不会直接重插并污染图谱。请先备份该学科目录，再显式删除并重新构建；本工具不会自动删除旧知识库。

进行一次问答：

```powershell
D:\anaconda3\python.exe cli.py --qa "什么是 TCP 三次握手？" --subject Fall-Network
```

输出中的“检索支持度”是成功返回非空证据的检索调用比例：

- `1.00` 表示本次检索调用均返回了非空证据；
- `0.00` 表示没有可验证的检索证据；
- 它不评估模型回答是否完整、推理是否正确，也不代表考试命中概率；
- 没有证据时，单次 QA 命令返回非零退出码。

生成笔记目录思维导图：

```powershell
D:\anaconda3\python.exe cli.py --generate-mindmap --subject Fall-Network --input FN_output/notes/ --output FN_output/ --mindmap-format markmap --level subject
```

当前仅支持 `--level subject`。传入 `--level chapter` 会明确失败，不会静默忽略参数。

## CLI 命令

| 命令 | 作用 | 关键限制 |
|---|---|---|
| `--build-kg` | 创建或更新一个学科知识库 | 只读取 `*_笔记.md`；需要外部 LLM/Embedding 服务 |
| `--update-kg --new-notes FILE` | 更新一个指定笔记 | 文件名必须以 `_笔记.md` 结尾 |
| `--qa QUESTION` | 单次检索问答 | 无证据时返回非零退出码 |
| `--qa-interactive` | 交互式检索问答 | 每轮单独显示检索支持度 |
| `--kb-info` | 查看元数据和当前状态 | `ready` 表示当前没有已记录的失败或待清理文档 |
| `--generate-mindmap` | 从笔记标题生成目录图 | 不是知识图谱实体关系图；仅支持 subject 级别 |

所有命令都需要 `--subject`。模型类命令还接受核心 Pipeline 相同的 `--provider`、`--model` 和 `--endpoint` 覆盖。

## Python API

```python
from extensions.knowledge_graph.kb_manager import KnowledgeBaseManager
from extensions.knowledge_graph.qa_system import QASystem

manager = KnowledgeBaseManager(storage_dir="knowledge_bases")
manager.create_kb("Fall-Network", description="计算机网络")
result = manager.update_kb("Fall-Network", "FN_output/notes")

qa = QASystem(storage_dir="knowledge_bases")
answer = qa.ask(
    question="TCP 和 UDP 有什么区别？",
    subject="Fall-Network",
    use_tool=False,
)
print(answer["answer"])
print(answer["supported"], answer["support_score"], answer["sources"])
```

`answer["quality_score"]` 仅为兼容旧结果结构而保留，固定为 `None`。新代码应使用 `supported` 和 `support_score`。

`update_kb` 的结果结构如下：

```json
{
  "success": true,
  "status": "ready",
  "inserted": 1,
  "replaced": 0,
  "skipped": 2,
  "failed": 0,
  "total": 3
}
```

`success` 是布尔值。`partial` 和 `failed` 的 `success` 均为 `false`。

## 存储与恢复

- 知识库默认存放在 `knowledge_bases/<subject>/`。
- `metadata.json` 的 `imported_documents` 保存文件内容哈希和版本化文档 ID，用于幂等更新。
- `failed_documents` 和 `pending_deletions` 保存跨运行待恢复状态，防止后续单文件成功掩盖历史失败。
- `knowledge_bases/index.json` 保存学科索引和最近状态。
- 元数据和索引使用同目录临时文件原子替换，避免普通写入中断留下半个 JSON 文件。
- LightRAG 自身的多存储更新不是本项目可完全控制的事务；外部服务中断后应查看命令退出码和知识库状态，再重试失败文件。

## 测试与已知限制

默认测试套件只运行离线单元测试：

```powershell
D:\anaconda3\python.exe -m pytest tests/ -v
```

真实 LightRAG、模型、Embedding 和网络测试被标为 `external`，必须显式启用，并可能产生费用。当前已知限制包括：

- 检索支持度只反映是否取得证据，不能自动验证答案是否忠实引用证据；
- 实体和关系数量取决于 LightRAG 版本与外部模型，不提供稳定的精度承诺；
- 思维导图是笔记目录视图，不是语义图谱视图；
- `chapter` 级思维导图尚未实现；
- 扩展模块仍位于实验性命名空间，后续可能调整 API。

如果目标只是生成期末复习笔记，不需要启用这些扩展；核心 PDF → 笔记 → 整合流程可以独立使用。
