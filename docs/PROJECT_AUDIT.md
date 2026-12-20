# AI Summary Project 技术审计报告

> 审计日期：2026-07-12
> 审计基线：`4d08416`（`main`，与远端 `origin/main` 一致）
> 远端仓库：`Anta9res/ai-summary-project`
> 审计方式：源码与测试静态审查、本地只读命令、非外部 API 单元测试、GitHub 远端只读检查

## 0. v1.5.0 整改跟踪

本节记录审计基线之后的本地工作区整改结果；下文第 1—10 节仍保留提交 `4d08416` 的原始证据，不据此改写历史。`Fixed (working tree)` 表示已有实现和离线回归证据，但尚未推送或发布；远端设置仍按原审计标记为未验证。

| 范围 | 状态 | 当前证据 |
|---|---|---|
| AUD-001—AUD-009 | Fixed (working tree) | 失败状态、空整合、截断门禁、缓存指纹、考试证据降级、PaddleOCR 批次完整性与能力预检均有离线回归；目录重复标题优先正文位置，短片段合并到相邻章节而不丢弃 |
| AUD-010—AUD-013 | Fixed (working tree) | 递归脱敏、远端文件清理、provider/key 绑定、上下文预算及 usage/费用统计已实现 |
| AUD-014—AUD-016 | Fixed (working tree) | KG 幂等/恢复状态、QA 检索支持度、笔记目录思维导图的 Experimental 边界已实现并文档化 |
| AUD-017—AUD-019 | Fixed (working tree) | 默认离线测试、clean-wheel 产物测试、单一依赖源和能力 extras 已建立 |
| AUD-020—AUD-021 | Mitigated | 新运行建议进入 `var/`/`courses/`，PyVis 和测试不再产生新根目录污染；历史 tracked `lib/` 与测试产物因兼容和用户改动未自动删除 |
| AUD-022 | Fixed (working tree) | 已增加 MIT `LICENSE` 和离线 Windows CI workflow；远端 Actions 尚未运行 |
| AUD-023 | Partially fixed / Unverified | 已增加治理文件并统一本地版本 `1.5.0`；分支保护、PR 必需检查、tag/release 和 Security 设置仍需远端操作后验证 |

当前整改仍遵守边界：没有调用真实模型/PaddleOCR/KG API，没有创建 GitHub Issue、PR、tag 或 release，也没有修改远端设置。

## 1. 审计结论

项目已经具备可用的课程笔记生成 MVP：能够解析 PDF、调用多种模型生成应试型笔记、执行基础格式检查，并整合为完整复习资料。单大 PDF 章节拆分、知识图谱、问答和思维导图也已形成可运行原型。

当前主要风险不是“完全无法运行”，而是**不完整或不合格的结果仍可能被报告为成功**。对于大学生期末速成场景，这会形成较高的误导风险：用户通常没有时间逐页回查课件，容易把缺章、截断或模型推测出的“必考内容”直接用于复习。

综合成熟度判断：

| 子系统 | 当前成熟度 | 判断 |
|---|---|---|
| 常规 PDF → 笔记 Pipeline | Beta | 主路径完整，但失败状态、缓存有效性和结果完整性不足 |
| 单大 PDF / PaddleOCR | Alpha/Beta | 章节策略有单测，但外部依赖、部分批次失败和缓存完整性风险较高 |
| 笔记质量检测 | Alpha | 实质是格式 lint，不能代表语义正确、完整或真正“必考” |
| 笔记整合与索引 | Beta | 可生成交付物，但空输入、统计准确性和模型元数据存在问题 |
| 知识图谱与问答 | Experimental | 接口齐全，但配置路由、幂等性、质量评分和测试可信度不足 |
| 思维导图 | Experimental | CLI 当前主要从标题构造目录树，并非完整语义知识图谱 |
| 打包与 GitHub 工程化 | Initial | wheel 入口不可用，缺少 CI、许可证和协作治理文件 |

## 2. 核心功能与数据流

### 2.1 常规多文件模式

```text
PPT/PPTX（可选）
  → scripts/ppt2pdf.py
PDF 目录
  → PDFParser / Unstructured 提取
raw_texts/*.md
  → NoteGenerator / LLM
notes/*_笔记.md
  → PostProcessor 格式修复与启发式检查
  → NoteIntegrator
完整复习笔记.md + 笔记索引.md + notes/README.md
```

主要能力包括：多 PDF 顺序处理、讲次排序、500MB 文件限制、DashScope 文件模式、OpenAI-compatible 直接文本模式、断点续传、日志和阶段统计。

### 2.2 单大 PDF 模式

