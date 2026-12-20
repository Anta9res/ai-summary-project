"""Deprecated compatibility boundary for the old single-client KG builder.

The original implementation reused one endpoint and API key for both chat and
embeddings.  That violates the accepted independent-route contract, so new code
must use :class:`KnowledgeBaseManager` and the explicit
``knowledge_graph.llm`` / ``knowledge_graph.embedding`` configuration.
"""


class KnowledgeGraphBuilder:
    """Removed experimental API retained only to fail with migration guidance."""

    def __init__(self, *args, **kwargs):
        raise RuntimeError(
            "KnowledgeGraphBuilder 已弃用，因为它会混用 LLM 与 Embedding 密钥。"
            "请改用 extensions.knowledge_graph.kb_manager.KnowledgeBaseManager。"
        )
