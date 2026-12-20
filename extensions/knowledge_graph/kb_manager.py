"""
Knowledge Base Manager
知识库管理器 - 管理多个学科的知识库
"""

import os
from pathlib import Path
from typing import Dict, List, Optional, Any
import json
import hashlib
from datetime import datetime
import shutil

from extensions.knowledge_graph.lightrag_adapter import LightRAGAdapter
from config.config_manager import ConfigManager
from utils.file_utils import atomic_write_text


class KnowledgeBaseManager:
    """
    Knowledge Base Manager
    管理多个学科的知识库，提供统一的创建、加载、更新接口
    """

    METADATA_SCHEMA_VERSION = 2
    
    def __init__(
        self,
        storage_dir: str = "knowledge_bases",
        config_path: Optional[str] = None,
        runtime_config: Optional[Dict[str, Any]] = None,
    ):
        """
        初始化知识库管理器
        
        Args:
            storage_dir: 知识库存储根目录
            config_path: 配置文件路径
        """
        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        
        self.config_path = config_path
        self.index_file = self.storage_dir / "index.json"
        
        # 加载索引
        self.index = self._load_index()

        if runtime_config is None:
            runtime_config = ConfigManager(config_path).config
        
        self._adapter = None
        self._runtime_config = runtime_config

    @property
    def adapter(self) -> LightRAGAdapter:
        """按需初始化外部客户端，使 kb-info 等只读命令无需 API key。"""
        if self._adapter is None:
            self._adapter = LightRAGAdapter(
                working_dir=str(self.storage_dir),
                config_path=self.config_path,
                config=self._runtime_config,
            )
        return self._adapter
    
    def _load_index(self) -> Dict[str, Any]:
        """加载知识库索引"""
        if self.index_file.exists():
            with open(self.index_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        return {"knowledge_bases": {}, "last_update": None}
    
    def _save_index(self):
        """保存知识库索引"""
        self.index["last_update"] = datetime.now().isoformat()
        atomic_write_text(
            str(self.index_file),
            json.dumps(self.index, indent=2, ensure_ascii=False),
        )
    
    def create_kb(
        self,
        subject_name: str,
        description: str = "",
        notes_dir: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        创建新的知识库
        
        Args:
            subject_name: 学科名称
            description: 学科描述
            notes_dir: 笔记目录（可选，如果提供则自动构建图谱）
            
        Returns:
            创建结果
        """
        # 检查是否已存在
        if subject_name in self.index["knowledge_bases"]:
            return {
                "success": False,
                "error": f"Knowledge base '{subject_name}' already exists"
            }
        
        # 创建学科目录
        subject_dir = self.storage_dir / subject_name
        subject_dir.mkdir(parents=True, exist_ok=True)
        
        # 创建元数据
        metadata = {
            "subject_name": subject_name,
            "description": description,
            "created_at": datetime.now().isoformat(),
            "last_update": datetime.now().isoformat(),
            "notes_count": 0,
            "entities_count": 0,
            "relations_count": 0,
            "status": "created",
            "schema_version": self.METADATA_SCHEMA_VERSION,
            "imported_documents": {},
            "failed_documents": {},
            "pending_deletions": [],
        }
        
        # 保存元数据
        metadata_file = subject_dir / "metadata.json"
        atomic_write_text(
            str(metadata_file),
            json.dumps(metadata, indent=2, ensure_ascii=False),
        )
        
        # 更新索引
        self.index["knowledge_bases"][subject_name] = {
            "path": str(subject_dir),
            "created_at": metadata["created_at"],
            "status": "created"
        }
        self._save_index()
        
        # 如果提供了笔记目录，自动构建图谱
        if notes_dir:
            print(f"开始从笔记构建知识图谱: {notes_dir}")
            build_result = self.update_kb(subject_name, notes_dir)
            return {
                "success": build_result.get("success", False),
                "subject": subject_name,
                "metadata": metadata,
                "build_result": build_result
            }
        
        return {
            "success": True,
            "subject": subject_name,
            "metadata": metadata
        }
    
    def load_kb(self, subject_name: str) -> Optional[LightRAGAdapter]:
        """
        加载知识库
        
        Args:
            subject_name: 学科名称
            
        Returns:
            LightRAG适配器实例，如果不存在返回None
        """
        if subject_name not in self.index["knowledge_bases"]:
            return None
        
        # 通过适配器获取RAG实例
        return self.adapter
    
    def update_kb(
        self,
        subject_name: str,
        notes_dir: str,
        note_files: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        更新知识库（从笔记目录）

        Args:
            subject_name: 学科名称
            notes_dir: 笔记目录
            note_files: 可选的精确笔记路径列表；省略时只导入 *_笔记.md

        Returns:
            更新结果
        """
        def result_contract(
            *, status: str, success: bool = False, error: str = "",
            inserted: int = 0, replaced: int = 0, skipped: int = 0,
            failed: int = 0, total: int = 0, failed_files=None,
            unresolved: int = 0,
        ) -> Dict[str, Any]:
            result = {
                "success": success,
                "status": status,
                "inserted": inserted,
                "replaced": replaced,
                "skipped": skipped,
                "failed": failed,
                "total": total,
                "failed_files": failed_files or [],
                "unresolved": unresolved,
                "subject": subject_name,
            }
            if error:
                result["error"] = error
            return result

        if subject_name not in self.index["knowledge_bases"]:
            return result_contract(
                status="failed",
                error=f"Knowledge base '{subject_name}' not found",
                failed=1,
            )

        metadata = self.get_kb_info(subject_name)
        if metadata is None:
            return result_contract(
                status="failed",
                error="Knowledge base metadata not found",
                failed=1,
            )

        metadata_file = self.storage_dir / subject_name / "metadata.json"

        def save_metadata() -> None:
            metadata["last_update"] = datetime.now().isoformat()
            metadata["notes_count"] = len(metadata.get("imported_documents", {}))
            atomic_write_text(
                str(metadata_file),
                json.dumps(metadata, indent=2, ensure_ascii=False),
            )

        schema_version = metadata.get("schema_version")
        has_manifest = isinstance(metadata.get("imported_documents"), dict)
        if schema_version != self.METADATA_SCHEMA_VERSION:
            subject_dir = self.storage_dir / subject_name
            has_storage_artifacts = any(
                path.name != "metadata.json" for path in subject_dir.iterdir()
            )
            is_nonempty_legacy = bool(
                metadata.get("notes_count", 0)
                or metadata.get("entities_count", 0)
                or metadata.get("relations_count", 0)
                or (has_manifest and metadata.get("imported_documents"))
                or has_storage_artifacts
            )
            if is_nonempty_legacy:
                metadata["status"] = "rebuild_required"
                save_metadata()
                self.index["knowledge_bases"][subject_name]["status"] = (
                    "rebuild_required"
                )
                self._save_index()
                return result_contract(
                    status="rebuild_required",
                    error=(
                        "旧知识库缺少文档清单，无法安全增量更新；"
                        "请备份后显式重建"
                    ),
                )
            metadata["schema_version"] = self.METADATA_SCHEMA_VERSION

        imported_documents = metadata.setdefault("imported_documents", {})
        failed_documents = metadata.setdefault("failed_documents", {})
        pending_deletions = metadata.setdefault("pending_deletions", [])

        notes_path = Path(notes_dir)
        if not notes_path.is_dir():
            failed_documents["__update_input__"] = {
                "error_kind": "notes_directory_missing",
                "last_attempt": datetime.now().isoformat(),
            }
            status = "partial" if imported_documents else "failed"
            metadata["status"] = status
            save_metadata()
            self.index["knowledge_bases"][subject_name]["status"] = status
            self._save_index()
            return result_contract(
                status=status,
                error=f"Notes directory not found: {notes_dir}",
                failed=1,
                unresolved=len(failed_documents) + len(pending_deletions),
            )

        # 先恢复上次已提交新版本但未完成的旧文档清理。
        remaining_deletions = []
        for pending in pending_deletions:
            try:
                deletion = self.adapter.delete_document(
                    subject_name, pending.get("document_id", "")
                )
            except Exception:
                deletion = {"success": False}
            if not deletion.get("success"):
                remaining_deletions.append(pending)
        metadata["pending_deletions"] = remaining_deletions

        if note_files is None:
            candidates = sorted(notes_path.glob("*_笔记.md"))
        else:
            candidates = sorted(Path(path) for path in note_files)

        if not candidates:
            failed_documents["__update_input__"] = {
                "error_kind": "no_note_files",
                "last_attempt": datetime.now().isoformat(),
            }
            status = "partial" if imported_documents else "failed"
            metadata["status"] = status
            save_metadata()
            self.index["knowledge_bases"][subject_name]["status"] = status
            self._save_index()
            return result_contract(
                status=status,
                error="没有可导入的 *_笔记.md 文件",
                unresolved=len(failed_documents) + len(remaining_deletions),
            )
        failed_documents.pop("__update_input__", None)

        valid_files = []
        invalid_files = []
        for note_file in candidates:
            if not note_file.is_file() or not note_file.name.endswith("_笔记.md"):
                invalid_files.append(str(note_file))
            else:
                valid_files.append(note_file.resolve())

        inserted = 0
        skipped = 0
        replaced = 0
        failed_files = list(invalid_files)
        for invalid_file in invalid_files:
            failed_documents[Path(invalid_file).name] = {
                "error_kind": "invalid_note_file",
                "last_attempt": datetime.now().isoformat(),
            }

        for note_file in valid_files:
            source_key = note_file.name
            try:
                content_bytes = note_file.read_bytes()
                content = content_bytes.decode("utf-8")
                content_hash = hashlib.sha256(content_bytes).hexdigest()
                document_id = "doc-" + hashlib.sha256(
                    f"{subject_name}:{source_key}:{content_hash}".encode("utf-8")
                ).hexdigest()
                previous = imported_documents.get(source_key)

                if previous and previous.get("sha256") == content_hash:
                    skipped += 1
                    failed_documents.pop(source_key, None)
                    continue

                replacing = previous is not None
                try:
                    insert_result = self.adapter.insert(
                        subject_name,
                        content,
                        document_id=document_id,
                        file_path=str(note_file),
                    )
                except Exception:
                    insert_result = {"success": False}
                if not insert_result.get("success"):
                    failed_files.append(str(note_file))
                    failed_documents[source_key] = {
                        "error_kind": "insert_failed",
                        "last_attempt": datetime.now().isoformat(),
                    }
                    continue

                imported_documents[source_key] = {
                    "sha256": content_hash,
                    "document_id": document_id,
                    "source_name": source_key,
                    "updated_at": datetime.now().isoformat(),
                }
                failed_documents.pop(source_key, None)
                inserted += 1
                if replacing:
                    replaced += 1
                    old_document_id = previous.get("document_id")
                    if old_document_id and old_document_id != document_id:
                        pending = {
                            "source_name": source_key,
                            "document_id": old_document_id,
                        }
                        if pending not in metadata["pending_deletions"]:
                            metadata["pending_deletions"].append(pending)

                # 先原子提交新清单，再清理旧 ID；崩溃后可从 pending_deletions 恢复。
                save_metadata()
                if replacing and old_document_id and old_document_id != document_id:
                    try:
                        delete_result = self.adapter.delete_document(
                            subject_name, old_document_id
                        )
                    except Exception:
                        delete_result = {"success": False}
                    if delete_result.get("success"):
                        metadata["pending_deletions"] = [
                            item
                            for item in metadata["pending_deletions"]
                            if item.get("document_id") != old_document_id
                        ]
                        save_metadata()
            except Exception:
                failed_files.append(str(note_file))
                failed_documents[source_key] = {
                    "error_kind": "read_failed",
                    "last_attempt": datetime.now().isoformat(),
                }

        failed = len(failed_files)
        total = len(candidates)
        unresolved = len(failed_documents) + len(metadata["pending_deletions"])
        if unresolved == 0:
            status = "ready"
            success = True
        elif imported_documents:
            status = "partial"
            success = False
        else:
            status = "failed"
            success = False

        metadata["status"] = status
        save_metadata()

        self.index["knowledge_bases"][subject_name]["status"] = status
        self._save_index()

        return result_contract(
            success=success,
            status=status,
            inserted=inserted,
            replaced=replaced,
            skipped=skipped,
            failed=failed,
            total=total,
            failed_files=failed_files,
            unresolved=unresolved,
        )
    
    def delete_kb(self, subject_name: str) -> Dict[str, Any]:
        """
        删除知识库
        
        Args:
            subject_name: 学科名称
            
        Returns:
            删除结果
        """
        if subject_name not in self.index["knowledge_bases"]:
            return {
                "success": False,
                "error": f"Knowledge base '{subject_name}' not found"
            }
        
        # 删除目录
        subject_dir = self.storage_dir / subject_name
        try:
            if subject_dir.exists():
                shutil.rmtree(subject_dir)
            
            # 更新索引
            del self.index["knowledge_bases"][subject_name]
            self._save_index()
            
            # 从适配器缓存中移除
            if (
                self._adapter is not None
                and subject_name in self._adapter.rag_instances
            ):
                del self._adapter.rag_instances[subject_name]
            
            return {
                "success": True,
                "subject": subject_name
            }
        except Exception as e:
            return {
                "success": False,
                "subject": subject_name,
                "error": str(e)
            }
    
    def list_all_kbs(self) -> List[Dict[str, Any]]:
        """
        列出所有知识库
        
        Returns:
            知识库列表
        """
        result = []
        for subject_name, info in self.index["knowledge_bases"].items():
            kb_info = self.get_kb_info(subject_name)
            if kb_info:
                result.append(kb_info)
        
        return result
    
    def get_kb_info(self, subject_name: str) -> Optional[Dict[str, Any]]:
        """
        获取知识库信息
        
        Args:
            subject_name: 学科名称
            
        Returns:
            知识库信息，不存在返回None
        """
        if subject_name not in self.index["knowledge_bases"]:
            return None
        
        subject_dir = self.storage_dir / subject_name
        metadata_file = subject_dir / "metadata.json"
        
        if metadata_file.exists():
            with open(metadata_file, 'r', encoding='utf-8') as f:
                metadata = json.load(f)
            metadata.setdefault('num_entities', metadata.get('entities_count', 0))
            metadata.setdefault('num_relations', metadata.get('relations_count', 0))
            metadata.setdefault('num_documents', metadata.get('notes_count', 0))
            return metadata

        # 如果元数据不存在，返回基本信息
        return {
            "subject_name": subject_name,
            "path": str(subject_dir),
            "status": "unknown"
        }
    
    def query_kb(
        self,
        subject_name: str,
        question: str,
        mode: str = "hybrid"
    ) -> Optional[str]:
        """
        查询知识库
        
        Args:
            subject_name: 学科名称
            question: 查询问题
            mode: 检索模式
            
        Returns:
            查询结果，如果失败返回None
        """
        if subject_name not in self.index["knowledge_bases"]:
            return None
        
        try:
            return self.adapter.query(subject_name, question, mode)
        except Exception as e:
            print(f"查询失败: {e}")
            return None
    
    def get_statistics(self) -> Dict[str, Any]:
        """
        获取全局统计信息
        
        Returns:
            统计信息
        """
        total_kbs = len(self.index["knowledge_bases"])
        ready_kbs = sum(
            1 for info in self.index["knowledge_bases"].values()
            if info.get("status") == "ready"
        )
        
        return {
            "total_knowledge_bases": total_kbs,
            "ready_knowledge_bases": ready_kbs,
            "storage_dir": str(self.storage_dir),
            "last_update": self.index.get("last_update")
        }


def main():
    """测试知识库管理器"""
    manager = KnowledgeBaseManager(storage_dir="knowledge_bases")
    
    print("=" * 60)
    print("Knowledge Base Manager 测试")
    print("=" * 60)
    
    # 列出所有知识库
    print("\n当前知识库:")
    kbs = manager.list_all_kbs()
    for kb in kbs:
        print(f"  - {kb['subject_name']}: {kb.get('status', 'unknown')}")
    
    # 全局统计
    stats = manager.get_statistics()
    print(f"\n全局统计: {stats}")
    
    # 测试创建新知识库
    test_subject = "Test-Subject-Manager"
    print(f"\n测试创建知识库: {test_subject}")
    
    # 先删除如果存在
    if test_subject in manager.index["knowledge_bases"]:
        manager.delete_kb(test_subject)
    
    result = manager.create_kb(
        subject_name=test_subject,
        description="Test knowledge base for manager"
    )
    print(f"创建结果: {result['success']}")
    
    # 获取知识库信息
    info = manager.get_kb_info(test_subject)
    print(f"知识库信息: {info}")
    
    # 删除测试知识库
    print(f"\n删除测试知识库...")
    del_result = manager.delete_kb(test_subject)
    print(f"删除结果: {del_result['success']}")


if __name__ == "__main__":
    main()
