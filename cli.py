"""
命令行接口(CLI)
提供友好的命令行交互方式
"""
import argparse
import sys
import os
import re
from pathlib import Path
from version import __version__
# 依赖检查 - 提供友好的错误提示
def check_dependencies():
    """检查必需的依赖包是否已安装"""
    missing = []
    try:
        import openai
    except ImportError:
        missing.append('openai>=1.0.0')
    
    try:
        from unstructured.partition.pdf import partition_pdf
    except ImportError:
        missing.append('unstructured[pdf]>=0.18.11,<0.19')
    
    try:
        import pdfminer
    except ImportError:
        missing.append('pdfminer.six>=20221105')
        
    if missing:
        print("\n" + "="*60)
        print("❌ 缺少必需的Python依赖包！")
        print("="*60)
        print("\n缺少的包:")
        for pkg in missing:
            print(f"  - {pkg}")
        print("\n请执行以下命令安装依赖：\n")
        print("  完整安装: pip install -r requirements.txt")
        print("  仅核心功能: pip install .")
        print("\n" + "="*60 + "\n")
        sys.exit(1)

import qwen_client
from core.pipeline import Pipeline
from core.paddleocr_adapter import PaddleOCRAdapter
from config.config_manager import ConfigManager
from utils.logger import get_logger


def create_parser() -> argparse.ArgumentParser:
    """创建命令行参数解析器"""
    parser = argparse.ArgumentParser(
        prog='ai-summary',
        description='大学课程 PDF 复习笔记生成 Pipeline',
        epilog='示例: python cli.py --input 课件/ --output output/'
    )
    
    # 基本参数
    parser.add_argument(
        '--input', '-i',
        type=str,
        required=False,
        help='输入目录(包含PDF课件文件或笔记文件)'
    )
    
    parser.add_argument(
        '--output', '-o',
        type=str,
        default='output',
        help='输出基础目录(默认: output)'
    )
    
    # Pipeline控制
    parser.add_argument(
        '--stage',
        type=str,
        choices=['all', 'parse', 'generate', 'integrate'],
        default='all',
        help='执行阶段: all(全部)/parse(解析)/generate(生成)/integrate(整合)'
    )
    
    parser.add_argument(
        '--skip-existing',
        action='store_true',
        default=True,
        help='跳过已存在的文件(断点续传,默认开启)'
    )
    
    parser.add_argument(
        '--no-skip',
        action='store_true',
        help='不跳过已存在文件,强制重新生成'
    )
    
    # 提示词配置
    parser.add_argument(
        '--prompt-version',
        type=str,
        choices=['v3.0'],
        default='v3.0',
        help='提示词版本(默认: v3.0应试化版本)'
    )

    # 模型配置
    parser.add_argument(
        '--model',
        type=str,
        default=None,
        help='模型名称(覆盖 config.yaml 中的 model.name)'
    )

    parser.add_argument(
        '--endpoint',
        type=str,
        default=None,
        help='API 端点 URL(覆盖 config.yaml 中的 model.base_url)'
    )

    parser.add_argument(
        '--provider',
        choices=['opencode', 'dashscope', 'openai_compatible'],
        default=None,
        help='模型提供商（用于绑定正确的端点能力和 API key）'
    )

    # 配置文件
    parser.add_argument(
        '--config',
        type=str,
        default='config.yaml',
        help='配置文件路径(默认: config.yaml)'
    )
    
    # 输出控制
    parser.add_argument(
        '--verbose', '-v',
        action='store_true',
        default=True,
        help='详细输出(默认开启)'
    )
    
    parser.add_argument(
        '--quiet', '-q',
        action='store_true',
        help='静默模式,只输出错误'
    )
    
    # 日志控制
    parser.add_argument(
        '--log-dir',
        type=str,
        default='logs',
        help='日志目录(默认: logs)'
    )
    
    parser.add_argument(
        '--no-log',
        action='store_true',
        help='禁用日志文件'
    )
    
    # 知识图谱功能
    parser.add_argument(
        '--build-kg',
        action='store_true',
        help='构建知识图谱（Experimental）'
    )
    
    parser.add_argument(
        '--update-kg',
        action='store_true',
        help='更新知识图谱（Experimental，增量添加）'
    )
    
    parser.add_argument(
        '--subject',
        type=str,
        help='学科/知识库名称（如：Fall-Network）'
    )
    
    parser.add_argument(
        '--new-notes',
        type=str,
        help='要添加到知识库的新笔记文件路径'
    )
    
    parser.add_argument(
        '--qa',
        type=str,
        help='知识库问答（Experimental，提供问题字符串）'
    )
    
    parser.add_argument(
        '--qa-interactive',
        action='store_true',
        help='启动交互式问答模式（Experimental）'
    )
    
    parser.add_argument(
        '--generate-mindmap',
        action='store_true',
        help='生成笔记目录思维导图（Experimental）'
    )
    
    parser.add_argument(
        '--level',
        type=str,
        choices=['chapter', 'subject'],
        default='subject',
        help='思维导图级别：chapter(章节)/subject(学科总览)'
    )
    
    parser.add_argument(
        '--mindmap-format',
        type=str,
        choices=['mermaid', 'markmap', 'html'],
        default='markmap',
        help='思维导图格式'
    )
    
    parser.add_argument(
        '--kb-info',
        action='store_true',
        help='查看知识库信息'
    )
    
    # 其他功能
    parser.add_argument(
        '--ocr',
        action='store_true',
        help='启用OCR预处理 (用于纯图片PDF，需安装OCRmyPDF/Tesseract)'
    )

    parser.add_argument(
        '--force-ocr',
        action='store_true',
        help='强制执行OCR，即使PDF已包含文本层 (OCRmyPDF --force-ocr)'
    )

    # 单文件模式
    parser.add_argument(
        '--single-file',
        action='store_true',
        help='单文件模式：将单个大PDF按章节拆分后分别生成笔记'
    )

    parser.add_argument(
        '--split-strategy',
        type=str,
        choices=['paddleocr'],
        default='paddleocr',
        help='章节检测策略（当前仅 paddleocr，llm 策略待实现）'
    )
    
    parser.add_argument(
        '--validate-config',
        action='store_true',
        help='仅验证配置文件'
    )
    
    parser.add_argument(
        '--version',
        action='version',
        version=f'%(prog)s {__version__}'
    )
    
    return parser


