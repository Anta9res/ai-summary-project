"""
测试 qwen_client API 客户端（mock 测试）
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from unittest.mock import patch, MagicMock

import pytest

import qwen_client


class TestQwenClient:
    FAKE_KEY = "sk-test-mock-key"

    def test_upload_file_nonexistent_returns_none(self):
        result = qwen_client.upload_file("/nonexistent/file.pdf", api_key=self.FAKE_KEY)
        assert result is None

    def test_process_text_file_nonexistent_returns_false(self):
        success, msg, _ = qwen_client.process_text_file(
            "/nonexistent/file.md", "question", api_key=self.FAKE_KEY
        )
        assert success is False
        assert "不存在" in msg

    def test_extract_content_from_pdf_nonexistent(self):
        path, saved = qwen_client.extract_content_from_pdf(
            "/nonexistent/file.pdf", api_key=self.FAKE_KEY
        )
        assert isinstance(path, str)
        assert saved is None

    def test_default_base_url_is_set(self):
        assert qwen_client._DEFAULT_BASE_URL == "https://dashscope.aliyuncs.com/compatible-mode/v1"

    def test_no_module_level_api_key(self):
        assert not hasattr(qwen_client, 'API_KEY')

    def test_chat_with_tools_requires_api_key(self):
        with patch('qwen_client.OpenAI') as mock_openai:
            mock_client = MagicMock()
            mock_openai.return_value = mock_client
            mock_client.chat.completions.create.side_effect = Exception("Invalid API key")

            result, msgs, log = qwen_client.chat_with_tools(
                question="test",
                tools=[],
                tool_handlers={},
                api_key=self.FAKE_KEY,
                max_iterations=1
            )
            assert isinstance(result, str)
            assert "模型服务请求失败" in result
            assert "Invalid API key" not in result
            mock_client.close.assert_called_once()

    def test_process_text_direct_rejects_truncated_response(self, tmp_path, monkeypatch):
        text_path = tmp_path / "lecture.md"
        text_path.write_text("课程正文", encoding="utf-8")
        for name in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"):
            monkeypatch.delenv(name, raising=False)

        with patch('qwen_client.OpenAI') as mock_openai:
            mock_client = MagicMock()
            mock_openai.return_value = mock_client
            choice = MagicMock()
            choice.message.content = "被截断但非空的笔记"
            choice.finish_reason = "length"
            completion = MagicMock()
            completion.choices = [choice]
            completion.usage = None
            mock_client.chat.completions.create.return_value = completion

            success, message, _ = qwen_client.process_text_direct(
                str(text_path),
                "system",
                "user",
                api_key=self.FAKE_KEY,
                base_url="https://example.invalid/v1",
                model="test-model",
            )

        assert success is False
        assert "截断" in message

    def test_process_text_file_rejects_truncated_response(self, tmp_path):
        text_path = tmp_path / "lecture.md"
        text_path.write_text("课程正文", encoding="utf-8")

        with patch('qwen_client.upload_file', return_value='file-123'), \
             patch('qwen_client.OpenAI') as mock_openai:
            mock_client = MagicMock()
            mock_openai.return_value = mock_client
            choice = MagicMock()
            choice.message.content = "被截断但非空的笔记"
            choice.finish_reason = "length"
            completion = MagicMock()
            completion.choices = [choice]
            completion.usage = None
            mock_client.chat.completions.create.return_value = completion

            success, message, _ = qwen_client.process_text_file(
                str(text_path),
                "question",
                api_key=self.FAKE_KEY,
            )

        assert success is False
        assert "截断" in message

    @pytest.mark.parametrize(
        ("finish_reason", "content", "expected_error"),
        [
            (None, "完整内容", "invalid_finish_reason"),
            ("tool_calls", "完整内容", "invalid_finish_reason"),
            ("function_call", "完整内容", "invalid_finish_reason"),
            ("unknown", "完整内容", "invalid_finish_reason"),
            ("stop", "   \n", "empty_response"),
        ],
    )
    def test_chat_direct_result_rejects_non_terminal_or_blank_responses(
        self, monkeypatch, finish_reason, content, expected_error
    ):
        for name in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"):
            monkeypatch.delenv(name, raising=False)

        with patch("qwen_client.OpenAI") as mock_openai:
            mock_client = MagicMock()
            mock_openai.return_value = mock_client
            choice = MagicMock()
            choice.message.content = content
            choice.finish_reason = finish_reason
            completion = MagicMock()
            completion.choices = [choice]
            completion.usage = None
            mock_client.chat.completions.create.return_value = completion

            result = qwen_client.chat_direct_result(
                "课程正文",
                "system",
                "user",
                api_key=self.FAKE_KEY,
                base_url="https://example.invalid/v1",
                model="test-model",
            )

        assert result.success is False
        assert result.error_kind == expected_error

    def test_chat_direct_result_accepts_stop_with_nonblank_content(self, monkeypatch):
        for name in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"):
            monkeypatch.delenv(name, raising=False)

        with patch("qwen_client.OpenAI") as mock_openai:
            mock_client = MagicMock()
            mock_openai.return_value = mock_client
            choice = MagicMock()
            choice.message.content = "完整内容"
            choice.finish_reason = "stop"
            completion = MagicMock()
            completion.choices = [choice]
            completion.usage = None
            mock_client.chat.completions.create.return_value = completion

            result = qwen_client.chat_direct_result(
                "课程正文",
                "system",
                "user",
                api_key=self.FAKE_KEY,
                base_url="https://example.invalid/v1",
                model="test-model",
            )

        assert result.success is True
        assert result.error_kind is None

    @pytest.mark.parametrize(
        "result",
        [
            qwen_client.LLMResult(content="ok", finish_reason="stop"),
            qwen_client.LLMResult(
                content="partial",
                finish_reason="length",
                error_kind="truncated",
                error_message="truncated",
            ),
        ],
    )
    def test_process_text_file_deletes_remote_file_on_success_or_failure(
        self, tmp_path, result
    ):
        text_path = tmp_path / "lecture.md"
        text_path.write_text("课程正文", encoding="utf-8")

        with patch("qwen_client.upload_file", return_value="file-sensitive-1234"), \
             patch("qwen_client.chat_with_file_result", return_value=result), \
             patch("qwen_client.delete_file", return_value=True) as delete_file:
            qwen_client.process_text_file(
                str(text_path), "question", api_key=self.FAKE_KEY
            )

        delete_file.assert_called_once_with(
            "file-sensitive-1234",
            api_key=self.FAKE_KEY,
            base_url=qwen_client._DEFAULT_BASE_URL,
        )

    def test_process_text_file_deletes_remote_file_when_chat_raises(self, tmp_path):
        text_path = tmp_path / "lecture.md"
        text_path.write_text("课程正文", encoding="utf-8")

        with patch("qwen_client.upload_file", return_value="file-sensitive-1234"), \
             patch("qwen_client.chat_with_file_result", side_effect=RuntimeError("boom")), \
             patch("qwen_client.delete_file", return_value=True) as delete_file:
            success, _, _ = qwen_client.process_text_file(
                str(text_path), "question", api_key=self.FAKE_KEY
            )

        assert success is False
        delete_file.assert_called_once()

    @pytest.mark.parametrize(
        "result",
        [
            qwen_client.LLMResult(content="ok", finish_reason="stop"),
            qwen_client.LLMResult(
                content="partial",
                finish_reason="length",
                error_kind="truncated",
                error_message="truncated",
            ),
        ],
    )
    def test_process_pdf_file_deletes_remote_file_on_success_or_failure(
        self, tmp_path, result
    ):
        extracted = tmp_path / "extracted.md"
        extracted.write_text("课程正文", encoding="utf-8")

        with patch(
            "qwen_client.extract_content_from_pdf",
            return_value=(str(extracted), None),
        ), patch(
            "qwen_client.upload_file", return_value="file-sensitive-1234"
        ), patch(
            "qwen_client.chat_with_file_result", return_value=result
        ), patch("qwen_client.delete_file", return_value=True) as delete_file:
            qwen_client.process_pdf_file(
                str(tmp_path / "lecture.pdf"),
                "question",
                api_key=self.FAKE_KEY,
            )

        delete_file.assert_called_once()
        assert not extracted.exists()

    def test_process_pdf_file_deletes_remote_file_when_chat_raises(self, tmp_path):
        extracted = tmp_path / "extracted.md"
        extracted.write_text("课程正文", encoding="utf-8")

        with patch(
            "qwen_client.extract_content_from_pdf",
            return_value=(str(extracted), None),
        ), patch(
            "qwen_client.upload_file", return_value="file-sensitive-1234"
        ), patch(
            "qwen_client.chat_with_file_result", side_effect=RuntimeError("boom")
        ), patch("qwen_client.delete_file", return_value=True) as delete_file:
            with pytest.raises(RuntimeError, match="boom"):
                qwen_client.process_pdf_file(
                    str(tmp_path / "lecture.pdf"),
                    "question",
                    api_key=self.FAKE_KEY,
                )

        delete_file.assert_called_once()
        assert not extracted.exists()

    def test_text_file_context_overflow_never_uploads(self, tmp_path):
        source = tmp_path / "lecture.md"
        source.write_text("课程正文" * 200, encoding="utf-8")

        with patch("qwen_client.upload_file") as upload_file:
            success, message, _ = qwen_client.process_text_file(
                str(source),
                "question",
                api_key=self.FAKE_KEY,
                max_tokens=100,
                context_window=120,
            )

        assert success is False
        assert "上下文预算" in message
        upload_file.assert_not_called()

    def test_pdf_file_context_overflow_never_uploads(self, tmp_path):
        extracted = tmp_path / "extracted.md"
        extracted.write_text("课程正文" * 200, encoding="utf-8")

        with patch(
            "qwen_client.extract_content_from_pdf",
            return_value=(str(extracted), None),
        ), patch("qwen_client.upload_file") as upload_file:
            success, message, _ = qwen_client.process_pdf_file(
                str(tmp_path / "lecture.pdf"),
                "question",
                api_key=self.FAKE_KEY,
                max_tokens=100,
                context_window=120,
            )

        assert success is False
        assert "上下文预算" in message
        upload_file.assert_not_called()
        assert not extracted.exists()

    def test_upload_masks_remote_id_and_closes_client(self, tmp_path, capsys):
        source = tmp_path / "lecture.md"
        source.write_text("content", encoding="utf-8")

        with patch("qwen_client.OpenAI") as mock_openai:
            mock_client = MagicMock()
            mock_client.files.create.return_value.id = "file-super-secret-1234"
            mock_openai.return_value = mock_client

            file_id = qwen_client.upload_file(
                str(source), api_key=self.FAKE_KEY
            )

        output = capsys.readouterr().out
        assert file_id == "file-super-secret-1234"
        assert "file-super-secret-1234" not in output
        assert "…1234" in output
        mock_client.close.assert_called_once()

    def test_request_error_does_not_echo_provider_secret(self, monkeypatch):
        for name in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"):
            monkeypatch.delenv(name, raising=False)
        with patch("qwen_client.OpenAI") as mock_openai:
            mock_client = MagicMock()
            mock_openai.return_value = mock_client
            mock_client.chat.completions.create.side_effect = RuntimeError(
                "Authorization: Bearer provider-secret"
            )

            result = qwen_client.chat_direct_result(
                "课程正文", "system", "user",
                api_key=self.FAKE_KEY,
                base_url="https://example.invalid/v1",
                model="test-model",
            )

        assert result.error_kind == "request_error"
        assert "provider-secret" not in result.error_message

    def test_direct_request_rejects_context_overflow_before_network(self, monkeypatch):
        for name in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"):
            monkeypatch.delenv(name, raising=False)
        with patch("qwen_client.OpenAI") as mock_openai:
            result = qwen_client.chat_direct_result(
                "很长的课程正文" * 100,
                "system",
                "user",
                api_key=self.FAKE_KEY,
                base_url="https://example.invalid/v1",
                model="test-model",
                max_tokens=100,
                context_window=120,
            )

        assert result.error_kind == "context_overflow"
        mock_openai.assert_not_called()

    def test_process_text_direct_reports_usage_to_callback(self, tmp_path, monkeypatch):
        text_path = tmp_path / "lecture.md"
        text_path.write_text("课程正文", encoding="utf-8")
        for name in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"):
            monkeypatch.delenv(name, raising=False)
        received = []

        with patch("qwen_client.OpenAI") as mock_openai:
            mock_client = MagicMock()
            mock_openai.return_value = mock_client
            choice = MagicMock()
            choice.message.content = "完整笔记"
            choice.finish_reason = "stop"
            completion = MagicMock()
            completion.choices = [choice]
            completion.usage.model_dump.return_value = {
                "prompt_tokens": 120,
                "completion_tokens": 30,
                "total_tokens": 150,
            }
            mock_client.chat.completions.create.return_value = completion

            success, _, _ = qwen_client.process_text_direct(
                str(text_path),
                "system",
                "user",
                api_key=self.FAKE_KEY,
                base_url="https://example.invalid/v1",
                model="test-model",
                result_callback=received.append,
            )

        assert success is True
        assert received[0].usage["total_tokens"] == 150
