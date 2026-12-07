from kotaemon.base import Document, Param

from .base import BaseReranking


class FastEmbedReranking(BaseReranking):
    """Run FastEmbed's cross-encoder over Kotaemon retrieval candidates."""

    model_name: str = Param("Xenova/ms-marco-MiniLM-L-6-v2")
    threads: int = Param(4)

    @Param.auto(depends_on=["model_name", "threads"])
    def client_(self):
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        return TextCrossEncoder(model_name=self.model_name, threads=self.threads)

    def run(self, documents: list[Document], query: str) -> list[Document]:
        if not documents:
            return []
        scores = self.client_.rerank(query, [doc.text for doc in documents])
        scored = list(zip(scores, documents, strict=True))
        scored.sort(key=lambda item: item[0], reverse=True)
        for score, doc in scored:
            doc.metadata["reranking_score"] = float(score)
            doc.metadata["reranking_model"] = self.model_name
        return [doc for _, doc in scored]