def validate_inputs(args) -> bool:
    # 解析符号链接，防路径遍历
    real_input = os.path.realpath(args.input)
    sensitive_paths = ['/etc', '/root', '/home', 'C:\\Windows', 'C:\\windows']
    for sp in sensitive_paths:
        if real_input.lower().startswith(sp.lower()):
            print(f"❌ 错误: 不允许访问敏感路径")
            return False

    if not os.path.exists(args.input):
        print(f"❌ 错误: 输入目录不存在 - {args.input}")
        return False

    if not os.path.isdir(args.input):
        print(f"❌ 错误: 输入路径不是目录 - {args.input}")
        return False

    # 检查是否有PDF文件
    pdf_files = [f for f in os.listdir(args.input) if f.endswith('.pdf')]

    if args.single_file:
        if len(pdf_files) != 1:
            print(f"❌ 单文件模式要求输入目录恰好包含1个PDF，当前: {len(pdf_files)}")
            return False
        return True

    if not pdf_files:
        print(f"❌ 错误: 输入目录中没有PDF文件 - {args.input}")
        return False
    return True


def maybe_offer_single_file_mode(
    args, adapter_class=PaddleOCRAdapter, stdin=None, input_func=input
) -> bool:
    """仅在能力可用且用户明确确认后，为单个大 PDF 启用单文件模式。"""
    stdin = stdin or sys.stdin
    pdf_files = [
        file_name for file_name in os.listdir(args.input)
        if file_name.lower().endswith('.pdf')
    ]
    if len(pdf_files) != 1:
        return False

    pdf_path = os.path.join(args.input, pdf_files[0])
    file_size_mb = os.path.getsize(pdf_path) / (1024 * 1024)
    if file_size_mb <= 5:
        return False

    capable, reasons = adapter_class.check_capability()
    if not capable:
        print(
            f"ℹ️  检测到单个大PDF ({file_size_mb:.1f}MB)，但 PaddleOCR 能力不完整；"
            "继续使用常规解析路径。"
        )
        for reason in reasons:
            print(f"   - {reason}")
        return False

    if not stdin.isatty():
        print(
            f"ℹ️  检测到单个大PDF ({file_size_mb:.1f}MB)。当前为非交互环境，"
            "不会自动切换；如需按章拆分，请显式传入 --single-file。"
        )
        return False

    answer = input_func(
        f"检测到单个大PDF ({file_size_mb:.1f}MB)，是否启用 PaddleOCR 按章拆分？[y/N] "
    )
    if answer.strip().lower() in {'y', 'yes'}:
        args.single_file = True
        return True
    return False


