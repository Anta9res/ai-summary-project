import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import networkx as nx

from config.prompts import PromptManager
from extensions.knowledge_graph import kb_manager as kb_manager_module
from extensions.knowledge_graph import lightrag_adapter as lightrag_adapter_module
from extensions.knowledge_graph.qa_system import QASystem
from extensions.knowledge_graph.retrieval_tool import KBRetrievalTool
from extensions.mindmap.visualizer import MindmapVisualizer


class _QueryAdapter:
    def __init__(self, result):
        self.result = result

    def query(self, **_kwargs):
        return self.result


def _retrieval_tool(result):
    tool = KBRetrievalTool.__new__(KBRetrievalTool)
    tool.adapter = _QueryAdapter(result)
    tool.storage_dir = "unused"
    return tool


def test_exam_prompt_does_not_invent_certain_exam_claims():
    system_prompt, user_prompt = PromptManager.get_prompt("v3.0")
    prompt = system_prompt + user_prompt

    assert "核心必考" not in prompt
    assert "课件重点" in prompt
    assert "可能考点" in prompt
    assert "题型推测" in prompt
    assert "不得声称“必考”" in prompt
    assert "课件页码或章节" in prompt


@pytest.mark.parametrize("mode", ["naive", "local", "global", "hybrid"])
@pytest.mark.parametrize(
    "empty_result",
    [
        "  \n",
        "No relevant information found.",
        "NO RELEVANT CONTEXT FOUND",
        "No relevant document chunks found.",
        "No relevant context found for the query.",
        "Query returned no results",
        "Sorry, I'm not able to provide an answer to that question.[no-context]",
        {},
        [],
    ],
)
def test_retrieval_reports_empty_evidence_as_no_results(mode, empty_result):
    result = _retrieval_tool(empty_result).search(
        "question", "subject", mode=mode
    )

    assert result["success"] is False
    assert result["status"] == "no_results"
    assert result["result"] == ""
    assert "source" not in result
    assert "result_with_citation" not in result


def test_retrieval_cites_only_non_empty_evidence():
    result = _retrieval_tool("retrieved evidence").search(
        "question", "subject", mode="hybrid"
    )

    assert result["success"] is True
    assert result["status"] == "found"
    assert result["source"] == "Knowledge Base: subject"
    assert "retrieved evidence" in result["result_with_citation"]


def test_qa_reports_retrieval_support_not_answer_quality(monkeypatch):
    qa = QASystem.__new__(QASystem)
    qa.retrieval_tool = SimpleNamespace(
        search=lambda **_kwargs: {
            "success": False,
            "status": "no_results",
            "result": "",
        }
    )
    qa.model = "test-model"
    qa.api_key = ""
    qa.base_url = ""
    qa.conversation_history = []
    qa.qa_pairs = []

    result = qa.ask("unknown", "subject", use_tool=False)

    assert result["supported"] is False
    assert result["support_score"] == 0.0
    assert result["quality_score"] is None
    assert result["sources"] == []
    assert "未检索到可支持答案的课件证据" in result["answer"]


def test_qa_passes_configured_endpoint_to_tool_chat(monkeypatch):
    captured = {}

    def fake_chat_with_tools(**kwargs):
        captured.update(kwargs)
        return "answer", [], []

    monkeypatch.setattr(
        "extensions.knowledge_graph.qa_system.qwen_client.chat_with_tools",
        fake_chat_with_tools,
    )
    qa = QASystem.__new__(QASystem)
    qa.retrieval_tool = SimpleNamespace(
        get_tool_definition=lambda: {}, search=lambda **_kwargs: {}
    )
    qa.model = "configured-model"
    qa.api_key = "secret"
    qa.base_url = "https://provider.example/v1"
    qa.conversation_history = []
    qa.qa_pairs = []

    qa._ask_with_tool("question", "subject", "hybrid")

    assert captured["model"] == "configured-model"
    assert captured["base_url"] == "https://provider.example/v1"


