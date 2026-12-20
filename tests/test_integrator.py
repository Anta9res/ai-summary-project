"""NoteIntegrator public contract tests."""

import os
import json

import pytest

from core.integrator import NoteIntegrator
import utils.file_utils as file_utils
from utils.file_utils import atomic_write_text_set, recover_atomic_write_text_set


def test_integrate_all_rejects_empty_notes_directory(tmp_path):
    notes_dir = tmp_path / "notes"
    output_dir = tmp_path / "output"
    notes_dir.mkdir()
    output_dir.mkdir()

    integrator = NoteIntegrator()

    with pytest.raises(ValueError, match="没有可整合的笔记"):
        integrator.integrate_all(
            notes_dir=str(notes_dir),
            output_dir=str(output_dir),
            verbose=False,
        )

    assert not (output_dir / "完整复习笔记.md").exists()
    assert not (output_dir / "笔记索引.md").exists()


def test_integrate_all_rolls_back_all_outputs_when_promotion_fails(
    tmp_path, monkeypatch
):
    notes_dir = tmp_path / "notes"
    output_dir = tmp_path / "output"
    notes_dir.mkdir()
    output_dir.mkdir()
    note = notes_dir / "第1讲_笔记.md"
    note.write_text("## 第一讲\n\n有效正文。", encoding="utf-8")

    merged = output_dir / "完整复习笔记.md"
    index = output_dir / "笔记索引.md"
    readme = notes_dir / "README.md"
    merged.write_text("旧完整笔记", encoding="utf-8")
    index.write_text("旧索引", encoding="utf-8")
    readme.write_text("旧说明", encoding="utf-8")

    real_replace = os.replace
    failed = False

    def fail_index_once(source, destination):
        nonlocal failed
        if not failed and os.path.basename(destination) == "笔记索引.md":
            failed = True
            raise OSError("simulated index promotion failure")
        return real_replace(source, destination)

    monkeypatch.setattr(os, "replace", fail_index_once)

    with pytest.raises(OSError, match="simulated index promotion failure"):
        NoteIntegrator().integrate_all(
            notes_dir=str(notes_dir),
            output_dir=str(output_dir),
            verbose=False,
        )

    assert merged.read_text(encoding="utf-8") == "旧完整笔记"
    assert index.read_text(encoding="utf-8") == "旧索引"
    assert readme.read_text(encoding="utf-8") == "旧说明"
    assert list(output_dir.glob(".*.tmp")) == []
    assert list(notes_dir.glob(".*.tmp")) == []


def test_integrate_all_uses_only_explicit_usable_note_files(tmp_path):
    notes_dir = tmp_path / "notes"
    output_dir = tmp_path / "output"
    notes_dir.mkdir()
    output_dir.mkdir()
    usable = notes_dir / "第1讲_笔记.md"
    stale = notes_dir / "已删除课件_笔记.md"
    usable.write_text("## 第一讲\n\n当前运行的有效正文。", encoding="utf-8")
    stale.write_text("## 旧笔记\n\n不应进入当前聚合。", encoding="utf-8")

    NoteIntegrator().integrate_all(
        notes_dir=str(notes_dir),
        output_dir=str(output_dir),
        note_files=[str(usable)],
        verbose=False,
    )

    merged = (output_dir / "完整复习笔记.md").read_text(encoding="utf-8")
    assert "当前运行的有效正文" in merged
    assert "不应进入当前聚合" not in merged


def test_atomic_set_preserves_backup_when_rollback_also_fails(tmp_path, monkeypatch):
    first = tmp_path / "a.md"
    second = tmp_path / "b.md"
    first.write_text("old-a", encoding="utf-8")
    second.write_text("old-b", encoding="utf-8")
    real_replace = os.replace

    def fail_publish_and_rollback(source, destination):
        source_name = os.path.basename(source)
        destination_name = os.path.basename(destination)
        if destination_name == "b.md" and ".backup." not in source_name:
            raise OSError("publish failed")
        if destination_name == "a.md" and ".restore." in source_name:
            raise OSError("rollback failed")
        return real_replace(source, destination)

    monkeypatch.setattr(os, "replace", fail_publish_and_rollback)

    with pytest.raises(RuntimeError) as exc_info:
        atomic_write_text_set([
            (str(first), "new-a"),
            (str(second), "new-b"),
        ])

    message = str(exc_info.value)
    assert "publish failed" in message
    assert "rollback failed" in message
    backups = list(tmp_path.glob(".*.backup.*.tmp"))
    assert backups
    assert any(path.read_text(encoding="utf-8") == "old-a" for path in backups)


def test_recover_atomic_set_rolls_back_pending_publish_journal(tmp_path):
    first = tmp_path / "a.md"
    second = tmp_path / "b.md"
    first.write_text("new-a", encoding="utf-8")
    second.write_text("old-b", encoding="utf-8")
    first_backup = tmp_path / ".a.md.backup.crash.tmp"
    second_backup = tmp_path / ".b.md.backup.crash.tmp"
    first_staged = tmp_path / ".a.md.stage.crash.tmp"
    second_staged = tmp_path / ".b.md.stage.crash.tmp"
    first_backup.write_text("old-a", encoding="utf-8")
    second_backup.write_text("old-b", encoding="utf-8")
    first_staged.write_text("new-a", encoding="utf-8")
    second_staged.write_text("new-b", encoding="utf-8")
    journal = tmp_path / ".publish.json"
    journal.write_text(
        json.dumps({
            "state": "pending",
            "entries": [
                {
                    "target": str(first),
                    "staged": str(first_staged),
                    "backup": str(first_backup),
                    "existed": True,
                },
                {
                    "target": str(second),
                    "staged": str(second_staged),
                    "backup": str(second_backup),
                    "existed": True,
                },
            ],
        }),
        encoding="utf-8",
    )

    recover_atomic_write_text_set(str(journal))

    assert first.read_text(encoding="utf-8") == "old-a"
    assert second.read_text(encoding="utf-8") == "old-b"
    assert not journal.exists()
    assert not first_staged.exists()
    assert not second_staged.exists()
    assert not first_backup.exists()
    assert not second_backup.exists()


def test_atomic_set_cleans_registered_temps_when_backup_copy_fails(
    tmp_path, monkeypatch
):
    first = tmp_path / "a.md"
    second = tmp_path / "b.md"
    first.write_text("old-a", encoding="utf-8")
    second.write_text("old-b", encoding="utf-8")
    real_copy2 = file_utils.shutil.copy2
    calls = 0

    def fail_second_copy(source, destination):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("simulated backup copy failure")
        return real_copy2(source, destination)

    monkeypatch.setattr(file_utils.shutil, "copy2", fail_second_copy)

    with pytest.raises(OSError, match="simulated backup copy failure"):
        atomic_write_text_set([
            (str(first), "new-a"),
            (str(second), "new-b"),
        ])

    assert first.read_text(encoding="utf-8") == "old-a"
    assert second.read_text(encoding="utf-8") == "old-b"
    assert list(tmp_path.glob(".*.tmp")) == []
