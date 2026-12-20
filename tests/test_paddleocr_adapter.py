"""PaddleOCR adapter cache and batch-completeness tests."""

from types import SimpleNamespace
import json

import pytest

from core.paddleocr_adapter import PaddleOCRAdapter


def make_result(text):
    return {
        "result": {
            "result": {
                "layoutParsingResults": [
                    {"markdown": {"text": text}, "prunedResult": {}}
                ]
            }
        }
    }


def test_large_pdf_fails_closed_when_any_batch_fails(tmp_path, monkeypatch):
    adapter = PaddleOCRAdapter()
    monkeypatch.setattr(
        "core.paddleocr_adapter.subprocess.run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stderr=""),
    )
    monkeypatch.setattr("core.paddleocr_adapter.os.path.exists", lambda path: True)
    results = iter([make_result("pages 1-100"), None])
    monkeypatch.setattr(adapter, "_call_vl_caller", lambda path: next(results))

    result = adapter._parse_large_pdf(
        str(tmp_path / "book.pdf"), 150, str(tmp_path)
    )

    assert result is None


def test_cache_is_invalidated_when_source_pdf_changes(tmp_path, monkeypatch):
    pdf = tmp_path / "book.pdf"
    pdf.write_bytes(b"version-one")
    first = PaddleOCRAdapter()
    monkeypatch.setattr(first, "_get_total_pages", lambda path: 1)
    first_calls = []
    monkeypatch.setattr(
        first,
        "_call_vl_caller",
        lambda path: first_calls.append(path) or make_result("first result"),
    )

    first_result = first.parse_pdf(str(pdf))

    assert first_result.success is True
    assert first_calls

    pdf.write_bytes(b"version-two")
    second = PaddleOCRAdapter()
    monkeypatch.setattr(second, "_get_total_pages", lambda path: 1)
    second_calls = []
    monkeypatch.setattr(
        second,
        "_call_vl_caller",
        lambda path: second_calls.append(path) or make_result("second result"),
    )

    second_result = second.parse_pdf(str(pdf))

    assert second_calls
    assert second_result.markdown_text == "second result"


def test_empty_paddle_response_is_not_cached_as_success(tmp_path, monkeypatch):
    pdf = tmp_path / "book.pdf"
    pdf.write_bytes(b"pdf")
    adapter = PaddleOCRAdapter()
    monkeypatch.setattr(adapter, "_get_total_pages", lambda path: 1)
    monkeypatch.setattr(adapter, "_call_vl_caller", lambda path: make_result(""))

    result = adapter.parse_pdf(str(pdf))

    assert result.success is False
    assert "空" in result.error or "完整" in result.error
    assert not (tmp_path / "book_paddleocr_full.json").exists()


def test_large_pdf_batch_file_is_cleaned_when_parser_raises(tmp_path, monkeypatch):
    adapter = PaddleOCRAdapter()

    def create_batch(command, **kwargs):
        with open(command[3], "wb") as batch_file:
            batch_file.write(b"batch")
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr("core.paddleocr_adapter.subprocess.run", create_batch)
    monkeypatch.setattr(
        adapter,
        "_call_vl_caller",
        lambda path: (_ for _ in ()).throw(RuntimeError("parser crashed")),
    )

    with pytest.raises(RuntimeError, match="parser crashed"):
        adapter._parse_large_pdf(
            str(tmp_path / "book.pdf"), 101, str(tmp_path)
        )

    assert list(tmp_path.glob("_paddleocr_batch_*.pdf")) == []


def test_corrupt_cache_payload_type_is_treated_as_cache_miss(tmp_path, monkeypatch):
    pdf = tmp_path / "book.pdf"
    pdf.write_bytes(b"pdf")
    adapter = PaddleOCRAdapter()
    cache = tmp_path / "book_paddleocr_full.json"
    cache.write_text(
        json.dumps({
            "schema_version": adapter.CACHE_SCHEMA_VERSION,
            "source": adapter._source_fingerprint(str(pdf)),
            "payload": ["not", "a", "mapping"],
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(adapter, "_get_total_pages", lambda path: 1)
    calls = []
    monkeypatch.setattr(
        adapter,
        "_call_vl_caller",
        lambda path: calls.append(path) or make_result("fresh result"),
    )

    result = adapter.parse_pdf(str(pdf))

    assert result.success is True
    assert result.markdown_text == "fresh result"
    assert calls


def test_split_failure_cleans_partial_batch_file(tmp_path, monkeypatch):
    adapter = PaddleOCRAdapter()

    def fail_split(command, **kwargs):
        with open(command[3], "wb") as batch_file:
            batch_file.write(b"partial")
        return SimpleNamespace(returncode=1, stderr="split failed")

    monkeypatch.setattr("core.paddleocr_adapter.subprocess.run", fail_split)

    result = adapter._parse_large_pdf(
        str(tmp_path / "book.pdf"), 101, str(tmp_path)
    )

    assert result is None
    assert list(tmp_path.glob("_paddleocr_batch_*.pdf")) == []


def test_successful_batches_merge_every_layout_without_page_loss(
    tmp_path, monkeypatch
):
    adapter = PaddleOCRAdapter()

    def create_batch(command, **kwargs):
        with open(command[3], "wb") as batch_file:
            batch_file.write(b"batch")
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr("core.paddleocr_adapter.subprocess.run", create_batch)
    results = iter([make_result("pages 1-100"), make_result("pages 101-150")])
    monkeypatch.setattr(adapter, "_call_vl_caller", lambda path: next(results))

    result = adapter._parse_large_pdf(
        str(tmp_path / "book.pdf"), 150, str(tmp_path)
    )

    layouts = adapter._get_layouts(result)
    assert len(layouts) == 2
    assert adapter._extract_markdown(result) == "pages 1-100\n\npages 101-150"
    assert list(tmp_path.glob("_paddleocr_batch_*.pdf")) == []


def test_paddle_subprocess_receives_only_required_environment(monkeypatch):
    adapter = PaddleOCRAdapter(skill_dir="C:/trusted-skill")
    adapter.api_url = "https://paddle.invalid"
    adapter.access_token = "paddle-token"
    monkeypatch.setenv("OPENCODE_API_KEY", "must-not-leak")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "must-not-leak-either")
    captured = {}

    def record_run(*args, **kwargs):
        captured.update(kwargs["env"])
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps(make_result("ok")),
            stderr="",
        )

    monkeypatch.setattr("core.paddleocr_adapter.subprocess.run", record_run)

    result = adapter._call_vl_caller("lecture.pdf")

    assert result == make_result("ok")
    assert captured["PADDLEOCR_ACCESS_TOKEN"] == "paddle-token"
    assert "OPENCODE_API_KEY" not in captured
    assert "DASHSCOPE_API_KEY" not in captured


def test_split_subprocess_receives_no_model_or_paddle_credentials(
    tmp_path, monkeypatch
):
    adapter = PaddleOCRAdapter(skill_dir="C:/trusted-skill")
    adapter.api_url = "https://paddle.invalid"
    adapter.access_token = "paddle-token"
    monkeypatch.setenv("OPENCODE_API_KEY", "must-not-leak")
    captured = {}

    def record_split(command, **kwargs):
        captured.update(kwargs["env"])
        return SimpleNamespace(returncode=1, stderr="ignored")

    monkeypatch.setattr("core.paddleocr_adapter.subprocess.run", record_split)

    adapter._parse_large_pdf(
        str(tmp_path / "book.pdf"), 101, str(tmp_path)
    )

    assert "OPENCODE_API_KEY" not in captured
    assert "PADDLEOCR_ACCESS_TOKEN" not in captured