class _InsertAdapter:
    def __init__(self, *_args, **_kwargs):
        self.insert_calls = []
        self.delete_calls = []
        self.events = []
        self.fail_names = set()
        self.fail_deletes = set()
        self.rag_instances = {}

    def insert(self, subject_name, content, document_id=None, file_path=None):
        self.insert_calls.append((subject_name, content, document_id, file_path))
        self.events.append(("insert", document_id))
        if Path(file_path or "").name in self.fail_names:
            return {"success": False}
        return {"success": True}

    def delete_document(self, subject_name, document_id):
        self.delete_calls.append((subject_name, document_id))
        self.events.append(("delete", document_id))
        if document_id in self.fail_deletes:
            return {"success": False}
        return {"success": True}


@pytest.fixture
def kb_manager(tmp_path, monkeypatch):
    monkeypatch.setattr(kb_manager_module, "LightRAGAdapter", _InsertAdapter)
    manager = kb_manager_module.KnowledgeBaseManager(
        storage_dir=str(tmp_path / "knowledge_bases")
    )
    assert manager.create_kb("course")["success"] is True
    return manager


def test_kb_update_only_imports_note_artifacts_and_is_idempotent(kb_manager, tmp_path):
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "01_笔记.md").write_text("version one", encoding="utf-8")
    (notes / "README.md").write_text("not a note", encoding="utf-8")
    (notes / "scratch.md").write_text("not a note", encoding="utf-8")

    first = kb_manager.update_kb("course", str(notes))
    second = kb_manager.update_kb("course", str(notes))

    assert first["success"] is True
    assert first["inserted"] == 1
    assert first["total"] == 1
    assert second["success"] is True
    assert second["inserted"] == 0
    assert second["skipped"] == 1
    assert len(kb_manager.adapter.insert_calls) == 1
    assert kb_manager.get_kb_info("course")["notes_count"] == 1


def test_kb_update_replaces_changed_document_without_inflating_count(
    kb_manager, tmp_path
):
    note = tmp_path / "01_笔记.md"
    note.write_text("version one", encoding="utf-8")
    first = kb_manager.update_kb("course", str(tmp_path), note_files=[str(note)])
    old_document_id = kb_manager.get_kb_info("course")["imported_documents"][note.name][
        "document_id"
    ]

    note.write_text("version two", encoding="utf-8")
    changed = kb_manager.update_kb("course", str(tmp_path), note_files=[str(note)])

    assert first["inserted"] == 1
    assert changed["inserted"] == 1
    assert changed["replaced"] == 1
    assert kb_manager.adapter.delete_calls == [("course", old_document_id)]
    assert kb_manager.adapter.events[-2][0] == "insert"
    assert kb_manager.adapter.events[-1] == ("delete", old_document_id)
    assert kb_manager.get_kb_info("course")["notes_count"] == 1


def test_kb_update_keeps_pending_cleanup_and_recovers_after_delete_failure(
    kb_manager, tmp_path
):
    note = tmp_path / "01_笔记.md"
    note.write_text("version one", encoding="utf-8")
    kb_manager.update_kb("course", str(tmp_path))
    old_id = kb_manager.get_kb_info("course")["imported_documents"][note.name][
        "document_id"
    ]
    kb_manager.adapter.fail_deletes.add(old_id)
    note.write_text("version two", encoding="utf-8")

    partial = kb_manager.update_kb("course", str(tmp_path))
    metadata = kb_manager.get_kb_info("course")

    assert partial["success"] is False
    assert partial["status"] == "partial"
    assert metadata["pending_deletions"][0]["document_id"] == old_id
    assert metadata["imported_documents"][note.name]["sha256"] != ""

    kb_manager.adapter.fail_deletes.clear()
    recovered = kb_manager.update_kb("course", str(tmp_path))

    assert recovered["success"] is True
    assert kb_manager.get_kb_info("course")["pending_deletions"] == []


