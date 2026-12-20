"""NoteGenerator public contract tests."""

import os
import json
from types import SimpleNamespace

import pytest

from core.note_generator import NoteGenerator
from core.post_processor import PostProcessor


class MissingStructureClient:
    @staticmethod
    def process_text_direct(*args, **kwargs):
        return True, "没有任何 Markdown 章节标题。" * 80, None


class WarningOnlyClient:
    @staticmethod
    def process_text_direct(*args, **kwargs):
        return True, "## 第一章\n\n简短但有结构的内容。", None


class ProviderRoutingClient:
    file_calls = 0
    direct_calls = 0

    @classmethod
    def process_text_file(cls, *args, **kwargs):
        cls.file_calls += 1
        return True, "## 第一章\n\nDashScope 文件模式。", None

    @classmethod
    def process_text_direct(cls, *args, **kwargs):
        cls.direct_calls += 1
        return True, "## 第一章\n\n直接模式。", None


class UsageReportingClient:
    @staticmethod
    def process_text_direct(*args, **kwargs):
        kwargs["result_callback"](
            SimpleNamespace(usage={
                "prompt_tokens": 100,
                "completion_tokens": 50,
                "total_tokens": 150,
            })
        )
        return True, "## 第一章\n\n带 usage 的正文。", None


def test_generate_single_note_does_not_publish_blocked_content(tmp_path):
    raw_text = tmp_path / "lecture.md"
    output = tmp_path / "notes" / "lecture_笔记.md"
    raw_text.write_text("原始课程内容", encoding="utf-8")
    generator = NoteGenerator(
        MissingStructureClient,
        post_processor=PostProcessor(),
        api_key="test-key",
        model_config={
            "name": "test-model",
            "base_url": "https://example.invalid/v1",
        },
    )

    success, error = generator.generate_single_note(
        pdf_path=str(raw_text),
        raw_text_path=str(raw_text),
        output_path=str(output),
        verbose=False,
    )

    assert success is False
    assert "质量检查" in error
    assert not output.exists()


def test_generate_single_note_publishes_content_with_warnings(tmp_path):
    raw_text = tmp_path / "lecture.md"
    output = tmp_path / "notes" / "lecture_笔记.md"
    raw_text.write_text("原始课程内容", encoding="utf-8")
    generator = NoteGenerator(
        WarningOnlyClient,
        post_processor=PostProcessor(),
        api_key="test-key",
        model_config={
            "name": "test-model",
            "base_url": "https://example.invalid/v1",
        },
    )

    success, error = generator.generate_single_note(
        pdf_path=str(raw_text),
        raw_text_path=str(raw_text),
        output_path=str(output),
        verbose=False,
    )

    assert success is True
    assert error is None
    assert "FORMAT_CHECK_PASSED" in output.read_text(encoding="utf-8")


def test_generate_single_note_preserves_previous_note_when_publish_fails(
    tmp_path, monkeypatch
):
    raw_text = tmp_path / "lecture.md"
    output = tmp_path / "notes" / "lecture_笔记.md"
    raw_text.write_text("原始课程内容", encoding="utf-8")
    output.parent.mkdir()
    output.write_text("旧版完整笔记", encoding="utf-8")
    generator = NoteGenerator(
        WarningOnlyClient,
        post_processor=PostProcessor(),
        api_key="test-key",
        model_config={
            "name": "test-model",
            "base_url": "https://example.invalid/v1",
        },
    )

    def fail_replace(source, destination):
        raise OSError("simulated disk failure")

    monkeypatch.setattr(os, "replace", fail_replace)

    success, error = generator.generate_single_note(
        pdf_path=str(raw_text),
        raw_text_path=str(raw_text),
        output_path=str(output),
        verbose=False,
    )

    assert success is False
    assert "simulated disk failure" in error
    assert output.read_text(encoding="utf-8") == "旧版完整笔记"
    assert list(output.parent.glob(".lecture_笔记.md.*.tmp")) == []


