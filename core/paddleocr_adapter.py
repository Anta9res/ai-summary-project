"""
PaddleOCR 文档解析适配器

封装 PaddleOCR skill 的 vl_caller.py 调用，提供：
  - 分批调用（每批 ≤100 页）
  - 缓存管理（{pdf_name}_paddleocr_full.json）
  - 结果合并（多批 markdown 拼接）
"""
import json
import hashlib
import importlib.util
import os
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Optional, List

from utils.file_utils import atomic_write_text


@dataclass
class ParseResult:
    """PaddleOCR 解析结果"""
    success: bool
    markdown_text: str = ""
    raw_json: dict = field(default_factory=dict)
    error: Optional[str] = None


class PaddleOCRAdapter:
    """PaddleOCR 文档解析适配器"""

    SKILL_DIR = os.path.join(os.path.expanduser("~"), ".claude", "skills", "paddleocr-doc-parsing")
    CACHE_SCHEMA_VERSION = 1

    def __init__(self, skill_dir: str = None):
        self.skill_dir = (
            skill_dir
            or os.environ.get("PADDLEOCR_SKILL_DIR")
            or self.SKILL_DIR
        )
        self.api_url = os.environ.get("PADDLEOCR_DOC_PARSING_API_URL", "")
        self.access_token = os.environ.get("PADDLEOCR_ACCESS_TOKEN", "")

    @classmethod
    def check_capability(cls):
        """检查显式单文件模式所需的 skill、依赖和凭据。"""
        skill_dir = os.environ.get("PADDLEOCR_SKILL_DIR") or cls.SKILL_DIR
        missing = []
        for script_name in ("vl_caller.py", "split_pdf.py"):
            script_path = os.path.join(skill_dir, "scripts", script_name)
            if not os.path.isfile(script_path):
                missing.append(f"缺少 PaddleOCR skill 脚本: {script_path}")
        if importlib.util.find_spec("pypdfium2") is None:
            missing.append("缺少 Python 依赖: pypdfium2")
        if not os.environ.get("PADDLEOCR_DOC_PARSING_API_URL"):
            missing.append("缺少环境变量: PADDLEOCR_DOC_PARSING_API_URL")
        if not os.environ.get("PADDLEOCR_ACCESS_TOKEN"):
            missing.append("缺少环境变量: PADDLEOCR_ACCESS_TOKEN")
        return not missing, missing

    def parse_pdf(self, pdf_path: str) -> ParseResult:
        """
        解析 PDF，返回结构化结果。

        1. 检查缓存 {pdf_dir}/{pdf_name}_paddleocr_full.json
        2. 缓存命中 → 反序列化还原 ParseResult（含 prunedResult）
        3. 缓存未命中：
           a. 若 PDF ≤100 页：一次调用 vl_caller.py
           b. 若 PDF >100 页：用 split_pdf.py 分批，多次调用，合并结果
           c. 写入完整 JSON 缓存到 PDF 所在目录
        """
        pdf_path = os.path.abspath(pdf_path)
        pdf_dir = os.path.dirname(pdf_path)
        pdf_name = os.path.splitext(os.path.basename(pdf_path))[0]
        cache_path = os.path.join(pdf_dir, f"{pdf_name}_paddleocr_full.json")
        source_fingerprint = self._source_fingerprint(pdf_path)

        if os.path.exists(cache_path):
            try:
                with open(cache_path, 'r', encoding='utf-8') as f:
                    cache_data = json.load(f)
                if (
                    cache_data.get('schema_version') == self.CACHE_SCHEMA_VERSION
                    and cache_data.get('source') == source_fingerprint
                    and isinstance(cache_data.get('payload'), dict)
                ):
                    raw_json = cache_data['payload']
                    markdown_text = self._extract_markdown(raw_json)
                    if markdown_text.strip():
                        return ParseResult(
                            success=True,
                            markdown_text=markdown_text,
                            raw_json=raw_json,
                        )
            except (
                json.JSONDecodeError, KeyError, TypeError,
                AttributeError, OSError
            ):
                pass

        total_pages = self._get_total_pages(pdf_path)

        if total_pages <= 100:
            raw_json = self._call_vl_caller(pdf_path)
        else:
            raw_json = self._parse_large_pdf(pdf_path, total_pages, pdf_dir)

        if raw_json is None:
            return ParseResult(success=False, error="PaddleOCR API 调用失败")

        markdown_text = self._extract_markdown(raw_json)
        if not markdown_text.strip():
            return ParseResult(
                success=False,
                error="PaddleOCR 返回空内容，未写入缓存",
            )

        try:
            cache_data = {
                'schema_version': self.CACHE_SCHEMA_VERSION,
                'source': source_fingerprint,
                'payload': raw_json,
            }
            atomic_write_text(
                cache_path,
                json.dumps(cache_data, ensure_ascii=False, indent=2),
            )
        except OSError:
            pass

        return ParseResult(success=True, markdown_text=markdown_text, raw_json=raw_json)

    @staticmethod
    def _source_fingerprint(pdf_path: str) -> dict:
        digest = hashlib.sha256()
        with open(pdf_path, 'rb') as pdf_file:
            for chunk in iter(lambda: pdf_file.read(1024 * 1024), b''):
                digest.update(chunk)
        return {
            'sha256': digest.hexdigest(),
            'size': os.path.getsize(pdf_path),
        }

    def _get_total_pages(self, pdf_path: str) -> int:
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(pdf_path)
        total = len(pdf)
        pdf.close()
        return total

    def _call_vl_caller(self, file_path: str) -> Optional[dict]:
        vl_caller = os.path.join(self.skill_dir, "scripts", "vl_caller.py")
        scripts_dir = os.path.join(self.skill_dir, "scripts")

        env = self._subprocess_env(include_paddle_credentials=True)

        try:
            proc = subprocess.run(
                [sys.executable, vl_caller, "--file-path", file_path, "--stdout", "--pretty"],
                capture_output=True, text=True, encoding='utf-8',
                env=env, timeout=300,
                cwd=scripts_dir
            )
            if proc.returncode != 0:
                print(
                    f"PaddleOCR 调用失败 (exit={proc.returncode})",
                    file=sys.stderr,
                )
                return None
            return json.loads(proc.stdout)
        except subprocess.TimeoutExpired:
            print("PaddleOCR API 超时 (>300秒)", file=sys.stderr)
            return None
        except json.JSONDecodeError as e:
            print(f"PaddleOCR 返回 JSON 解析失败: {type(e).__name__}", file=sys.stderr)
            return None

    def _subprocess_env(self, include_paddle_credentials: bool) -> dict:
        allowed_env = {
            'PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP',
            'HOME', 'USERPROFILE', 'SSL_CERT_FILE', 'REQUESTS_CA_BUNDLE',
            'HTTP_PROXY', 'HTTPS_PROXY', 'NO_PROXY',
            'PYTHONPATH', 'PYTHONIOENCODING', 'PYTHONUTF8',
        }
        env = {
            key: value for key, value in os.environ.items()
            if key.upper() in allowed_env
        }
        if include_paddle_credentials:
            env["PADDLEOCR_DOC_PARSING_API_URL"] = self.api_url
            env["PADDLEOCR_ACCESS_TOKEN"] = self.access_token
        return env

    def _parse_large_pdf(self, pdf_path: str, total_pages: int, cache_dir: str) -> Optional[dict]:
        split_pdf_script = os.path.join(self.skill_dir, "scripts", "split_pdf.py")
        batch_size = 100
        all_results = []

        for start_page in range(1, total_pages + 1, batch_size):
            end_page = min(start_page + batch_size - 1, total_pages)
            pages_spec = f"{start_page}-{end_page}"
            batch_pdf = os.path.join(cache_dir, f"_paddleocr_batch_{start_page}_{end_page}.pdf")

            try:
                proc = subprocess.run(
                    [sys.executable, split_pdf_script, pdf_path, batch_pdf, "--pages", pages_spec],
                    capture_output=True, text=True, encoding='utf-8',
                    env=self._subprocess_env(include_paddle_credentials=False),
                    timeout=60
                )
                if proc.returncode != 0:
                    print(
                        f"PDF 切分失败: {pages_spec} (exit={proc.returncode})",
                        file=sys.stderr,
                    )
                    return None

                if not os.path.exists(batch_pdf):
                    print(f"PDF 切分失败: {pages_spec}", file=sys.stderr)
                    return None

                result = self._call_vl_caller(batch_pdf)
            finally:
                try:
                    os.remove(batch_pdf)
                except OSError:
                    pass

            if result is None:
                print(f"批次 {pages_spec} 解析失败", file=sys.stderr)
                return None

            if not self._extract_markdown(result).strip():
                print(f"批次 {pages_spec} 返回空内容", file=sys.stderr)
                return None

            all_results.append(result)

        if not all_results:
            return None

        return self._merge_batch_results(all_results)

    def _merge_batch_results(self, all_results: List[dict]) -> dict:
        if len(all_results) == 1:
            return all_results[0]

        merged = dict(all_results[0])
        merged_layouts = list(self._get_layouts(merged))

        for result in all_results[1:]:
            merged_layouts.extend(self._get_layouts(result))

        # 写入正确的嵌套路径：result.result.layoutParsingResults
        if "result" not in merged:
            merged["result"] = {}
        if "result" not in merged["result"]:
            merged["result"]["result"] = {}
        merged["result"]["result"]["layoutParsingResults"] = merged_layouts

        merged_texts = [merged.get("text", "")]
        for result in all_results[1:]:
            merged_texts.append(result.get("text", ""))
        merged["text"] = "\n\n".join(filter(None, merged_texts))

        return merged

    @staticmethod
    def _get_layouts(raw_json: dict) -> list:
        """从 PaddleOCR JSON 提取 layout 列表，兼容两层嵌套结构。"""
        result = raw_json.get("result", {})
        # 优先：result.result.layoutParsingResults
        inner = result.get("result", {})
        layouts = inner.get("layoutParsingResults", [])
        if layouts:
            return layouts
        # 回退：result.layoutParsingResults
        return result.get("layoutParsingResults", [])

    @staticmethod
    def _extract_markdown(raw_json: dict) -> str:
        layouts = PaddleOCRAdapter._get_layouts(raw_json)
        parts = []
        for layout in layouts:
            md = layout.get("markdown", {}).get("text", "")
            if md:
                parts.append(md)
        return "\n\n".join(parts)