单个 PDF 大于 5MB 时，CLI 自动切换到 PaddleOCR 路径：

```text
单 PDF
  → PaddleOCR 文档解析（超过 100 页时分批）
  → prunedResult 标题 + Markdown 正则 + 节编号复位推断
  → 按章/节生成 raw_texts
  → 逐章调用 LLM
  → 整合交付物
```

### 2.3 应试型输出

v3.0 提示词要求输出重要度分级、常见题型、答题要点、公式、对比表、流程、易错点、本章考试重点和章节关联，见 [`config/prompts.py`](../config/prompts.py#L34-L154)。

### 2.4 扩展能力

- LightRAG 多学科知识库与增量更新。
- naive/local/global/hybrid 检索。
- Function Calling 问答及交互式 CLI。
- Mermaid、Markmap、HTML 思维导图。

## 3. 严重度与状态定义

| 级别 | 定义 |
|---|---|
| P0 | 可能静默交付错误/残缺核心结果，或直接泄露敏感信息；应阻止正式发布 |
| P1 | 显著影响核心可靠性、隐私、成本或可移植性；应优先进入近期整改 |
| P2 | 影响扩展功能正确性、可维护性、测试可信度或用户理解 |
| P3 | 文档、命名、统计或工程体验问题，不直接破坏主流程 |

状态统一使用：`Open`（尚未整改）、`Unverified`（现有证据不足以确认远端设置）、`Accepted Risk`（明确接受的设计风险）。本报告创建时所有问题默认保持 `Open`，不代表已经创建 GitHub Issue。

## 4. 问题总览

| ID | 级别 | 子系统 | 摘要 | 状态 |
|---|---|---|---|---|
| AUD-001 | P0 | Pipeline | 子阶段失败后完整流程仍可能返回成功 | Open |
| AUD-002 | P1 | Integrator | 零份笔记仍能生成形式完整的空交付物 | Open |
| AUD-003 | P0 | LLM Client | 未检查 `finish_reason`，截断内容可能被当作成功 | Open |
| AUD-004 | P0 | Quality | 质量检测不是门禁，不合格笔记仍保存并整合 | Open |
| AUD-005 | P1 | Cache | 断点续传只按文件存在判断，可复用失效或损坏产物 | Open |
| AUD-006 | P1 | Product | “必考/题型”缺少考试大纲、真题或教师重点证据 | Open |
| AUD-007 | P0 | PaddleOCR | 长 PDF 部分批次失败后仍缓存残缺结果 | Open |
| AUD-008 | P1 | PaddleOCR | 大于 5MB 自动进入强绑定本机 skill 的路径 | Open |
| AUD-009 | P1 | Chapter Split | 目录页重复标题和短片段过滤可能造成内容缺失 | Open |
| AUD-010 | P0 | Security | `--validate-config` 会明文输出 API 密钥 | Open |
| AUD-011 | P1 | Privacy | 上传课件后没有远端文件删除流程 | Open |
| AUD-012 | P1 | Model Config | provider、endpoint 与 API key 没有可靠绑定 | Open |
| AUD-013 | P1 | Cost/Reliability | 直接模式缺少输入 token、上下文和费用控制 | Open |
| AUD-014 | P1 | Knowledge Graph | 更新操作可能重复导入、误导入并错误标记 ready | Open |
| AUD-015 | P1 | QA | 无检索结果也可能获得高质量评分 | Open |
| AUD-016 | P2 | Mindmap | CLI 思维导图与知识图谱/ChromaDB 宣称不一致 | Open |
| AUD-017 | P1 | Testing | 主流程缺少有效自动化测试，扩展测试可能伪绿 | Open |
| AUD-018 | P1 | Packaging | wheel 缺少 `cli.py` 和 `qwen_client.py`，安装入口不可用 | Open |
| AUD-019 | P2 | Dependencies | 两份依赖清单漂移且缺少运行时依赖 | Open |
| AUD-020 | P2 | Repository Layout | 源码、生成数据、构建物和第三方静态资源混放 | Open |
| AUD-021 | P2 | Git Hygiene | 被跟踪测试产物会持续制造脏工作区 | Open |
| AUD-022 | P1 | GitHub | 公开仓库缺少实际许可证和基础 CI | Open |
| AUD-023 | P2 | GitHub | 缺少 PR/Issue/安全治理和统一发布版本 | Open |

## 5. 详细问题

### 5.1 Pipeline 与交付完整性

#### AUD-001：子阶段失败后完整流程仍可能返回成功

- **级别/状态**：P0 / Open
- **代码证据**：[`core/pipeline.py`](../core/pipeline.py#L119-L176) 只打印解析/生成失败数量，最后无条件返回 `success: True`；单文件流程在 [`core/pipeline.py`](../core/pipeline.py#L298-L341) 也没有根据 `note_results['failed']` 决定失败。CLI 随后根据该布尔值返回 0，见 [`cli.py`](../cli.py#L336-L341)。
- **触发条件**：PDF 解析失败、API 鉴权失败、部分章节生成失败，但底层将失败记录在统计字典而非抛出异常。
- **用户影响**：终端显示“任务完成”，完整复习笔记却可能缺讲、缺章；自动脚本和部署也会误判成功。
- **整改方向**：定义 Pipeline 成功契约；核心阶段存在失败时返回非零，允许通过显式策略选择“部分成功”。交付结果应包含失败文件清单和完整性状态。
- **验收标准**：模拟任一解析/生成失败时，完整流程返回非零；只有全部必需产物生成且满足完整性条件时才返回成功。

#### AUD-002：零份笔记仍能生成空交付物

- **级别/状态**：P1 / Open
- **代码证据**：[`core/integrator.py`](../core/integrator.py#L328-L391) 不校验 `notes_data` 是否为空，仍生成完整笔记、索引和 README；CLI integrate 分支无条件返回 0，见 [`cli.py`](../cli.py#L382-L400)。
- **触发条件**：`notes/` 目录存在但没有 `*_笔记.md`，或者所有笔记生成失败。
- **用户影响**：输出结构看似正常，但没有实际课程内容。
- **整改方向**：整合前要求至少一份有效笔记，并验证期望输入数与实际笔记数。
- **验收标准**：空目录整合返回明确错误且不覆盖既有完整笔记；缺少部分笔记时给出可机器读取的 incomplete 状态。

#### AUD-003：模型截断未被识别

- **级别/状态**：P0 / Open
- **代码证据**：文件模式和直接模式只检查 `choices`/`content`，没有读取 `finish_reason`，见 [`qwen_client.py`](../qwen_client.py#L209-L228) 和 [`qwen_client.py`](../qwen_client.py#L449-L468)。未闭合的 ` ```markdown ` 开标签会被后处理器删除，见 [`core/post_processor.py`](../core/post_processor.py#L120-L123)。
- **触发条件**：达到 `max_tokens`、上下文窗口不足或服务端提前截断，但响应仍包含非空文本。
- **用户影响**：残缺笔记可能被保存、整合并报告为成功；删除围栏会进一步掩盖截断迹象。
- **整改方向**：检查 finish reason、最末结构、章末必需段落；截断时重试、续写或标记失败。
- **验收标准**：构造 `finish_reason=length` 的响应时不落盘为成功；日志中明确区分截断、鉴权、限流和网络错误。

#### AUD-004：质量检测不是交付门禁

- **级别/状态**：P0 / Open
- **代码证据**：后处理发现问题后，生成器仍保存文件并返回成功，见 [`core/note_generator.py`](../core/note_generator.py#L139-L159)。质量规则主要检查固定标记、字符数、标题、代码围栏和重复行，见 [`core/post_processor.py`](../core/post_processor.py#L149-L224)。
- **触发条件**：内容过短、缺少标题/标记、格式异常或其他质量问题。
- **用户影响**：不合格内容继续进入完整复习笔记；`QUALITY_PASSED` 容易被误解为语义正确认证。
- **整改方向**：区分格式 lint、结构完整性和语义质量；严重错误阻断交付，警告由阈值策略处理；标记名称明确限定为格式检查。
- **验收标准**：P0/P1 质量错误使生成结果失败；报告能够区分已检查文件、跳过文件、格式通过和语义未验证。

#### AUD-005：断点续传缓存没有有效性判断

- **级别/状态**：P1 / Open
- **代码证据**：PDF 文本和笔记均只根据输出路径存在判断是否跳过，见 [`core/pdf_parser.py`](../core/pdf_parser.py#L61-L71)、[`core/note_generator.py`](../core/note_generator.py#L254-L259)；PaddleOCR 缓存也只按文件存在命中，见 [`core/paddleocr_adapter.py`](../core/paddleocr_adapter.py#L51-L56)。跳过的笔记不会重新进入本次质量检查。
- **触发条件**：源 PDF 同名更新、上次写入中断、输出为空、模型或提示词版本变化。
- **用户影响**：持续复用陈旧或损坏内容，续跑还可能显示“所有笔记通过”。
- **整改方向**：缓存清单记录源文件 hash/mtime、模型、提示词、解析器版本、完成状态和质量状态；使用原子写入。
- **验收标准**：更改源文件、模型或提示词后缓存自动失效；空文件和无完成标记文件不得跳过。

#### AUD-006：“必考”结论缺少外部证据

- **级别/状态**：P1 / Open
- **代码证据**：提示词仅以课件为输入，却要求模型标注“核心必考”、题型、答题要点和历年真题方向，见 [`config/prompts.py`](../config/prompts.py#L63-L152)。系统没有考试大纲、教师划重点、历年试题或页码引用输入。
- **触发条件**：普通课件未明确说明考试范围和题型。
- **用户影响**：模型推断可能被包装为确定的考试事实，影响临考复习优先级。
- **整改方向**：将“课件重点”和“考试证据”分开；允许输入大纲、题库、教师重点，并为结论附来源和置信等级。
- **验收标准**：没有考试证据时不得使用确定性“必考”表述；每项考试判断可追溯到页码、大纲或真题。

### 5.2 PaddleOCR 与章节拆分

#### AUD-007：长 PDF 部分批次失败后仍缓存残缺结果

- **级别/状态**：P0 / Open
- **代码证据**：批次切分或 API 调用失败后直接 `continue`；只要任一批成功就合并返回，见 [`core/paddleocr_adapter.py`](../core/paddleocr_adapter.py#L117-L151)。随后结果被写入完整缓存并声明成功，见 [`core/paddleocr_adapter.py`](../core/paddleocr_adapter.py#L70-L77)。
- **触发条件**：超过 100 页的 PDF 某批超时、切分失败或服务端错误。
- **用户影响**：整批页面静默丢失；后续运行继续命中残缺缓存，造成永久缺章。
- **整改方向**：记录预期批次数、成功批次和页码范围；任一批失败时整体失败或显式标记 partial，禁止写入完整缓存。
- **验收标准**：模拟中间批次失败时不会生成“完整”缓存；重跑只补失败批次并校验页码连续性。

#### AUD-008：自动分流依赖本机 Claude skill

- **级别/状态**：P1 / Open
- **代码证据**：单 PDF 大于 5MB 自动开启单文件模式，见 [`cli.py`](../cli.py#L645-L652)；PaddleOCR skill 路径硬编码为 `~/.claude/skills/paddleocr-doc-parsing`，见 [`core/paddleocr_adapter.py`](../core/paddleocr_adapter.py#L26-L33)；`pypdfium2` 在运行时直接导入但没有项目级声明，见 [`core/paddleocr_adapter.py`](../core/paddleocr_adapter.py#L79-L84)。
- **触发条件**：正常安装后处理单个大于 5MB 的 PDF，但运行机器没有该 skill、API 配置或偶然传递依赖。
- **用户影响**：原本可以使用常规解析的文本 PDF 被强制送入不可用路径；换机和 CI 无法复现。
- **整改方向**：将是否使用 PaddleOCR 与文件大小解耦；启动前能力探测；把适配脚本和依赖变成明确可安装的 optional extra。
- **验收标准**：纯净环境能够安装并执行声明的模式；PaddleOCR 不可用时给出可操作错误或安全回退，不自动改变可工作的常规路径。

#### AUD-009：章节定位和短片段过滤可能丢内容

- **级别/状态**：P1 / Open
- **代码证据**：标题定位使用 `markdown_text.find()` 获取首次出现位置，见 [`core/chapter_splitter.py`](../core/chapter_splitter.py#L306-L330)；小于 200 字符的片段直接跳过，见 [`core/chapter_splitter.py`](../core/chapter_splitter.py#L367-L382)。
- **触发条件**：目录页和正文重复出现章标题；某章只有公式、定义或少量重点内容。
- **用户影响**：章节边界可能落在目录页，多个正文章混在一起；短但重要的章节被静默丢弃。
- **整改方向**：结合页码/layout 位置区分目录与正文；短片段合并到相邻章节并记录原因，不静默删除。
- **验收标准**：包含目录重复标题的测试定位到正文；所有输入字符均能在某个输出片段或显式丢弃报告中追踪。

### 5.3 安全、隐私与模型配置

#### AUD-010：配置验证会明文输出 API 密钥

- **级别/状态**：P0 / Open
- **代码证据**：环境变量密钥被写入配置对象，见 [`config/config_manager.py`](../config/config_manager.py#L67-L82)；`display()` 对完整配置执行 `yaml.dump`，见 [`config/config_manager.py`](../config/config_manager.py#L195-L200)；验证成功后 CLI 调用该方法，见 [`cli.py`](../cli.py#L622-L628)。
- **触发条件**：配置 API key 后运行 `--validate-config`。
- **用户影响**：密钥可能进入终端历史、截图、录屏或 CI 日志。
- **整改方向**：所有 secret 字段统一脱敏，只显示来源和末尾少量字符；禁止 logger 记录配置原值。
- **验收标准**：测试注入已知密钥后，stdout/stderr/日志中均找不到完整值。

#### AUD-011：远端课件文件没有主动删除

- **级别/状态**：P1 / Open
- **代码证据**：DashScope 路径创建远端文件，见 [`qwen_client.py`](../qwen_client.py#L18-L45)；处理结束只删除本地临时文件，见 [`qwen_client.py`](../qwen_client.py#L231-L263)，文本上传路径也没有远端清理，见 [`qwen_client.py`](../qwen_client.py#L265-L288)。
- **触发条件**：所有 qwen-long 文件上传流程。
- **用户影响**：课程材料、教师课件和可能受版权保护的内容由供应商保留，项目无法说明实际生命周期。
- **整改方向**：优先调用供应商删除接口；记录远端 file id 和清理结果；在 README 明确第三方上传和保留策略。
- **验收标准**：成功、失败和中断路径都尝试删除远端文件；用户可查看清理审计记录。

#### AUD-012：provider、endpoint 与 API key 未可靠绑定

- **级别/状态**：P1 / Open
- **代码证据**：ConfigManager 固定优先选择 `OPENCODE_API_KEY`，不先判断配置端点，见 [`config/config_manager.py`](../config/config_manager.py#L67-L82)；CLI 只有在 `args.endpoint` 为真值时才覆盖端点，因此 `--endpoint ""` 无法清空，见 [`cli.py`](../cli.py#L298-L304)。NoteGenerator 又通过空端点判断 DashScope 模式，见 [`core/note_generator.py`](../core/note_generator.py#L17-L31)。
- **触发条件**：同时存在多种 provider 的密钥；使用文档中的 `--model qwen-long --endpoint ""`。
- **用户影响**：认证失败，或将某供应商密钥发送给错误端点。
- **整改方向**：引入明确 provider 配置，并按 provider 解析密钥、默认端点和调用能力；CLI 用 `is not None` 判断覆盖。
- **验收标准**：覆盖 provider×endpoint×key 组合测试；错误组合在发起网络请求前失败。

#### AUD-013：全文直传缺少 token 和成本控制

- **级别/状态**：P1 / Open
- **代码证据**：直接模式读取整个文本并一次性拼接到用户消息，见 [`qwen_client.py`](../qwen_client.py#L433-L500)；没有输入 token 估算、上下文窗口校验、分块策略或 completion usage 记录。
- **触发条件**：长课件、OCR 冗余文本或模型上下文较小。
- **用户影响**：请求失败、输出空间被挤压、内容截断或费用不可控。
- **整改方向**：请求前估算 token，预留输出空间；超过阈值时按章节/页分块；记录 usage 和成本估算。
- **验收标准**：超长输入不会直接发送单次请求；每个任务输出 token/费用统计，超预算可停止。

### 5.4 知识图谱、问答与思维导图

#### AUD-014：知识库更新缺少精确性和幂等性

- **级别/状态**：P1 / Open
- **代码证据**：`--new-notes` 实际取指定文件所在目录，见 [`cli.py`](../cli.py#L453-L468)；管理器导入该目录所有 `*.md`，包括 README，见 [`extensions/knowledge_graph/kb_manager.py`](../extensions/knowledge_graph/kb_manager.py#L169-L188)。更新后把当前批次成功数写成 `notes_count`，并无条件将状态设为 ready，见 [`extensions/knowledge_graph/kb_manager.py`](../extensions/knowledge_graph/kb_manager.py#L189-L212)。
- **触发条件**：目录内存在多个 Markdown、重复执行更新、全部或部分插入失败。
- **用户影响**：误导入文件、重复知识、文档计数覆盖历史值；失败知识库仍显示 ready。
- **整改方向**：按明确文件清单导入；记录文档 hash、来源和导入状态；状态由完整性决定。
- **验收标准**：重复导入同一文件不增加知识；指定一个文件只处理该文件；全部失败时状态为 failed。

#### AUD-015：QA 质量评分不能衡量正确性

- **级别/状态**：P1 / Open
- **代码证据**：评分仅依据答案长度、是否调用工具、工具返回 success 和是否包含 `source/来源`，见 [`extensions/knowledge_graph/qa_system.py`](../extensions/knowledge_graph/qa_system.py#L254-L295)。检索无内容时仍返回 `success: True` 和 “No relevant information found.”，见 [`extensions/knowledge_graph/retrieval_tool.py`](../extensions/knowledge_graph/retrieval_tool.py#L94-L110)。
- **触发条件**：检索成功执行但没有相关知识。
- **用户影响**：无答案文本加一个来源字符串即可获得高分，终端“质量评分”形成虚假信心。
- **整改方向**：把调用成功、检索相关性、答案忠实度和引用覆盖率分开；无检索结果时质量不得高于最低档。
- **验收标准**：“No relevant information found” 的有效答案质量为 0；使用固定问答集评估引用和事实一致性。

#### AUD-016：CLI 思维导图与文档宣称不一致

- **级别/状态**：P2 / Open
- **代码证据**：CLI 从每个笔记读取前五个二级标题，构造“学科→章节→标题”图，见 [`cli.py`](../cli.py#L403-L420)；`--level` 虽被解析但没有进入生成逻辑，见 [`cli.py`](../cli.py#L201-L215)。README 声称由 ChromaDB 支持向量检索，但代码中没有 ChromaDB 调用。
- **触发条件**：用户通过 CLI 生成思维导图，或按 README 理解知识图谱存储。
- **用户影响**：得到的是目录树而不是语义关系图；参数和依赖说明造成错误预期。
- **整改方向**：明确区分“笔记目录图”和“知识图谱导图”；删除无效参数/依赖，或接入真实图谱数据源。
- **验收标准**：CLI 帮助、README 和输出数据源一致；`--level` 有行为测试或被移除。

### 5.5 测试、打包与目录结构

#### AUD-017：关键自动化测试缺失且扩展测试可能伪绿

- **级别/状态**：P1 / Open
- **代码证据**：pytest 共收集 71 项，但没有有效覆盖 CLI、ConfigManager、Pipeline、PDFParser、PaddleOCRAdapter 和 NoteIntegrator 的失败路径。`tests/test_integration.py` 的类定义方式不会被 pytest 正常收集；知识图谱测试大量捕获异常并 `return True/False`，例如 [`tests/test_knowledge_graph.py`](../tests/test_knowledge_graph.py#L67-L143)。pytest 不会把 `return False` 当作断言失败。
- **触发条件**：运行常规 `pytest` 并将绿色结果视为完整回归保障。
- **用户影响**：Pipeline 状态传播、空整合、PaddleOCR 丢批次等高风险问题不会阻止合并。
- **整改方向**：拆分 unit/integration/e2e；所有测试使用 assert；外部 API 通过 mock/contract test 覆盖；真实 API 测试显式标记。
- **验收标准**：失败状态传播、缓存完整性和 provider 路由均有回归测试；测试故意注入失败时 pytest 必须红灯。

#### AUD-018：构建 wheel 后 CLI 入口不可用

- **级别/状态**：P1 / Open
- **代码证据**：[`pyproject.toml`](../pyproject.toml#L25-L29) 声明 `ai-summary = "cli:main"`，但 `cli.py` 和 `qwen_client.py` 位于包目录之外。审计时构建出的 `ai_summary_project-1.0.0-py3-none-any.whl` 包含 `core/chapter_splitter.py` 和 `core/paddleocr_adapter.py`，但不包含 `cli.py`、`qwen_client.py`。
- **触发条件**：通过 wheel 而非源码目录/可编辑安装运行 `ai-summary`。
- **用户影响**：入口点导入 `cli` 失败；发布包不可用。
- **整改方向**：采用 `src/ai_summary/` 包布局，将 CLI 和客户端纳入包；或者明确声明顶层 py-modules，但前者更便于长期维护。
- **验收标准**：在全新虚拟环境安装 wheel 后，`ai-summary --help`、导入主包和最小离线命令全部成功。

#### AUD-019：依赖清单重复、漂移且不完整

- **级别/状态**：P2 / Open
- **代码证据**：[`pyproject.toml`](../pyproject.toml#L5-L23) 与 [`requirements.txt`](../requirements.txt) 同时维护运行依赖，但 numpy、nano-vectordb 等内容不一致；`pypdfium2`、`pywin32`、`python-pptx` 未作为对应功能的明确依赖声明。Pillow 最低版本也不一致。
- **触发条件**：用户选择不同安装方式，或在纯净环境使用单文件/PPT 转换功能。
- **用户影响**：同一版本在不同机器得到不同依赖集合；功能在导入时失败。
- **整改方向**：以 `pyproject.toml` 为唯一运行依赖来源，使用 optional-dependencies 区分 OCR、PPT、KG、可视化和开发工具；requirements 仅作为锁定/部署导出物。
- **验收标准**：各 extra 在纯净环境安装并通过对应 smoke test；两种文档安装方式结果一致。

#### AUD-020：源码、运行数据和第三方资源混放

- **级别/状态**：P2 / Open
- **证据**：仓库根目录同时存在源码、`Finished/`、`knowledge_bases/`、`logs/`、`raw_texts/`、课程目录、`build/`、`dist/`、egg-info 和 `lib/`。这些目录多数被忽略，但审计时忽略目录约 662MB，其中 `Finished/` 约 608MB。`lib/` 内约 732KB 的第三方 JS/CSS 被直接跟踪在源码根目录。
- **触发条件**：日常生成多个课程、构建包、运行知识图谱或使用 IDE/AI 工具扫描仓库。
- **用户影响**：项目导航困难、扫描/备份变慢，源码与用户数据边界不清，容易误操作或误分享课件。
- **整改方向**：将可安装代码集中到 `src/`；运行数据迁出仓库或统一放入忽略的 `var/`；第三方前端资源放入 `assets/vendor/` 并记录来源/版本。
- **验收标准**：仓库根目录只保留项目元数据、源码入口、文档、测试和工具目录；清空 `var/` 不影响源码与配置。

#### AUD-021：测试产物被 Git 跟踪

- **级别/状态**：P2 / Open
- **证据**：`tests/test_output/qa_test_results.json`、`test_mindmap.html`、`test_mindmap.md` 被 Git 跟踪；其中 QA 测试会写入响应时间，当前工作区已因此出现修改。
- **触发条件**：运行知识图谱/QA 集成脚本。
- **用户影响**：每次测试产生无意义 diff，可能误提交动态结果，也使“工作区干净”检查失效。
- **整改方向**：动态输出使用 pytest 临时目录并忽略；如果需要 golden files，将稳定期望值与运行产物分开。
- **验收标准**：连续运行测试两次后 `git status --short` 不发生变化；golden 文件变更必须来自显式更新命令。

## 6. 建议的目标目录结构

以下是审计建议，不在本次文档提交中执行。具体迁移前应另建 ADR，确定兼容入口和分阶段提交方式。

```text
ai-summary-project/
├── src/
│   └── ai_summary/
│       ├── cli.py
│       ├── config/
│       ├── pipeline/
│       │   ├── parser.py
│       │   ├── generator.py
│       │   ├── post_processor.py
│       │   ├── integrator.py
│       │   └── chapter_splitter.py
│       ├── clients/
│       │   ├── llm.py
│       │   └── paddleocr.py
│       ├── knowledge_graph/
│       └── mindmap/
├── scripts/
│   ├── ppt2pdf.py
│   └── deploy_production.py
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── contract/
│   └── fixtures/
├── docs/
│   ├── audits/
│   ├── architecture/
│   └── guides/
├── assets/
│   └── vendor/
├── var/                     # 全部忽略；缓存、日志、知识库和生成结果
├── pyproject.toml
├── README.md
├── LICENSE
└── .github/
```

结构调整原则：

1. **源码与用户数据分离**：课件、OCR 缓存、笔记、知识库和日志默认不放在源码树。
2. **单一可安装包**：所有运行时代码都进入 `ai_summary` 包，避免依赖当前工作目录。
3. **依赖按能力分组**：基础安装不强制包含 OCR、PowerPoint、KG 和可视化重依赖。
4. **测试与真实服务分层**：默认测试完全离线，真实 API 测试必须显式启用。
5. **第三方资产可追溯**：vendor 文件记录上游、版本、许可证和更新方式。

## 7. GitHub 审计

### 7.1 已核实远端状态

截至审计日期，通过本地 Git 与 GitHub 只读接口确认：

| 项目 | 状态 |
|---|---|
| 可见性 | Public |
| 默认分支 | `main` |
| 远端分支 | 仅发现 `main` |
| 本地/远端最新提交 | 均为 `4d08416` |
| 提交数量 | 11 |
| Issues | 0 |
| Pull Requests | 0 |
| 版本标签 | 0 |
| `.github/` | 不存在 |
| 当前提交关联 Actions 运行 | 0 |
| 最新提交签名 | GitHub 返回 `unsigned` |
| 历史敏感路径 | 未发现 `config.yaml`、`.env`、`*.key`、`*.pem` 被提交的历史 |

分支保护、GitHub Security alerts、secret scanning、Dependabot alerts 等设置没有通过当前只读接口可靠取得，因此在本报告中标记为 **Unverified**，不据此断言已启用或未启用。

#### AUD-022：公开仓库缺少实际许可证和基础 CI

- **级别/状态**：P1 / Open
- **证据**：README 声称 “MIT License”，见 [`README.md`](../README.md#L279-L281)，但仓库不存在 `LICENSE`/`LICENSE.md`；也不存在 `.github/workflows/`，当前提交没有 Actions 运行记录。
- **触发条件**：第三方使用、分发或贡献代码；提交破坏测试或打包。
- **用户影响**：没有许可证文件时，README 声明不足以提供清晰完整的授权文本；没有 CI 时回归只能依赖本地手动运行。
- **整改方向**：添加标准 MIT LICENSE 并确认版权主体/年份；建立最小 CI，至少执行安装、单元测试、wheel 构建和安装后 CLI smoke test。
- **验收标准**：GitHub 正确识别许可证；PR 必须通过支持 Python 版本的测试和打包检查。

#### AUD-023：缺少协作、安全和发布治理

- **级别/状态**：P2 / Open
- **证据**：远端只有 main，当前无 Issues/PR/标签；本地没有 CONTRIBUTING、SECURITY、CODEOWNERS、Issue/PR 模板或 Dependabot 配置。11 个提交没有 merge commit，最新提交在 GitHub 显示 unsigned。版本同时存在 [`pyproject.toml`](../pyproject.toml#L5-L8) 的 `1.0.0`、[`README.md`](../README.md#L292-L295) 的 `v1.2.0` 和 [`docs/CHANGELOG.md`](CHANGELOG.md#L1-L20) 的 `v1.4.0`。
- **触发条件**：引入第二位贡献者、公开接受 Issue/PR、发布安装包或处理安全问题。
- **用户影响**：没有统一的问题入口、审查规则、漏洞披露方式和发布基线；用户无法判断当前版本。
- **整改方向**：建立短分支+PR 工作流，配置 main 保护和必需检查；增加模板、SECURITY、Dependabot；选择单一版本源并从 tag 生成 release。提交签名可作为后续增强，不作为当前阻塞项。
- **验收标准**：main 禁止未通过检查的直接变更；版本在包、CLI、README、CHANGELOG 和 tag 中一致；安全问题有私密报告渠道。

### 7.2 建议实施顺序

1. **许可证与 CI**：LICENSE、离线 pytest、wheel 构建和安装 smoke test。
2. **分支保护与 PR 流程**：必需检查、短分支、评审规则。
3. **将审计项拆分为 Issues**：优先拆 AUD-001、003、004、007、010。
4. **安全与依赖治理**：SECURITY、Dependabot、secret scanning 状态核实。
5. **发布治理**：统一版本源，创建 tag、release notes 和兼容性说明。

本报告本身不创建 Issue、PR、workflow、标签或远端设置。

## 8. 整改路线图

### 阶段 A：阻止错误交付

- AUD-001、002、003、004、007、010。
- 目标：成功状态可信、截断可识别、残缺缓存不复用、密钥不输出。

### 阶段 B：建立可复现运行环境

- AUD-005、008、012、013、017、018、019。
- 目标：纯净环境可安装，缓存可验证，主流程失败路径有自动化测试。

### 阶段 C：提高考试场景可信度

- AUD-006、009、011、014、015、016。
- 目标：考试结论有来源，课件生命周期可审计，扩展功能不再制造虚假质量信号。

### 阶段 D：整理仓库与 GitHub 工作流

- AUD-020、021、022、023。
- 目标：源码与数据分离，测试不污染仓库，CI 和发布版本成为统一事实来源。

## 9. 测试与证据说明

本次审计执行了以下不会调用真实外部服务的检查：

- `pytest --collect-only`：收集到 71 项。
- 章节拆分、后处理、qwen 客户端错误路径、统计和部署静态检查：60 项通过，另有 1 个 pytest 返回值警告。
- wheel 内容检查：确认缺少顶层 `cli.py` 和 `qwen_client.py`。
- Git 状态、分支、提交数、标签、历史敏感路径和被跟踪测试产物检查。
- GitHub 仓库、分支、提交、Issues、PR 和当前提交 workflow run 的只读检查。

未执行：真实 LLM、PaddleOCR、知识图谱构建、远端文件上传、GitHub 写操作，以及任何代码或目录整改。

## 10. 维护方式

- 每次关闭问题时，在对应条目更新状态，并链接修复提交、测试和验收证据。
- 新发现问题沿用 `AUD-NNN` 编号，不复用已关闭编号。
- 架构迁移和 GitHub 治理应拆分为独立 ADR/Issue，本报告只记录风险与验收目标。
- 建议在每个正式版本或学期大规模使用前更新审计基线和日期。