def test_process_batch_regenerates_existing_note_that_fails_current_gate(tmp_path):
    pdf_dir = tmp_path / "pdfs"
    raw_dir = tmp_path / "raw"
    notes_dir = tmp_path / "notes"
    pdf_dir.mkdir()
    raw_dir.mkdir()
    notes_dir.mkdir()
    (pdf_dir / "第1讲.pdf").write_bytes(b"fake-pdf")
    (raw_dir / "第1讲_提取文本.md").write_text("原始正文", encoding="utf-8")
    output = notes_dir / "第1讲_笔记.md"
    output.write_text("旧的截断空壳", encoding="utf-8")
    generator = NoteGenerator(
        WarningOnlyClient,
        post_processor=PostProcessor(),
        api_key="test-key",
        model_config={
            "name": "test-model",
            "base_url": "https://example.invalid/v1",
        },
    )

    result = generator.process_batch(
        pdf_list=[("第1讲.pdf", 1)],
        pdf_dir=str(pdf_dir),
        output_dir=str(notes_dir),
        raw_texts_dir=str(raw_dir),
        skip_existing=True,
        verbose=False,
    )

    assert result["success"] == 1
    assert result["skipped"] == 0
    assert result["usable_files"] == [str(output)]
    assert "FORMAT_CHECK_PASSED" in output.read_text(encoding="utf-8")


def test_process_batch_reports_valid_skipped_note_as_usable(tmp_path):
    pdf_dir = tmp_path / "pdfs"
    notes_dir = tmp_path / "notes"
    pdf_dir.mkdir()
    notes_dir.mkdir()
    (pdf_dir / "第1讲.pdf").write_bytes(b"fake-pdf")
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    (raw_dir / "第1讲_提取文本.md").write_text("原始正文", encoding="utf-8")
    output = notes_dir / "第1讲_笔记.md"
    generator = NoteGenerator(
        WarningOnlyClient,
        post_processor=PostProcessor(),
        api_key="test-key",
        model_config={
            "name": "test-model",
            "base_url": "https://example.invalid/v1",
        },
    )

    first = generator.process_batch(
        pdf_list=[("第1讲.pdf", 1)],
        pdf_dir=str(pdf_dir),
        output_dir=str(notes_dir),
        raw_texts_dir=str(raw_dir),
        skip_existing=False,
        verbose=False,
    )
    result = generator.process_batch(
        pdf_list=[("第1讲.pdf", 1)],
        pdf_dir=str(pdf_dir),
        output_dir=str(notes_dir),
        raw_texts_dir=str(raw_dir),
        skip_existing=True,
        verbose=False,
    )

    assert first["success"] == 1
    assert result["success"] == 0
    assert result["skipped"] == 1
    assert result["usable_files"] == [str(output)]


def test_process_batch_regenerates_when_source_text_changes(tmp_path):
    pdf_dir = tmp_path / "pdfs"
    raw_dir = tmp_path / "raw"
    notes_dir = tmp_path / "notes"
    pdf_dir.mkdir()
    raw_dir.mkdir()
    notes_dir.mkdir()
    (pdf_dir / "第1讲.pdf").write_bytes(b"fake-pdf")
    raw_text = raw_dir / "第1讲_提取文本.md"
    raw_text.write_text("第一版正文", encoding="utf-8")
    generator = NoteGenerator(
        WarningOnlyClient,
        post_processor=PostProcessor(),
        api_key="test-key",
        model_config={
            "name": "test-model",
            "base_url": "https://example.invalid/v1",
        },
    )

    first = generator.process_batch(
        pdf_list=[("第1讲.pdf", 1)],
        pdf_dir=str(pdf_dir),
        output_dir=str(notes_dir),
        raw_texts_dir=str(raw_dir),
        skip_existing=True,
        verbose=False,
    )
    raw_text.write_text("第二版正文", encoding="utf-8")
    second = generator.process_batch(
        pdf_list=[("第1讲.pdf", 1)],
        pdf_dir=str(pdf_dir),
        output_dir=str(notes_dir),
        raw_texts_dir=str(raw_dir),
        skip_existing=True,
        verbose=False,
    )

    assert first["success"] == 1
    assert second["success"] == 1
    assert second["skipped"] == 0
    assert (notes_dir / "第1讲_笔记.md.meta.json").exists()


def test_note_cache_rejects_tampered_but_structured_artifact(tmp_path):
    pdf_dir = tmp_path / "pdfs"
    raw_dir = tmp_path / "raw"
    notes_dir = tmp_path / "notes"
    pdf_dir.mkdir()
    raw_dir.mkdir()
    notes_dir.mkdir()
    (pdf_dir / "第1讲.pdf").write_bytes(b"fake-pdf")
    (raw_dir / "第1讲_提取文本.md").write_text("原始正文", encoding="utf-8")
    generator = NoteGenerator(
        WarningOnlyClient,
        post_processor=PostProcessor(),
        api_key="test-key",
        model_config={
            "name": "test-model",
            "base_url": "https://example.invalid/v1",
        },
    )
    generator.process_batch(
        [("第1讲.pdf", 1)], str(pdf_dir), str(notes_dir),
        raw_texts_dir=str(raw_dir), verbose=False
    )
    output = notes_dir / "第1讲_笔记.md"
    output.write_text(
        "<!-- FORMAT_CHECK_PASSED -->\n## 第一章\n\n被替换但仍有结构。",
        encoding="utf-8",
    )

    result = generator.process_batch(
        [("第1讲.pdf", 1)], str(pdf_dir), str(notes_dir),
        raw_texts_dir=str(raw_dir), skip_existing=True, verbose=False
    )

    assert result["success"] == 1
    assert result["skipped"] == 0