def run_pipeline(args, config: ConfigManager, logger):
    """运行Pipeline"""
    # CLI 覆盖后按最终 provider/endpoint 重新绑定对应密钥。
    config.apply_model_overrides(
        model=args.model, endpoint=args.endpoint, provider=args.provider
    )
    is_valid, config_errors = config.validate()
    if not is_valid:
        for error in config_errors:
            logger.error(f"模型配置无效: {error}")
        return 1

    # 创建Pipeline实例
    pipeline = Pipeline(qwen_client, config=config.config)
    
    # 处理skip参数
    skip_existing = not args.no_skip if args.no_skip else args.skip_existing
    
    # 根据stage参数执行
    if args.stage == 'all':
        logger.info("启动完整Pipeline")

        if args.single_file:
            results = pipeline.run_single_file_pipeline(
                input_dir=args.input,
                output_base=args.output,
                prompt_version=args.prompt_version,
                split_strategy=args.split_strategy,
                skip_existing=skip_existing,
                verbose=args.verbose and not args.quiet,
            )
        else:
            results = pipeline.run_full_pipeline(
                input_dir=args.input,
                output_base=args.output,
                prompt_version=args.prompt_version,
                skip_existing=skip_existing,
                verbose=args.verbose and not args.quiet,
                enable_ocr=args.ocr,
                force_ocr=args.force_ocr
            )

        if results['success']:
            logger.info(f"Pipeline执行成功，耗时{results['total_time']:.1f}秒")
            return 0
        else:
            logger.error(f"Pipeline执行失败: {results.get('error', '未知错误')}")
            return 1
    
    elif args.stage == 'parse':
        # 仅PDF解析
        logger.info("执行PDF解析阶段")
        
        output_dir = os.path.join(args.output, "raw_texts")
        os.makedirs(output_dir, exist_ok=True)
        
        results = pipeline.run_stage(
            'parse',
            input_dir=args.input,
            output_dir=output_dir,
            skip_existing=skip_existing,
            verbose=args.verbose and not args.quiet,
            enable_ocr=args.ocr,
            force_ocr=args.force_ocr
        )
        
        logger.info(f"PDF解析完成: {results['success']}/{results['total']}")
        return 0 if results['failed'] == 0 else 1
    
    elif args.stage == 'generate':
        # 仅笔记生成
        logger.info("执行笔记生成阶段")
        
        output_dir = os.path.join(args.output, "notes")
        os.makedirs(output_dir, exist_ok=True)
        
        results = pipeline.run_stage(
            'generate',
            pdf_dir=args.input,
            output_dir=output_dir,
            prompt_version=args.prompt_version,
            skip_existing=skip_existing,
            verbose=args.verbose and not args.quiet
        )
        
        logger.info(f"笔记生成完成: {results['success']}/{results['total']}")
        return 0 if results['failed'] == 0 else 1
    
    elif args.stage == 'integrate':
        # 仅笔记整合
        logger.info("执行笔记整合阶段")
        
        notes_dir = os.path.join(args.output, "notes")
        
        if not os.path.exists(notes_dir):
            logger.error(f"笔记目录不存在: {notes_dir}")
            return 1
        
        try:
            results = pipeline.run_stage(
                'integrate',
                notes_dir=notes_dir,
                output_dir=args.output,
                verbose=args.verbose and not args.quiet
            )
        except Exception as exc:
            logger.error(f"笔记整合失败: {exc}")
            return 1
        
        if results.get('success', True):
            logger.info("笔记整合完成")
            return 0
        logger.error(f"笔记整合失败: {results.get('error', '未知错误')}")
        return 1