def test_kb_legacy_nonempty_metadata_requires_explicit_rebuild(kb_manager, tmp_path):
    metadata_path = Path(kb_manager.storage_dir) / "course" / "metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata.pop("schema_version", None)
    metadata.pop("imported_documents", None)
    metadata["notes_count"] = 3
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    note = tmp_path / "01_笔记.md"
    note.write_text("content", encoding="utf-8")

    result = kb_manager.update_kb("course", str(tmp_path))

    assert result["success"] is False
    assert result["status"] == "rebuild_required"
    assert result["inserted"] == 0
    assert kb_manager.adapter.insert_calls == []


def test_kb_any_nonempty_old_schema_requires_rebuild(kb_manager, tmp_path):
    metadata_path = Path(kb_manager.storage_dir) / "course" / "metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["schema_version"] = 1
    metadata["notes_count"] = 0
    metadata["imported_documents"] = {}
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    subject_dir = metadata_path.parent
    (subject_dir / "graph_chunk_entity_relation.graphml").write_text(
        "graph", encoding="utf-8"
    )
    note = tmp_path / "01_笔记.md"
    note.write_text("content", encoding="utf-8")

    result = kb_manager.update_kb("course", str(tmp_path))

    assert result["status"] == "rebuild_required"
    assert kb_manager.adapter.insert_calls == []


@pytest.mark.parametrize("missing_kind", ["subject", "directory"])
def test_kb_early_failures_use_complete_result_contract(
    kb_manager, tmp_path, missing_kind
):
    if missing_kind == "subject":
        result = kb_manager.update_kb("missing", str(tmp_path))
    else:
        result = kb_manager.update_kb("course", str(tmp_path / "missing"))

    for field in (
        "success", "status", "inserted", "replaced", "skipped", "failed", "total"
    ):
        assert field in result
    assert result["success"] is False
    assert result["status"] == "failed"


def test_kb_global_failure_is_not_hidden_by_later_targeted_success(kb_manager, tmp_path):
    broken = tmp_path / "broken_笔记.md"
    good = tmp_path / "good_笔记.md"
    broken.write_text("broken", encoding="utf-8")
    good.write_text("good", encoding="utf-8")
    kb_manager.adapter.fail_names.add(broken.name)
    first = kb_manager.update_kb("course", str(tmp_path))
    assert first["status"] == "partial"

    targeted = kb_manager.update_kb(
        "course", str(tmp_path), note_files=[str(good)]
    )

    assert targeted["success"] is False
    assert targeted["status"] == "partial"
    assert broken.name in kb_manager.get_kb_info("course")["failed_documents"]


def test_kb_adapter_exception_is_recorded_instead_of_escaping(kb_manager, tmp_path):
    note = tmp_path / "broken_笔记.md"
    note.write_text("content", encoding="utf-8")

    def raise_insert(*_args, **_kwargs):
        raise RuntimeError("network boom")

    kb_manager.adapter.insert = raise_insert

    result = kb_manager.update_kb("course", str(tmp_path))

    assert result["success"] is False
    assert result["status"] == "failed"
    assert result["failed"] == 1
    assert note.name in kb_manager.get_kb_info("course")["failed_documents"]


def test_kb_pending_delete_exception_remains_recoverable(kb_manager, tmp_path):
    metadata_path = Path(kb_manager.storage_dir) / "course" / "metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["pending_deletions"] = [
        {"source_name": "old_笔记.md", "document_id": "old-id"}
    ]
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    note = tmp_path / "current_笔记.md"
    note.write_text("content", encoding="utf-8")

    def raise_delete(*_args, **_kwargs):
        raise RuntimeError("delete unavailable")

    kb_manager.adapter.delete_document = raise_delete

    result = kb_manager.update_kb("course", str(tmp_path))

    assert result["status"] == "partial"
    assert kb_manager.get_kb_info("course")["pending_deletions"][0][
        "document_id"
    ] == "old-id"


