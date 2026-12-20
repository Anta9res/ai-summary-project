"""Pipeline public contract tests using a fake external LLM boundary."""

import os
import json

from core.pipeline import Pipeline
from core.paddleocr_adapter import ParseResult


class FailingExtractionClient:
    @staticmethod
    def extract_content_from_pdf(*args, **kwargs):
        return None, None


class PartialExtractionClient:
    @staticmethod
    def extract_content_from_pdf(pdf_path, save_path, **kwargs):
        if pdf_path.endswith("02-bad.pdf"):
            return None, None
        content = "## 第一章\n\n" + "课程内容。" * 120
        with open(save_path, "w", encoding="utf-8") as output:
            output.write(content)
        return save_path, save_path

    @staticmethod
    def process_text_direct(*args, **kwargs):
        note = (
            "## 第一章 课程主题\n\n"
            "### ⭐⭐⭐ 核心知识\n\n"
            "💡 重点总结\n\n"
            "🔗 章节关联\n\n"
            + "有效复习内容。" * 120
        )
        return True, note, None


class FailingGenerationClient:
    @staticmethod
    def process_text_direct(*args, **kwargs):
        return False, "模拟模型失败", None


class FakePaddleOCRAdapter:
    def parse_pdf(self, pdf_path):
        markdown = "## 第一章 测试\n\n" + "章节正文。" * 80
        raw_json = {
            "result": {
                "result": {
                    "layoutParsingResults": [
                        {
                            "markdown": {"text": markdown},
                            "prunedResult": {
                                "parsing_res_list": [
                                    {
                                        "block_label": "paragraph_title",
                                        "block_content": "第一章 测试",
                                    }
                                ]
                            },
                        }
                    ]
                }
            }
        }
        return ParseResult(success=True, markdown_text=markdown, raw_json=raw_json)


REQUIRED_RESULT_KEYS = {
    "success",
    "status",
    "total",
    "usable",
    "failed",
    "skipped",
    "warnings",
    "artifacts",
    "total_time",
    "completed_stages",
    "failed_files",
}


def assert_result_schema(result):
    assert REQUIRED_RESULT_KEYS <= result.keys()
    assert result["status"] in {"success", "partial", "failed"}
    assert result["success"] is (result["status"] == "success")


