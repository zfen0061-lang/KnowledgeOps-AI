"""Static Alembic metadata. File collection tables have a separate factory."""


def application_metadata():
    from ktem.db import models  # noqa: F401
    from ktem.embeddings.db import EmbeddingTable
    from ktem.index.models import Index
    from ktem.llms.db import LLMTable
    from ktem.mcp.db import MCPTable
    from ktem.rerankings.db import RerankingTable
    from ktem.research.schema import research_metadata
    from kotaemon.storages.docstores.mysql_fulltext import fulltext_metadata

    return [
        Index.metadata,
        EmbeddingTable.metadata,
        LLMTable.metadata,
        MCPTable.metadata,
        RerankingTable.metadata,
        research_metadata,
        fulltext_metadata,
    ]