def _build_mindmap_from_notes(notes_dir: str, subject_name: str):
    import networkx as nx
    G = nx.Graph()
    G.add_node(subject_name, type="subject")
    notes_path = os.path.join(notes_dir, '') if not os.path.isdir(notes_dir) else notes_dir
    if not os.path.isdir(notes_path):
        return G
    for md_file in sorted(Path(notes_path).glob("*_笔记.md")):
        with open(md_file, 'r', encoding='utf-8') as f:
            content = f.read()
        chapter_name = md_file.stem.replace('_笔记', '')
        G.add_node(chapter_name, type="chapter")
        G.add_edge(subject_name, chapter_name)
        sections = re.findall(r'^## (.+)$', content, re.MULTILINE)
        for section in sections[:5]:
            section_name = section.strip()[:50]
            section_node = f"{chapter_name} › {section_name}"
            G.add_node(section_node, type="section")
            G.add_edge(chapter_name, section_node)
    return G


def _cmd_build_kg(args, logger, kb_manager) -> int:
    logger.info(f"开始构建知识图谱: {args.subject}")
    print(f"\n📊 构建知识图谱 (Experimental): {args.subject}")

    notes_dir = args.input if args.input else os.path.join(args.output, "notes")
    if not os.path.exists(notes_dir):
        print(f"❌ 错误: 笔记目录不存在 - {notes_dir}")
        return 1

    try:
        create_result = kb_manager.create_kb(
            subject_name=args.subject,
            description=f"Knowledge base for {args.subject}"
        )
        if not create_result.get("success") and not kb_manager.get_kb_info(args.subject):
            print("❌ 知识库初始化失败")
            return 1
        note_files = list(Path(notes_dir).glob("*_笔记.md"))
        print(f"找到 {len(note_files)} 个笔记文件")
        update_result = kb_manager.update_kb(
            subject_name=args.subject, notes_dir=notes_dir
        )
        if not update_result.get("success"):
            print(
                "❌ 知识库构建未完成: "
                f"status={update_result.get('status', 'failed')}, "
                f"failed={update_result.get('failed', 0)}"
            )
            return 1

        info = kb_manager.get_kb_info(args.subject)
        print(f"\n✅ 知识图谱构建完成!")
        print(f"  实体数: {info['num_entities']}")
        print(f"  关系数: {info['num_relations']}")
        print(f"  文档数: {info['num_documents']}")
        return 0
    except Exception as e:
        print(f"❌ 构建失败: {e}")
        logger.error(f"知识图谱构建失败: {e}")
        return 1


def _cmd_update_kg(args, logger, kb_manager) -> int:
    logger.info(f"更新知识图谱: {args.subject}")
    print(f"\n🔄 更新知识图谱: {args.subject}")

    if not args.new_notes:
        print("❌ 错误: 需要指定 --new-notes 参数")
        return 1
    if not os.path.exists(args.new_notes):
        print(f"❌ 错误: 笔记文件不存在 - {args.new_notes}")
        return 1

    try:
        notes_dir = os.path.dirname(args.new_notes) if os.path.dirname(args.new_notes) else "."
        result = kb_manager.update_kb(
            subject_name=args.subject,
            notes_dir=notes_dir,
            note_files=[args.new_notes],
        )
        if not result.get("success"):
            print(
                "❌ 知识图谱更新未完成: "
                f"status={result.get('status', 'failed')}, "
                f"failed={result.get('failed', 0)}"
            )
            return 1
        print(
            f"✅ 知识图谱更新完成: {args.new_notes} "
            f"(新增/替换 {result.get('inserted', 0)}，跳过 {result.get('skipped', 0)})"
        )
        return 0
    except Exception as e:
        print(f"❌ 更新失败: {e}")
        return 1


def _cmd_qa(args, logger, kg_runtime=None) -> int:
    from extensions.knowledge_graph.qa_system import QASystem

    logger.info(f"知识库问答: {args.subject}")
    print(f"\n💬 问答模式: {args.subject}")

    try:
        kg_runtime = kg_runtime or {}
        model_config = kg_runtime.get("llm", {})
        qa_system = QASystem(
            api_key=model_config.get("api_key", ""),
            model=model_config.get("name", "qwen-plus"),
            base_url=model_config.get("base_url"),
            runtime_config={"knowledge_graph": kg_runtime},
        )
        print(f"问题: {args.qa}")
        print("正在查询...")
        result = qa_system.ask(question=args.qa, subject=args.subject, use_tool=True)
        print(f"\n📝 答案:")
        print(result['answer'])
        if result.get('sources'):
            print(f"\n📚 来源: {result['sources']}")
        print(f"检索支持度: {result['support_score']:.2f}")
        if not result.get("supported"):
            print("⚠️  当前答案没有可验证的知识库检索证据")
            return 1
        return 0
    except Exception as e:
        print(f"❌ 问答失败: {e}")
        return 1


