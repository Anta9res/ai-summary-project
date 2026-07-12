"""
文件操作工具模块
提供常用的文件和目录操作函数
"""
import os
import glob
import json
import hashlib
import shutil
import tempfile
from pathlib import Path
from typing import List, Optional


def ensure_dir(path: str) -> None:
    """确保目录存在,不存在则创建"""
    os.makedirs(path, exist_ok=True)


def find_files(directory: str, pattern: str = "*.pdf") -> List[str]:
    """
    查找目录下匹配模式的所有文件
    
    Args:
        directory: 目录路径
        pattern: 文件名模式
        
    Returns:
        文件路径列表
    """
    search_pattern = os.path.join(directory, pattern)
    return glob.glob(search_pattern)


def get_file_size_kb(file_path: str) -> float:
    """获取文件大小(KB)"""
    return os.path.getsize(file_path) / 1024


def get_file_size_mb(file_path: str) -> float:
    """获取文件大小(MB)"""
    return os.path.getsize(file_path) / (1024 * 1024)


def file_fingerprint(file_path: str) -> dict:
    """返回用于缓存身份校验的稳定文件摘要。"""
    digest = hashlib.sha256()
    with open(file_path, 'rb') as source_file:
        for chunk in iter(lambda: source_file.read(1024 * 1024), b''):
            digest.update(chunk)
    return {
        'sha256': digest.hexdigest(),
        'size': os.path.getsize(file_path),
    }


def read_text_file(file_path: str, encoding: str = 'utf-8') -> str:
    """读取文本文件"""
    with open(file_path, 'r', encoding=encoding) as f:
        return f.read()


def write_text_file(file_path: str, content: str, encoding: str = 'utf-8') -> None:
    """写入文本文件"""
    ensure_dir(os.path.dirname(file_path))
    with open(file_path, 'w', encoding=encoding) as f:
        f.write(content)


def atomic_write_text(file_path: str, content: str, encoding: str = 'utf-8') -> None:
    """在目标目录内完成临时写入后原子替换，失败时保留旧文件。"""
    target_dir = os.path.dirname(os.path.abspath(file_path))
    ensure_dir(target_dir)
    prefix = f".{os.path.basename(file_path)}."
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode='w',
            encoding=encoding,
            dir=target_dir,
            prefix=prefix,
            suffix='.tmp',
            delete=False,
        ) as temp_file:
            temp_path = temp_file.name
            temp_file.write(content)
            temp_file.flush()
            os.fsync(temp_file.fileno())
        os.replace(temp_path, file_path)
        temp_path = None
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


class AtomicPublishError(RuntimeError):
    """发布失败且未能完整恢复旧产物。"""


def _safe_unlink(path: str) -> Optional[Exception]:
    if not path or not os.path.exists(path):
        return None
    try:
        os.unlink(path)
        return None
    except OSError as exc:
        return exc


def _restore_backup(backup_path: str, target: str) -> None:
    """保留原备份，用同目录临时副本原子恢复目标。"""
    restore_file = tempfile.NamedTemporaryFile(
        dir=os.path.dirname(target),
        prefix=f".{os.path.basename(target)}.restore.",
        suffix='.tmp',
        delete=False,
    )
    restore_path = restore_file.name
    restore_file.close()
    try:
        shutil.copy2(backup_path, restore_path)
        os.replace(restore_path, target)
        restore_path = None
    finally:
        _safe_unlink(restore_path)


def recover_atomic_write_text_set(journal_path: str) -> None:
    """根据发布日志恢复未提交的多文件发布，或清理已提交残留。"""
    if not os.path.exists(journal_path):
        return

    with open(journal_path, 'r', encoding='utf-8') as journal_file:
        journal = json.load(journal_file)
    entries = journal.get('entries', [])
    state = journal.get('state')
    recovery_errors = []

    if state == 'pending':
        for entry in reversed(entries):
            target = entry['target']
            backup = entry.get('backup')
            try:
                if entry.get('existed'):
                    if not backup or not os.path.exists(backup):
                        raise FileNotFoundError(f"缺少恢复备份: {backup}")
                    _restore_backup(backup, target)
                elif os.path.exists(target):
                    os.unlink(target)
            except OSError as exc:
                recovery_errors.append((target, exc, backup))
    elif state != 'committed':
        raise AtomicPublishError(f"未知发布日志状态: {state}")

    for entry in entries:
        _safe_unlink(entry.get('staged'))
        if not recovery_errors:
            _safe_unlink(entry.get('backup'))

    if recovery_errors:
        details = '; '.join(
            f"{target}: {error} (backup={backup})"
            for target, error, backup in recovery_errors
        )
        raise AtomicPublishError(f"未能恢复未完成发布: {details}")

    os.unlink(journal_path)


