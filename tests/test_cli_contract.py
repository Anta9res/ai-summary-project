"""CLI exit-code contract tests without external services."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import cli


def make_args(tmp_path, stage="all", single_file=False):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    return SimpleNamespace(
        model=None,
        endpoint=None,
        provider=None,
        no_skip=False,
        skip_existing=True,
        stage=stage,
        single_file=single_file,
        input=str(input_dir),
        output=str(output_dir),
        prompt_version="v3.0",
        split_strategy="paddleocr",
        verbose=False,
        quiet=True,
        ocr=False,
        force_ocr=False,
    )


class FakeConfig:
    def __init__(self):
        self.config = {"model": {}}

    def apply_model_overrides(self, model=None, endpoint=None, provider=None):
        if model is not None:
            self.config["model"]["name"] = model
        if endpoint is not None:
            self.config["model"]["base_url"] = endpoint

    def validate(self):
        return True, []


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        ({"success": True, "status": "success", "total_time": 0.1}, 0),
        ({"success": False, "status": "partial", "error": "partial"}, 1),
        ({"success": False, "status": "failed", "error": "failed"}, 1),
    ],
)
def test_all_stage_exit_codes_follow_pipeline_status(
    tmp_path, monkeypatch, result, expected
):
    fake_pipeline = MagicMock()
    fake_pipeline.run_full_pipeline.return_value = result
    monkeypatch.setattr(cli, "Pipeline", lambda *args, **kwargs: fake_pipeline)

    exit_code = cli.run_pipeline(make_args(tmp_path), FakeConfig(), MagicMock())

    assert exit_code == expected


def test_all_stage_single_file_branch_uses_failed_status(tmp_path, monkeypatch):
    fake_pipeline = MagicMock()
    fake_pipeline.run_single_file_pipeline.return_value = {
        "success": False,
        "status": "partial",
        "error": "partial",
    }
    monkeypatch.setattr(cli, "Pipeline", lambda *args, **kwargs: fake_pipeline)

    exit_code = cli.run_pipeline(
        make_args(tmp_path, single_file=True), FakeConfig(), MagicMock()
    )

    assert exit_code == 1
    fake_pipeline.run_single_file_pipeline.assert_called_once()


def test_invalid_provider_configuration_stops_before_pipeline_creation(
    tmp_path, monkeypatch
):
    class InvalidConfig(FakeConfig):
        def validate(self):
            return False, ["missing provider key"]

    pipeline_factory = MagicMock()
    monkeypatch.setattr(cli, "Pipeline", pipeline_factory)

    exit_code = cli.run_pipeline(
        make_args(tmp_path), InvalidConfig(), MagicMock()
    )

    assert exit_code == 1
    pipeline_factory.assert_not_called()


@pytest.mark.parametrize("stage", ["parse", "generate"])
def test_single_stage_returns_nonzero_when_any_file_failed(
    tmp_path, monkeypatch, stage
):
    fake_pipeline = MagicMock()
    fake_pipeline.run_stage.return_value = {
        "success": 1,
        "total": 2,
        "failed": 1,
    }
    monkeypatch.setattr(cli, "Pipeline", lambda *args, **kwargs: fake_pipeline)

    exit_code = cli.run_pipeline(
        make_args(tmp_path, stage=stage), FakeConfig(), MagicMock()
    )

    assert exit_code == 1


def test_integrate_stage_returns_nonzero_instead_of_raising(tmp_path, monkeypatch):
    args = make_args(tmp_path, stage="integrate")
    (tmp_path / "output" / "notes").mkdir(parents=True)
    fake_pipeline = MagicMock()
    fake_pipeline.run_stage.side_effect = ValueError("没有可整合的笔记")
    monkeypatch.setattr(cli, "Pipeline", lambda *args, **kwargs: fake_pipeline)

    exit_code = cli.run_pipeline(args, FakeConfig(), MagicMock())

    assert exit_code == 1


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        ({"success": True, "status": "success"}, 0),
        ({"success": False, "status": "failed", "error": "empty"}, 1),
    ],
)
def test_integrate_stage_exit_code_follows_result(
    tmp_path, monkeypatch, result, expected
):
    args = make_args(tmp_path, stage="integrate")
    (tmp_path / "output" / "notes").mkdir(parents=True)
    fake_pipeline = MagicMock()
    fake_pipeline.run_stage.return_value = result
    monkeypatch.setattr(cli, "Pipeline", lambda *args, **kwargs: fake_pipeline)

    exit_code = cli.run_pipeline(args, FakeConfig(), MagicMock())

    assert exit_code == expected


class InteractiveInput:
    @staticmethod
    def isatty():
        return True


class NonInteractiveInput:
    @staticmethod
    def isatty():
        return False


def test_large_pdf_does_not_auto_switch_when_paddleocr_is_unavailable(
    tmp_path, monkeypatch
):
    args = make_args(tmp_path)
    pdf = tmp_path / "input" / "book.pdf"
    pdf.write_bytes(b"x")
    monkeypatch.setattr(cli.os.path, "getsize", lambda path: 6 * 1024 * 1024)

    class UnavailableAdapter:
        @classmethod
        def check_capability(cls):
            return False, ["missing skill"]

    enabled = cli.maybe_offer_single_file_mode(
        args,
        adapter_class=UnavailableAdapter,
        stdin=InteractiveInput(),
        input_func=lambda prompt: "y",
    )

    assert enabled is False
    assert args.single_file is False


def test_large_pdf_does_not_prompt_or_switch_in_noninteractive_session(
    tmp_path, monkeypatch
):
    args = make_args(tmp_path)
    (tmp_path / "input" / "book.pdf").write_bytes(b"x")
    monkeypatch.setattr(cli.os.path, "getsize", lambda path: 6 * 1024 * 1024)

    class AvailableAdapter:
        @classmethod
        def check_capability(cls):
            return True, []

    def unexpected_prompt(prompt):
        raise AssertionError("noninteractive session must not prompt")

    enabled = cli.maybe_offer_single_file_mode(
        args,
        adapter_class=AvailableAdapter,
        stdin=NonInteractiveInput(),
        input_func=unexpected_prompt,
    )

    assert enabled is False
    assert args.single_file is False


def test_large_pdf_switches_only_after_capability_check_and_confirmation(
    tmp_path, monkeypatch
):
    args = make_args(tmp_path)
    (tmp_path / "input" / "book.pdf").write_bytes(b"x")
    monkeypatch.setattr(cli.os.path, "getsize", lambda path: 6 * 1024 * 1024)

    class AvailableAdapter:
        @classmethod
        def check_capability(cls):
            return True, []

    enabled = cli.maybe_offer_single_file_mode(
        args,
        adapter_class=AvailableAdapter,
        stdin=InteractiveInput(),
        input_func=lambda prompt: "y",
    )

    assert enabled is True
    assert args.single_file is True


def test_update_kg_targets_only_requested_note(tmp_path):
    note = tmp_path / "01_笔记.md"
    note.write_text("note", encoding="utf-8")
    manager = MagicMock()
    manager.update_kb.return_value = {
        "success": True,
        "status": "ready",
        "inserted": 1,
        "skipped": 0,
        "failed": 0,
    }
    args = SimpleNamespace(subject="course", new_notes=str(note))

    exit_code = cli._cmd_update_kg(args, MagicMock(), manager)

    assert exit_code == 0
    manager.update_kb.assert_called_once_with(
        subject_name="course",
        notes_dir=str(tmp_path),
        note_files=[str(note)],
    )


def test_update_kg_propagates_partial_failure(tmp_path):
    note = tmp_path / "01_笔记.md"
    note.write_text("note", encoding="utf-8")
    manager = MagicMock()
    manager.update_kb.return_value = {
        "success": False,
        "status": "partial",
        "inserted": 0,
        "skipped": 0,
        "failed": 1,
    }
    args = SimpleNamespace(subject="course", new_notes=str(note))

    assert cli._cmd_update_kg(args, MagicMock(), manager) == 1


def test_qa_uses_runtime_model_route_and_reports_unsupported(monkeypatch):
    created = {}

    class FakeQA:
        def __init__(self, **kwargs):
            created.update(kwargs)

        def ask(self, **_kwargs):
            return {
                "answer": "未检索到证据",
                "sources": [],
                "supported": False,
                "support_score": 0.0,
                "quality_score": None,
            }

    monkeypatch.setattr(
        "extensions.knowledge_graph.qa_system.QASystem", FakeQA
    )
    args = SimpleNamespace(subject="course", qa="question")
    model_config = {
        "name": "configured-model",
        "api_key": "secret",
        "base_url": "https://provider.example/v1",
    }
    kg_runtime = {
        "llm": model_config,
        "embedding": {
            "name": "embedding-model",
            "api_key": "embedding-secret",
            "base_url": "https://embedding.example/v1",
        },
    }

    exit_code = cli._cmd_qa(args, MagicMock(), kg_runtime)

    assert exit_code == 1
    assert created["api_key"] == "secret"
    assert created["model"] == "configured-model"
    assert created["base_url"] == "https://provider.example/v1"
    assert created["runtime_config"]["knowledge_graph"] == kg_runtime


def test_chapter_level_mindmap_fails_instead_of_ignoring_option(tmp_path, capsys):
    args = SimpleNamespace(
        subject="course",
        level="chapter",
        input=str(tmp_path),
        output=str(tmp_path / "output"),
        mindmap_format="markmap",
    )

    exit_code = cli._cmd_generate_mindmap(args, MagicMock())

    assert exit_code == 1
    assert "当前只支持 subject" in capsys.readouterr().out


def test_empty_note_directory_does_not_generate_root_only_mindmap(tmp_path, capsys):
    args = SimpleNamespace(
        subject="course",
        level="subject",
        input=str(tmp_path),
        output=str(tmp_path / "output"),
        mindmap_format="markmap",
    )

    assert cli._cmd_generate_mindmap(args, MagicMock()) == 1
    assert "没有可用的 *_笔记.md" in capsys.readouterr().out


def test_missing_kb_info_returns_nonzero(capsys):
    manager = MagicMock()
    manager.get_kb_info.return_value = None
    args = SimpleNamespace(subject="missing")

    assert cli._cmd_kb_info(args, MagicMock(), manager) == 1
    assert "不存在" in capsys.readouterr().out