def test_full_pipeline_fails_when_no_input_can_be_parsed(tmp_path):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    (input_dir / "01-lecture.pdf").write_bytes(b"not-a-real-pdf")

    pipeline = Pipeline(
        FailingExtractionClient,
        config={
            "model": {
                "api_key": "test-key",
                "name": "test-model",
                "base_url": "https://example.invalid/v1",
            }
        },
    )

    result = pipeline.run_full_pipeline(
        input_dir=str(input_dir),
        output_base=str(output_dir),
        verbose=False,
        skip_existing=False,
    )

    assert result["success"] is False
    assert result["status"] == "failed"
    assert result["pdf_parsed"] == 0
    assert result["notes_generated"] == 0
    assert not (output_dir / "完整复习笔记.md").exists()
    assert_result_schema(result)
    manifest = json.loads(
        (output_dir / "run_manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["status"] == "failed"


def test_full_pipeline_returns_failed_result_when_output_setup_raises(
    tmp_path, monkeypatch
):
    input_dir = tmp_path / "input"
    input_dir.mkdir()
    pipeline = Pipeline(FailingExtractionClient, config={"model": {}})

    def fail_makedirs(*args, **kwargs):
        raise OSError("simulated output setup failure")

    monkeypatch.setattr(os, "makedirs", fail_makedirs)

    result = pipeline.run_full_pipeline(
        input_dir=str(input_dir),
        output_base=str(tmp_path / "output"),
        verbose=False,
    )

    assert result["status"] == "failed"
    assert "simulated output setup failure" in result["error"]
    assert_result_schema(result)


def test_full_pipeline_keeps_good_notes_but_does_not_integrate_partial_run(tmp_path):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    output_dir.mkdir()
    existing_complete = output_dir / "完整复习笔记.md"
    existing_complete.write_text("上一次完整运行的内容", encoding="utf-8")
    (input_dir / "01-good.pdf").write_bytes(b"good")
    (input_dir / "02-bad.pdf").write_bytes(b"bad")

    pipeline = Pipeline(
        PartialExtractionClient,
        config={
            "model": {
                "api_key": "test-key",
                "name": "test-model",
                "base_url": "https://example.invalid/v1",
            }
        },
    )

    result = pipeline.run_full_pipeline(
        input_dir=str(input_dir),
        output_base=str(output_dir),
        verbose=False,
        skip_existing=False,
    )

    assert result["success"] is False
    assert result["status"] == "partial"
    assert result["pdf_parsed"] == 1
    assert result["notes_generated"] == 1
    assert (output_dir / "notes" / "01-good_笔记.md").exists()
    assert existing_complete.read_text(encoding="utf-8") == "上一次完整运行的内容"
    assert_result_schema(result)
    manifest = json.loads(
        (output_dir / "run_manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["status"] == "partial"
    assert str(output_dir / "notes" / "01-good_笔记.md") in manifest["artifacts"]
    assert "error" not in manifest
    assert "非 DashScope" not in json.dumps(manifest, ensure_ascii=False)
    assert manifest["error_kind"] == "partial_failure"


def test_full_pipeline_integrates_only_complete_run(tmp_path):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    stale_notes = output_dir / "notes"
    stale_notes.mkdir(parents=True)
    (stale_notes / "已删除课件_笔记.md").write_text(
        "## 旧笔记\n\n不应进入当前聚合。", encoding="utf-8"
    )
    (input_dir / "01-good.pdf").write_bytes(b"good")

    pipeline = Pipeline(
        PartialExtractionClient,
        config={
            "model": {
                "api_key": "test-key",
                "name": "test-model",
                "base_url": "https://example.invalid/v1",
            }
        },
    )

    result = pipeline.run_full_pipeline(
        input_dir=str(input_dir),
        output_base=str(output_dir),
        verbose=False,
        skip_existing=False,
    )

    assert result["success"] is True
    assert result["status"] == "success"
    assert result["pdf_parsed"] == 1
    assert result["notes_generated"] == 1
    assert (output_dir / "完整复习笔记.md").exists()
    merged = (output_dir / "完整复习笔记.md").read_text(encoding="utf-8")
    assert "不应进入当前聚合" not in merged
    assert_result_schema(result)


def test_single_file_pipeline_reports_generation_failure_without_integrating(tmp_path):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    (input_dir / "book.pdf").write_bytes(b"pdf")

    pipeline = Pipeline(
        FailingGenerationClient,
        config={
            "model": {
                "api_key": "test-key",
                "name": "test-model",
                "base_url": "https://example.invalid/v1",
            }
        },
        paddleocr_adapter_factory=FakePaddleOCRAdapter,
    )

    result = pipeline.run_single_file_pipeline(
        input_dir=str(input_dir),
        output_base=str(output_dir),
        verbose=False,
        skip_existing=False,
    )

    assert result["success"] is False
    assert result["status"] == "failed"
    assert result["notes_generated"] == 0
    assert not (output_dir / "完整复习笔记.md").exists()
    assert_result_schema(result)


def test_single_file_pipeline_returns_failed_status_without_pdf(tmp_path):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    pipeline = Pipeline(FailingGenerationClient, config={"model": {}})

    result = pipeline.run_single_file_pipeline(
        input_dir=str(input_dir),
        output_base=str(output_dir),
        verbose=False,
    )

    assert result["success"] is False
    assert result["status"] == "failed"
    assert "PDF" in result["error"]
    assert_result_schema(result)


def test_single_file_pipeline_returns_failed_result_when_integration_raises(tmp_path):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    (input_dir / "book.pdf").write_bytes(b"pdf")
    pipeline = Pipeline(
        PartialExtractionClient,
        config={
            "model": {
                "api_key": "test-key",
                "name": "test-model",
                "base_url": "https://example.invalid/v1",
            }
        },
        paddleocr_adapter_factory=FakePaddleOCRAdapter,
    )

    class BoomIntegrator:
        def integrate_all(self, **kwargs):
            raise OSError("simulated disk full")

    pipeline.integrator = BoomIntegrator()

    result = pipeline.run_single_file_pipeline(
        input_dir=str(input_dir),
        output_base=str(output_dir),
        verbose=False,
        skip_existing=False,
    )

    assert result["success"] is False
    assert result["status"] == "failed"
    assert "simulated disk full" in result["error"]
    assert_result_schema(result)


def test_single_file_pipeline_partial_keeps_previous_aggregate_set(
    tmp_path, monkeypatch
):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    notes_dir = output_dir / "notes"
    input_dir.mkdir()
    notes_dir.mkdir(parents=True)
    (input_dir / "book.pdf").write_bytes(b"pdf")
    old_files = {
        output_dir / "完整复习笔记.md": "旧完整笔记",
        output_dir / "笔记索引.md": "旧索引",
        notes_dir / "README.md": "旧说明",
    }
    for path, content in old_files.items():
        path.write_text(content, encoding="utf-8")
    pipeline = Pipeline(FailingGenerationClient, config={"model": {}})
    monkeypatch.setattr(
        pipeline,
        "_run_paddleocr_stage",
        lambda *args, **kwargs: {
            "success": True,
            "chapter_count": 2,
            "text_list_override": [],
        },
    )
    monkeypatch.setattr(
        pipeline,
        "_run_generate_stage",
        lambda **kwargs: {
            "total": 2,
            "success": 1,
            "failed": 1,
            "skipped": 0,
            "usable_files": [str(notes_dir / "第一章_笔记.md")],
            "failed_files": [(2, "模拟失败")],
        },
    )

    result = pipeline.run_single_file_pipeline(
        input_dir=str(input_dir),
        output_base=str(output_dir),
        verbose=False,
    )

    assert result["status"] == "partial"
    assert_result_schema(result)
    for path, content in old_files.items():
        assert path.read_text(encoding="utf-8") == content


def test_single_file_pipeline_success_uses_common_result_schema(tmp_path):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    (input_dir / "book.pdf").write_bytes(b"pdf")
    pipeline = Pipeline(
        PartialExtractionClient,
        config={
            "model": {
                "api_key": "test-key",
                "name": "test-model",
                "base_url": "https://example.invalid/v1",
            }
        },
        paddleocr_adapter_factory=FakePaddleOCRAdapter,
    )

    result = pipeline.run_single_file_pipeline(
        input_dir=str(input_dir),
        output_base=str(output_dir),
        verbose=False,
        skip_existing=False,
    )

    assert result["status"] == "success"
    assert_result_schema(result)
    assert len(result["artifacts"]) == 5
    assert result["run_manifest"] in result["artifacts"]
    manifest = json.loads(
        (output_dir / "run_manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["schema_version"] == 1
    assert manifest["status"] == "success"
    assert manifest["success"] is True
    assert result["run_manifest"] in manifest["artifacts"]
    assert manifest["usage"] == {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
    }
    assert manifest["estimated_cost"] is None
