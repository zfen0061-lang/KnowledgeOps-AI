from kotaemon.base import Document, Param

from .base import BaseReranking


class FastEmbedReranking(BaseReranking):
    """Run FastEmbed's cross-encoder over Kotaemon retrieval candidates."""

    model_name: str = Param("Xenova/ms-marco-MiniLM-L-6-v2")
    threads: int = Param(4)
    batch_size: int = Param(64)
    cache_dir: str | None = Param(None)
    cuda: bool = Param(False)

    @Param.auto(depends_on=["model_name", "threads", "cache_dir", "cuda"])
    def client_(self):
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        return TextCrossEncoder(
            model_name=self.model_name, threads=self.threads, cache_dir=self.cache_dir,
            cuda=self.cuda,
        )

    def run(self, documents: list[Document], query: str) -> list[Document]:
        if not documents:
            return []
        texts = list(dict.fromkeys(doc.text for doc in documents))
        scores = dict(zip(
            texts, self.client_.rerank(query, texts, batch_size=self.batch_size), strict=True,
        ))
        scored = [(scores[doc.text], doc) for doc in documents]
        scored.sort(key=lambda item: item[0], reverse=True)
        for score, doc in scored:
            doc.metadata["reranking_score"] = float(score)
            doc.metadata["reranking_model"] = self.model_name
        return [doc for _, doc in scored]