def _cmd_qa_interactive(args, logger, kg_runtime=None) -> int:
    from extensions.knowledge_graph.qa_system import QASystem

    logger.info(f"启动交互式问答: {args.subject}")
    print(f"\n💬 交互式问答模式: {args.subject}")
    print("输入 'quit' 或 'exit' 退出\n")

    try:
        kg_runtime = kg_runtime or {}
        model_config = kg_runtime.get("llm", {})
        qa_system = QASystem(
            api_key=model_config.get("api_key", ""),
            model=model_config.get("name", "qwen-plus"),
            base_url=model_config.get("base_url"),
            runtime_config={"knowledge_graph": kg_runtime},
        )
        while True:
            question = input("❓ 你的问题: ").strip()
            if question.lower() in ['quit', 'exit', 'q']:
                print("再见! 👋")
                break
            if not question:
                continue
            print("正在查询...")
            result = qa_system.ask(question=question, subject=args.subject, use_tool=True)
            print(f"\n📝 答案:")
            print(result['answer'])
            if result.get('sources'):
                print(f"\n📚 来源: {result['sources']}")
            print(f"检索支持度: {result['support_score']:.2f}")
            if not result.get("supported"):
                print("⚠️  当前答案没有可验证的知识库检索证据")
            print()
        return 0
    except KeyboardInterrupt:
        print("\n\n再见! 👋")
        return 0
    except Exception as e:
        print(f"❌ 问答失败: {e}")
        return 1


def _cmd_generate_mindmap(args, logger) -> int:
    from extensions.mindmap.mindmap_generator import MindmapGenerator
    from extensions.mindmap.visualizer import MindmapVisualizer

    logger.info(f"生成笔记目录思维导图 (Experimental): {args.subject}")
    print(f"\n🗺️ 生成笔记目录思维导图 (Experimental): {args.subject}")

    if args.level != "subject":
        print("❌ --level chapter 尚未实现；当前只支持 subject")
        return 1

    try:
        notes_dir = args.input if args.input else os.path.join(args.output, "notes")
        G = _build_mindmap_from_notes(notes_dir, args.subject)
        if len(G.nodes) <= 1:
            print(f"❌ 没有可用的 *_笔记.md: {notes_dir}")
            return 1

        generator = MindmapGenerator()
        output_dir = os.path.join(args.output, "mindmaps")
        os.makedirs(output_dir, exist_ok=True)

        if args.mindmap_format == 'html':
            visualizer = MindmapVisualizer()
            output_path = os.path.join(output_dir, f"{args.subject}_mindmap.html")
            visualizer.render_interactive(
                G, output_path, title=f"{args.subject} 笔记目录"
            )
        else:
            content = generator.generate_from_graph(
                G, format=args.mindmap_format, title=f"{args.subject} 笔记目录"
            )
            output_path = os.path.join(output_dir, f"{args.subject}_mindmap.md")
            generator.save_mindmap(content, output_path, format=args.mindmap_format)

        print(f"✅ 思维导图已生成: {output_path}")
        return 0
    except Exception as e:
        print(f"❌ 生成失败: {e}")
        return 1


def _cmd_kb_info(args, logger, kb_manager) -> int:
    logger.info(f"查看知识库信息: {args.subject}")
    print(f"\n📊 知识库信息: {args.subject}\n")

    try:
        info = kb_manager.get_kb_info(args.subject)
        if info and info.get('status') != 'unknown':
            print(f"学科名称: {info['subject_name']}")
            print(f"描述: {info['description']}")
            print(f"实体数: {info.get('num_entities', 'N/A')}")
            print(f"关系数: {info.get('num_relations', 'N/A')}")
            print(f"文档数: {info.get('num_documents', 'N/A')}")
            print(f"创建时间: {info.get('created_at', 'N/A')}")
            print(f"更新时间: {info.get('updated_at', 'N/A')}")
        else:
            print(f"⚠️  知识库不存在或未初始化")
            return 1
        return 0
    except Exception as e:
        print(f"❌ 获取信息失败: {e}")
        return 1