def test_note_cache_invalidates_when_prompt_content_changes(tmp_path, monkeypatch):
    pdf_dir = tmp_path / "pdfs"
    raw_dir = tmp_path / "raw"
    notes_dir = tmp_path / "notes"
    pdf_dir.mkdir()
    raw_dir.mkdir()
    notes_dir.mkdir()
    (pdf_dir / "第1讲.pdf").write_bytes(b"fake-pdf")
    (raw_dir / "第1讲_提取文本.md").write_text("原始正文", encoding="utf-8")
    generator = NoteGenerator(
        WarningOnlyClient,
        post_processor=PostProcessor(),
        api_key="test-key",
        model_config={
            "name": "test-model",
            "base_url": "https://user:secret@example.invalid/v1?token=hidden",
        },
    )
    generator.process_batch(
        [("第1讲.pdf", 1)], str(pdf_dir), str(notes_dir),
        raw_texts_dir=str(raw_dir), verbose=False
    )
    metadata_path = notes_dir / "第1讲_笔记.md.meta.json"
    metadata_text = metadata_path.read_text(encoding="utf-8")
    assert "secret" not in metadata_text
    assert "hidden" not in metadata_text

    monkeypatch.setattr(
        generator,
        "get_prompt",
        lambda version="v3.0": ("changed system", "changed user"),
    )
    result = generator.process_batch(
        [("第1讲.pdf", 1)], str(pdf_dir), str(notes_dir),
        raw_texts_dir=str(raw_dir), skip_existing=True, verbose=False
    )

    assert result["success"] == 1
    assert result["skipped"] == 0
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    assert "prompt_sha256" in metadata["identity"]


def test_explicit_dashscope_provider_uses_file_mode_with_custom_endpoint(tmp_path):
    raw_text = tmp_path / "lecture.md"
    output = tmp_path / "notes" / "lecture_笔记.md"
    raw_text.write_text("原始课程内容", encoding="utf-8")
    ProviderRoutingClient.file_calls = 0
    ProviderRoutingClient.direct_calls = 0
    generator = NoteGenerator(
        ProviderRoutingClient,
        post_processor=PostProcessor(),
        api_key="test-key",
        model_config={
            "provider": "dashscope",
            "name": "qwen-long",
            "base_url": "https://custom-gateway.invalid/v1",
        },
    )

    success, _ = generator.generate_single_note(
        pdf_path=str(raw_text),
        raw_text_path=str(raw_text),
        output_path=str(output),
        verbose=False,
    )

    assert success is True
    assert ProviderRoutingClient.file_calls == 1
    assert ProviderRoutingClient.direct_calls == 0


def test_batch_accumulates_usage_and_optional_cost_estimate(tmp_path, monkeypatch):
    pdf_dir = tmp_path / "pdfs"
    raw_dir = tmp_path / "raw"
    notes_dir = tmp_path / "notes"
    pdf_dir.mkdir()
    raw_dir.mkdir()
    notes_dir.mkdir()
    for number in (1, 2):
        (pdf_dir / f"第{number}讲.pdf").write_bytes(b"pdf")
        (raw_dir / f"第{number}讲_提取文本.md").write_text(
            "原始正文", encoding="utf-8"
        )
    monkeypatch.setattr("core.note_generator.time.sleep", lambda seconds: None)
    generator = NoteGenerator(
        UsageReportingClient,
        post_processor=PostProcessor(),
        api_key="test-key",
        model_config={
            "provider": "openai_compatible",
            "name": "test-model",
            "base_url": "https://example.invalid/v1",
            "input_cost_per_million": 2.0,
            "output_cost_per_million": 4.0,
        },
    )

    result = generator.process_batch(
        [("第1讲.pdf", 1), ("第2讲.pdf", 2)],
        str(pdf_dir),
        str(notes_dir),
        raw_texts_dir=str(raw_dir),
        skip_existing=False,
        verbose=False,
    )

    assert result["usage"] == {
        "prompt_tokens": 200,
        "completion_tokens": 100,
        "total_tokens": 300,
    }
    assert result["estimated_cost"] == pytest.approx(0.0008)
