from __future__ import annotations

import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter
from typing import Optional, Sequence, cast

from theflow.settings import settings as flowsettings

from kotaemon.base import BaseComponent, Document, RetrievedDocument
from kotaemon.embeddings import BaseEmbeddings
from kotaemon.storages import BaseDocumentStore, BaseVectorStore

from .base import BaseIndexing, BaseRetrieval
from .rankings import BaseReranking, LLMReranking

VECTOR_STORE_FNAME = "vectorstore"
DOC_STORE_FNAME = "docstore"


def reciprocal_rank_fusion(vector_docs, lexical_docs, lexical_weight=0.65):
    """Combine ranks without comparing vector distances with BM25 scores."""
    scores = defaultdict(float)
    documents = {}
    for documents_in_rank_order, weight in ((vector_docs, 1.0), (lexical_docs, lexical_weight)):
        seen = set()
        for rank, doc in enumerate(documents_in_rank_order, 1):
            if doc.doc_id in seen:
                continue
            seen.add(doc.doc_id)
            documents[doc.doc_id] = doc
            scores[doc.doc_id] += weight / (60 + rank)
    return [
        RetrievedDocument(**documents[key].to_dict(), score=scores[key])
        for key in sorted(scores, key=scores.__getitem__, reverse=True)
    ]


class VectorIndexing(BaseIndexing):
    """Ingest the document, run through the embedding, and store the embedding in a
    vector store.

    This pipeline supports the following set of inputs:
        - List of documents
        - List of texts
    """

    cache_dir: Optional[str] = getattr(flowsettings, "KH_CHUNKS_OUTPUT_DIR", None)
    vector_store: BaseVectorStore
    doc_store: Optional[BaseDocumentStore] = None
    embedding: BaseEmbeddings
    count_: int = 0

    def to_retrieval_pipeline(self, *args, **kwargs):
        """Convert the indexing pipeline to a retrieval pipeline"""
        return VectorRetrieval(
            vector_store=self.vector_store,
            doc_store=self.doc_store,
            embedding=self.embedding,
            **kwargs,
        )

    def write_chunk_to_file(self, docs: list[Document]):
        # save the chunks content into markdown format
        if self.cache_dir:
            file_name = docs[0].metadata.get("file_name")
            if not file_name:
                return

            file_name = Path(file_name)
            for i in range(len(docs)):
                markdown_content = ""
                if "page_label" in docs[i].metadata:
                    page_label = str(docs[i].metadata["page_label"])
                    markdown_content += f"Page label: {page_label}"
                if "file_name" in docs[i].metadata:
                    filename = docs[i].metadata["file_name"]
                    markdown_content += f"\nFile name: {filename}"
                if "section" in docs[i].metadata:
                    section = docs[i].metadata["section"]
                    markdown_content += f"\nSection: {section}"
                if "type" in docs[i].metadata:
                    if docs[i].metadata["type"] == "image":
                        image_origin = docs[i].metadata["image_origin"]
                        image_origin = f'<p><img src="{image_origin}"></p>'
                        markdown_content += f"\nImage origin: {image_origin}"
                if docs[i].text:
                    markdown_content += f"\ntext:\n{docs[i].text}"

                with open(
                    Path(self.cache_dir) / f"{file_name.stem}_{self.count_+i}.md",
                    "w",
                    encoding="utf-8",
                ) as f:
                    f.write(markdown_content)

    def add_to_docstore(self, docs: list[Document]):
        if self.doc_store:
            print("Adding documents to doc store")
            self.doc_store.add(docs)

    def add_to_vectorstore(self, docs: list[Document]):
        # in case we want to skip embedding
        if self.vector_store:
            print(f"Getting embeddings for {len(docs)} nodes")
            embeddings = self.embedding(docs)
            print("Adding embeddings to vector store")
            self.vector_store.add(
                embeddings=embeddings,
                ids=[t.doc_id for t in docs],
            )

    def run(self, text: str | list[str] | Document | list[Document]):
        input_: list[Document] = []
        if not isinstance(text, list):
            text = [text]

        for item in cast(list, text):
            if isinstance(item, str):
                input_.append(Document(text=item, id_=str(uuid.uuid4())))
            elif isinstance(item, Document):
                input_.append(item)
            else:
                raise ValueError(
                    f"Invalid input type {type(item)}, should be str or Document"
                )

        self.add_to_vectorstore(input_)
        self.add_to_docstore(input_)
        self.write_chunk_to_file(input_)
        self.count_ += len(input_)