def test_missing_notes_directory_persists_non_ready_status(kb_manager, tmp_path):
    note = tmp_path / "good_笔记.md"
    note.write_text("good", encoding="utf-8")
    assert kb_manager.update_kb("course", str(tmp_path))["status"] == "ready"

    result = kb_manager.update_kb("course", str(tmp_path / "missing"))

    assert result["status"] == "partial"
    assert kb_manager.get_kb_info("course")["status"] == "partial"
    assert kb_manager.index["knowledge_bases"]["course"]["status"] == "partial"


def test_kb_update_failure_is_not_reported_ready(kb_manager, tmp_path):
    note = tmp_path / "broken_笔记.md"
    note.write_text("content", encoding="utf-8")
    kb_manager.adapter.fail_names.add(note.name)

    result = kb_manager.update_kb("course", str(tmp_path))

    assert result["success"] is False
    assert result["status"] == "failed"
    assert result["failed"] == 1
    assert kb_manager.get_kb_info("course")["status"] == "failed"
    assert kb_manager.index["knowledge_bases"]["course"]["status"] == "failed"


def test_kb_update_can_target_one_explicit_note(kb_manager, tmp_path):
    first = tmp_path / "01_笔记.md"
    second = tmp_path / "02_笔记.md"
    first.write_text("one", encoding="utf-8")
    second.write_text("two", encoding="utf-8")

    result = kb_manager.update_kb(
        "course", str(tmp_path), note_files=[str(second)]
    )

    assert result["total"] == 1
    assert kb_manager.adapter.insert_calls[0][3] == str(second.resolve())


def test_kb_metadata_is_valid_json_after_update(kb_manager, tmp_path):
    note = tmp_path / "01_笔记.md"
    note.write_text("one", encoding="utf-8")
    kb_manager.update_kb("course", str(tmp_path))

    metadata_path = Path(kb_manager.storage_dir) / "course" / "metadata.json"
    assert json.loads(metadata_path.read_text(encoding="utf-8"))["notes_count"] == 1


def test_lightrag_uses_separate_llm_and_embedding_clients(tmp_path, monkeypatch):
    clients = []

    def fake_openai(**kwargs):
        clients.append(kwargs)
        return SimpleNamespace()

    monkeypatch.setattr(lightrag_adapter_module, "OpenAI", fake_openai)
    config = {
        "knowledge_graph": {
            "llm": {
                "provider": "openai_compatible",
                "name": "chat-model",
                "api_key": "chat-key",
                "base_url": "https://chat.example/v1",
            },
            "embedding": {
                "provider": "dashscope",
                "name": "embedding-model",
                "api_key": "embedding-key",
                "base_url": "https://embedding.example/v1",
                "dimension": 768,
            },
        }
    }

    adapter = lightrag_adapter_module.LightRAGAdapter(
        working_dir=str(tmp_path), config=config
    )

    assert clients == [
        {"api_key": "chat-key", "base_url": "https://chat.example/v1"},
        {"api_key": "embedding-key", "base_url": "https://embedding.example/v1"},
    ]
    assert adapter.llm_model == "chat-model"
    assert adapter.embedding_model == "embedding-model"
    assert adapter.embedding_dimension == 768