def run_kg_commands(args, logger, runtime_config=None):
    from extensions.knowledge_graph.kb_manager import KnowledgeBaseManager

    if not args.subject:
        print("❌ 错误: 知识图谱功能需要指定 --subject 参数")
        return 1

    runtime_config = runtime_config or {}
    kb_manager = None
    if args.build_kg or args.update_kg or args.kb_info:
        kb_manager = KnowledgeBaseManager(
            runtime_config={"knowledge_graph": runtime_config}
        )

    if args.build_kg:
        return _cmd_build_kg(args, logger, kb_manager)
    elif args.update_kg:
        return _cmd_update_kg(args, logger, kb_manager)
    elif args.qa:
        return _cmd_qa(args, logger, runtime_config)
    elif args.qa_interactive:
        return _cmd_qa_interactive(args, logger, runtime_config)
    elif args.generate_mindmap:
        return _cmd_generate_mindmap(args, logger)
    elif args.kb_info:
        return _cmd_kb_info(args, logger, kb_manager)
    return 0


def main():
    check_dependencies()
    # 创建解析器
    parser = create_parser()
    args = parser.parse_args()
    
    # 加载配置
    try:
        config = ConfigManager(args.config)
    except Exception as e:
        print(f"❌ 加载配置失败: {e}")
        return 1
    
    # 仅验证配置
    if args.validate_config:
        is_valid, errors = config.validate()
        if is_valid:
            print("✅ 配置验证通过")
            config.display()
            return 0
        else:
            print("❌ 配置验证失败:")
            for error in errors:
                print(f"  • {error}")
            return 1
    
    # 检查是否是知识图谱命令
    kg_commands = ['build_kg', 'update_kg', 'qa', 'qa_interactive', 'generate_mindmap', 'kb_info']
    is_kg_command = any(getattr(args, cmd, False) for cmd in kg_commands)
    
    # 知识图谱命令不需要验证输入目录
    if not is_kg_command:
        # 验证输入
        if not validate_inputs(args):
            return 1

    # 单文件模式能力预检；大 PDF 只提示，不再无条件自动切换。
    if args.single_file and not is_kg_command and args.stage == 'all':
        capable, reasons = PaddleOCRAdapter.check_capability()
        if not capable:
            print("❌ 无法启用 --single-file，PaddleOCR 能力预检失败:")
            for reason in reasons:
                print(f"  - {reason}")
            return 1
    elif not is_kg_command and args.stage == 'all':
        maybe_offer_single_file_mode(args)

    # 初始化日志
    if not args.no_log:
        logger = get_logger(
            name="Pipeline",
            log_dir=args.log_dir,
            console_output=args.verbose and not args.quiet
        )
    else:
        logger = get_logger(console_output=args.verbose and not args.quiet)
    
    # 显示启动信息
    if args.verbose and not args.quiet:
        print("\n" + "="*60)
        print(f"AI 课程笔记生成 Pipeline v{__version__}")
        print("="*60)
        print(f"输入目录: {args.input}")
        print(f"输出目录: {args.output}")
        print(f"执行阶段: {args.stage}")
        print(f"提示词版本: {args.prompt_version}")
        print(f"断点续传: {'开启' if (not args.no_skip if args.no_skip else args.skip_existing) else '关闭'}")
        print("="*60 + "\n")
    
    # 运行命令
    try:
        # 如果是知识图谱命令，运行KG命令
        if is_kg_command:
            needs_model = any(
                getattr(args, command, False)
                for command in ('build_kg', 'update_kg', 'qa', 'qa_interactive')
            )
            if needs_model:
                config.apply_kg_llm_overrides(
                    model=args.model,
                    endpoint=args.endpoint,
                    provider=args.provider,
                )
                is_valid, config_errors = config.validate_knowledge_graph()
                if not is_valid:
                    for error in config_errors:
                        logger.error(f"模型配置无效: {error}")
                    return 1
            return_code = run_kg_commands(
                args, logger, config.get_knowledge_graph_runtime()
            )
        else:
            # 否则运行Pipeline
            return_code = run_pipeline(args, config, logger)
        
        if return_code == 0 and args.verbose and not args.quiet:
            print("\n✨ 任务完成!\n")
        
        return return_code
        
    except KeyboardInterrupt:
        logger.warning("用户中断执行")
        print("\n\n⚠️  执行已中断\n")
        return 130
    
    except Exception as e:
        logger.error(f"发生未预期的错误: {str(e)}")
        print(f"\n❌ 错误: {str(e)}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