class VectorRetrieval(BaseRetrieval):
    """Retrieve list of documents from vector store"""

    vector_store: BaseVectorStore
    doc_store: Optional[BaseDocumentStore] = None
    embedding: BaseEmbeddings
    rerankers: Sequence[BaseReranking] = []
    top_k: int = 5
    first_round_top_k_mult: int = 10
    retrieval_mode: str = "hybrid"  # vector, text, hybrid

    def _filter_docs(
        self, documents: list[RetrievedDocument], top_k: int | None = None
    ):
        if top_k:
            documents = documents[:top_k]
        return documents

    def run(
        self, text: str | Document, top_k: Optional[int] = None, **kwargs
    ) -> list[RetrievedDocument]:
        """Retrieve a list of documents from vector store

        Args:
            text: the text to retrieve similar documents
            top_k: number of top similar documents to return

        Returns:
            list[RetrievedDocument]: list of retrieved documents
        """
        if top_k is None:
            top_k = self.top_k

        do_extend = kwargs.pop("do_extend", False)
        thumbnail_count = kwargs.pop("thumbnail_count", 3)
        profile = kwargs.pop("timings", None)
        lexical_weight = kwargs.pop("lexical_weight", 0.65)
        lexical_options = kwargs.pop("lexical_options", {})
        trace = kwargs.pop("candidate_trace", None)
        evidence_prior = kwargs.pop("evidence_prior", None)
        dense_k = kwargs.pop("dense_k", None)
        lexical_k = kwargs.pop("lexical_k", None)
        rerank_k = kwargs.pop("rerank_k", 40)
        if any(value is not None and value < 1 for value in (dense_k, lexical_k, rerank_k)):
            raise ValueError("Candidate limits must be positive.")

        def timed(label, operation):
            if profile is None:
                return operation()
            start = perf_counter()
            result = operation()
            profile[label] = (perf_counter() - start) * 1000
            return result

        if do_extend:
            top_k_first_round = top_k * self.first_round_top_k_mult
        else:
            top_k_first_round = top_k
        dense_k = dense_k or top_k_first_round
        lexical_k = lexical_k or top_k_first_round

        if self.doc_store is None:
            raise ValueError(
                "doc_store is not provided. Please provide a doc_store to "
                "retrieve the documents"
            )

        result: list[RetrievedDocument] = []
        # TODO: should declare scope directly in the run params
        scope = kwargs.pop("scope", None)
        emb: list[float]

        if self.retrieval_mode == "vector":
            emb = timed("embedding_ms", lambda: self.embedding(text)[0].embedding)
            _, scores, ids = timed("dense_query_ms", lambda: self.vector_store.query(
                embedding=emb, top_k=dense_k, doc_ids=scope, **kwargs
            ))
            if trace is not None:
                trace["dense"] = list(zip(ids, map(float, scores), strict=True))
            docs = timed("dense_hydration_ms", lambda: self.doc_store.get(ids))
            by_id = {doc.doc_id: doc for doc in docs}
            result = [
                RetrievedDocument(**by_id[doc_id].to_dict(), score=score)
                for doc_id, score in zip(ids, scores) if doc_id in by_id
            ]
        elif self.retrieval_mode == "text":
            query = text.text if isinstance(text, Document) else text
            docs = []
            if scope:
                docs = timed("fulltext_ms", lambda: self.doc_store.query(
                    query, top_k=lexical_k, doc_ids=scope, **lexical_options
                ))
            if trace is not None:
                trace["lexical"] = [(doc.doc_id, doc.metadata.get("lexical_score")) for doc in docs]
            result = [RetrievedDocument(**doc.to_dict(), score=-1.0) for doc in docs]
        elif self.retrieval_mode == "hybrid":
            emb = timed("embedding_ms", lambda: self.embedding(text)[0].embedding)

            def query_vectorstore():
                _, scores, ids = timed("dense_query_ms", lambda: self.vector_store.query(
                    embedding=emb, top_k=dense_k, doc_ids=scope, **kwargs
                ))
                if trace is not None:
                    trace["dense"] = list(zip(ids, map(float, scores), strict=True))
                found = {doc.doc_id: doc for doc in timed("dense_hydration_ms", lambda: self.doc_store.get(ids))}
                return [found[key] for key in ids if key in found]

            def query_docstore():
                query = text.text if isinstance(text, Document) else text
                return timed("fulltext_ms", lambda: self.doc_store.query(
                    query, top_k=lexical_k, doc_ids=scope, **lexical_options
                )) if scope else []

            with ThreadPoolExecutor(max_workers=2) as executor:
                vector_result = executor.submit(query_vectorstore)
                lexical_result = executor.submit(query_docstore)
                vector_docs, lexical_docs = vector_result.result(), lexical_result.result()
            if trace is not None:
                trace["lexical"] = [(doc.doc_id, doc.metadata.get("lexical_score")) for doc in lexical_docs]
            result = timed("fusion_ms", lambda: reciprocal_rank_fusion(vector_docs, lexical_docs, lexical_weight))

        # use additional reranker to re-order the document list
        if trace is not None:
            trace["candidates"] = [doc.doc_id for doc in result]
            trace["fusion_scores"] = [doc.score for doc in result]
        if self.rerankers and text:
            prior = {doc.doc_id: evidence_prior(doc) for doc in result} if evidence_prior else {}

            def blend_evidence(documents):
                if not any(prior.values()):
                    return documents
                # Use ranks so model scores and evidence scores do not need a shared scale.
                return [
                    doc for rank, doc in sorted(
                        enumerate(documents, 1),
                        key=lambda item: (1 + prior.get(item[1].doc_id, 0.0)) / (12 + item[0]),
                        reverse=True,
                    )
                ]

            def rerank():
                ranked = result
                for reranker in self.rerankers:
                    if isinstance(reranker, LLMReranking):
                        ranked = self._filter_docs(ranked, top_k=top_k)
                    ranked = reranker.run(documents=ranked, query=text)
                return blend_evidence(ranked)

            if self.retrieval_mode == "hybrid":
                result = blend_evidence(result)[:max(rerank_k, top_k)]
            if trace is not None:
                trace["reranked"] = [doc.doc_id for doc in result]
            result = timed("reranker_ms", rerank)
            if trace is not None:
                trace["reranked_order"] = [doc.doc_id for doc in result]

        result = self._filter_docs(result, top_k=top_k)
        print(f"Got raw {len(result)} retrieved documents")

        # add page thumbnails to the result if exists
        thumbnail_doc_ids: set[str] = set()
        # we should copy the text from retrieved text chunk
        # to the thumbnail to get relevant LLM score correctly
        text_thumbnail_docs: dict[str, RetrievedDocument] = {}

        non_thumbnail_docs = []
        raw_thumbnail_docs = []
        for doc in result:
            if doc.metadata.get("type") == "thumbnail":
                # change type to image to display on UI
                doc.metadata["type"] = "image"
                raw_thumbnail_docs.append(doc)
                continue
            if (
                "thumbnail_doc_id" in doc.metadata
                and len(thumbnail_doc_ids) < thumbnail_count
            ):
                thumbnail_id = doc.metadata["thumbnail_doc_id"]
                thumbnail_doc_ids.add(thumbnail_id)
                text_thumbnail_docs[thumbnail_id] = doc
            else:
                non_thumbnail_docs.append(doc)

        linked_thumbnail_docs = self.doc_store.get(list(thumbnail_doc_ids))
        print(
            "thumbnail docs",
            len(linked_thumbnail_docs),
            "non-thumbnail docs",
            len(non_thumbnail_docs),
            "raw-thumbnail docs",
            len(raw_thumbnail_docs),
        )
        additional_docs = []

        for thumbnail_doc in linked_thumbnail_docs:
            text_doc = text_thumbnail_docs[thumbnail_doc.doc_id]
            doc_dict = thumbnail_doc.to_dict()
            doc_dict["_id"] = text_doc.doc_id
            doc_dict["content"] = text_doc.content
            doc_dict["metadata"]["type"] = "image"
            for key in text_doc.metadata:
                if key not in doc_dict["metadata"]:
                    doc_dict["metadata"][key] = text_doc.metadata[key]

            additional_docs.append(RetrievedDocument(**doc_dict, score=text_doc.score))

        result = additional_docs + non_thumbnail_docs

        if not result:
            # return output from raw retrieved thumbnails
            result = self._filter_docs(raw_thumbnail_docs, top_k=thumbnail_count)

        return result


class TextVectorQA(BaseComponent):
    retrieving_pipeline: BaseRetrieval
    qa_pipeline: BaseComponent

    def run(self, question, **kwargs):
        retrieved_documents = self.retrieving_pipeline(question, **kwargs)
        return self.qa_pipeline(question, retrieved_documents, **kwargs)