@pytest.mark.parametrize("status", ["failed", "processing", "pending"])
def test_lightrag_insert_requires_processed_track_status(
    tmp_path, monkeypatch, status
):
    monkeypatch.setattr(
        lightrag_adapter_module,
        "OpenAI",
        lambda **_kwargs: SimpleNamespace(),
    )
    config = {
        "knowledge_graph": {
            "llm": {
                "name": "chat", "api_key": "key", "base_url": "https://chat"
            },
            "embedding": {
                "name": "embed", "api_key": "key2", "base_url": "https://embed",
                "dimension": 4,
            },
        }
    }
    adapter = lightrag_adapter_module.LightRAGAdapter(
        working_dir=str(tmp_path), config=config
    )

    class FakeRAG:
        async def ainsert(self, *_args, **_kwargs):
            return "track-1"

        async def aget_docs_by_track_id(self, _track_id):
            return {"doc-1": SimpleNamespace(status=status)}

    monkeypatch.setattr(adapter, "get_or_create_rag", lambda _subject: FakeRAG())

    result = adapter.insert("course", "content", document_id="doc-1")

    assert result["success"] is False
    assert result["status"] == "processing_failed"


def test_lightrag_insert_accepts_only_processed_track(tmp_path, monkeypatch):
    monkeypatch.setattr(
        lightrag_adapter_module,
        "OpenAI",
        lambda **_kwargs: SimpleNamespace(),
    )
    config = {
        "knowledge_graph": {
            "llm": {
                "name": "chat", "api_key": "key", "base_url": "https://chat"
            },
            "embedding": {
                "name": "embed", "api_key": "key2", "base_url": "https://embed",
                "dimension": 4,
            },
        }
    }
    adapter = lightrag_adapter_module.LightRAGAdapter(
        working_dir=str(tmp_path), config=config
    )

    class FakeRAG:
        async def ainsert(self, *_args, **_kwargs):
            return "track-1"

        async def aget_docs_by_track_id(self, _track_id):
            return {"doc-1": SimpleNamespace(status="processed")}

    monkeypatch.setattr(adapter, "get_or_create_rag", lambda _subject: FakeRAG())

    result = adapter.insert("course", "content", document_id="doc-1")

    assert result["success"] is True
    assert result["track_id"] == "track-1"


def test_lightrag_first_insert_initializes_before_insert_event_loop(
    tmp_path, monkeypatch
):
    import lightrag.kg.shared_storage as shared_storage

    monkeypatch.setattr(
        lightrag_adapter_module,
        "OpenAI",
        lambda **_kwargs: SimpleNamespace(),
    )

    async def fake_initialize_pipeline_status():
        return None

    monkeypatch.setattr(
        shared_storage,
        "initialize_pipeline_status",
        fake_initialize_pipeline_status,
    )

    class FakeLightRAG:
        def __init__(self, **_kwargs):
            self.initialized = False

        async def initialize_storages(self):
            self.initialized = True

        async def ainsert(self, *_args, **_kwargs):
            assert self.initialized is True
            return "track-first"

        async def aget_docs_by_track_id(self, _track_id):
            return {"doc-first": SimpleNamespace(status="processed")}

    monkeypatch.setattr(lightrag_adapter_module, "LightRAG", FakeLightRAG)
    config = {
        "knowledge_graph": {
            "llm": {
                "name": "chat", "api_key": "key", "base_url": "https://chat"
            },
            "embedding": {
                "name": "embed", "api_key": "key2", "base_url": "https://embed",
                "dimension": 4,
            },
        }
    }
    adapter = lightrag_adapter_module.LightRAGAdapter(
        working_dir=str(tmp_path), config=config
    )

    result = adapter.insert(
        "course", "content", document_id="doc-first", file_path="note.md"
    )

    assert result["success"] is True
    assert result["track_id"] == "track-first"


def test_interactive_mindmap_does_not_write_root_lib_directory(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    graph = nx.Graph()
    graph.add_edge("course", "chapter")
    output = tmp_path / "mindmap.html"

    assert MindmapVisualizer().render_interactive(graph, str(output)) is True

    assert output.exists()
    assert not (tmp_path / "lib").exists()

    clustered_output = tmp_path / "clustered.html"
    assert MindmapVisualizer().create_clustered_visualization(
        graph, str(clustered_output), format="html"
    ) is True
    assert clustered_output.exists()
    assert not (tmp_path / "lib").exists()