def atomic_write_text_set(
    files: List[tuple], encoding: str = 'utf-8', journal_path: str = None
) -> None:
    """暂存并发布一组文本；可通过日志在进程中断后恢复旧版本。"""
    if journal_path:
        journal_path = os.path.abspath(journal_path)
        recover_atomic_write_text_set(journal_path)

    targets = [(os.path.abspath(path), content) for path, content in files]
    staged = {}
    backups = {}

    try:
        for target, content in targets:
            target_dir = os.path.dirname(target)
            ensure_dir(target_dir)
            temp_file = tempfile.NamedTemporaryFile(
                mode='w',
                encoding=encoding,
                dir=target_dir,
                prefix=f".{os.path.basename(target)}.",
                suffix='.tmp',
                delete=False,
            )
            staged[target] = temp_file.name
            with temp_file:
                temp_file.write(content)
                temp_file.flush()
                os.fsync(temp_file.fileno())

        for target, _ in targets:
            if os.path.exists(target):
                backup_file = tempfile.NamedTemporaryFile(
                    dir=os.path.dirname(target),
                    prefix=f".{os.path.basename(target)}.backup.",
                    suffix='.tmp',
                    delete=False,
                )
                backups[target] = backup_file.name
                backup_file.close()
                shutil.copy2(target, backups[target])
            else:
                backups[target] = None
    except BaseException:
        for path in staged.values():
            _safe_unlink(path)
        for path in backups.values():
            _safe_unlink(path)
        raise

    entries = [
        {
            'target': target,
            'staged': staged[target],
            'backup': backups[target],
            'existed': backups[target] is not None,
        }
        for target, _ in targets
    ]
    if journal_path:
        try:
            atomic_write_text(
                journal_path,
                json.dumps({'state': 'pending', 'entries': entries}, ensure_ascii=False),
            )
        except BaseException:
            for path in staged.values():
                _safe_unlink(path)
            for path in backups.values():
                _safe_unlink(path)
            raise

    promoted = []
    try:
        for target, _ in targets:
            os.replace(staged[target], target)
            staged[target] = None
            promoted.append(target)

        if journal_path:
            atomic_write_text(
                journal_path,
                json.dumps({'state': 'committed', 'entries': entries}, ensure_ascii=False),
            )
    except BaseException as publish_error:
        recovery_errors = []
        for target in reversed(promoted):
            backup_path = backups.get(target)
            try:
                if backup_path and os.path.exists(backup_path):
                    _restore_backup(backup_path, target)
                elif os.path.exists(target):
                    os.unlink(target)
            except OSError as recovery_error:
                recovery_errors.append((target, recovery_error, backup_path))

        for path in staged.values():
            _safe_unlink(path)

        if recovery_errors:
            details = '; '.join(
                f"{target}: {error} (backup={backup})"
                for target, error, backup in recovery_errors
            )
            raise AtomicPublishError(
                f"发布失败: {publish_error}; 回滚失败: {details}"
            ) from publish_error

        for path in backups.values():
            _safe_unlink(path)
        if journal_path:
            _safe_unlink(journal_path)
        raise

    for path in backups.values():
        _safe_unlink(path)
    for path in staged.values():
        _safe_unlink(path)
    if journal_path:
        _safe_unlink(journal_path)


def file_exists(file_path: str) -> bool:
    """检查文件是否存在"""
    return os.path.exists(file_path) and os.path.isfile(file_path)


def dir_exists(dir_path: str) -> bool:
    """检查目录是否存在"""
    return os.path.exists(dir_path) and os.path.isdir(dir_path)
