"""Hybrid retrieval: BM25 (always available, good for French keywords) fused with dense embeddings
(ChromaDB's default ONNX MiniLM model, no torch) using reciprocal rank fusion.

Chroma runs in-memory (EphemeralClient): document text is not persisted by the vector store. If the embedding
model cannot be loaded (offline, RAG_EMBEDDINGS=off) retrieval transparently runs on BM25 only and reports it.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from typing import Any

from rank_bm25 import BM25Okapi

from app.core.text import tokenize

log = logging.getLogger(__name__)


@dataclass
class Hit:
    id: str
    score: float
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)
    retrieval: str = "bm25"


class _Namespace:
    def __init__(self) -> None:
        self.ids: list[str] = []
        self.texts: list[str] = []
        self.metas: list[dict[str, Any]] = []
        self.tokens: list[list[str]] = []
        self.bm25: BM25Okapi | None = None

    def rebuild(self) -> None:
        self.bm25 = BM25Okapi(self.tokens) if self.tokens and any(self.tokens) else None


class HybridIndex:
    def __init__(self, embeddings: str = "auto") -> None:
        self._lock = threading.RLock()
        self._ns: dict[str, _Namespace] = {}
        self._chroma = None
        self._ef = None
        self.embedding_state = "disabled" if embeddings == "off" else "pending"
        self.embedding_error: str | None = None

    # ------------------------------------------------------------- embeddings
    def init_embeddings(self) -> None:
        """Load the embedding model (may download ~80 MB the first time). Safe to call in a thread."""
        if self.embedding_state == "disabled":
            return
        self.embedding_state = "loading"
        try:
            import chromadb
            from chromadb.utils import embedding_functions

            ef = embedding_functions.DefaultEmbeddingFunction()
            ef(["warm-up"])  # forces model download / load now
            client = chromadb.EphemeralClient(settings=chromadb.Settings(anonymized_telemetry=False))
            with self._lock:
                self._ef, self._chroma = ef, client
                for name, ns in self._ns.items():
                    self._upsert_dense(name, ns.ids, ns.texts, ns.metas)
            self.embedding_state = "ready"
            log.info("Dense embeddings ready (ONNX all-MiniLM-L6-v2)")
        except Exception as exc:  # noqa: BLE001 - retrieval must keep working
            self.embedding_state = "unavailable"
            self.embedding_error = f"{type(exc).__name__}: {exc}"[:300]
            log.warning("Dense embeddings unavailable, using BM25 only: %s", self.embedding_error)

    @property
    def mode(self) -> str:
        return "hybrid" if self.embedding_state == "ready" else "bm25"

    def _collection(self, name: str):
        return self._chroma.get_or_create_collection(name=f"ns_{name}", embedding_function=self._ef,
                                                     metadata={"hnsw:space": "cosine"})

    def _upsert_dense(self, name: str, ids: list[str], texts: list[str], metas: list[dict[str, Any]]) -> None:
        if not self._chroma or not ids:
            return
        clean = [{k: v for k, v in m.items() if isinstance(v, (str, int, float, bool))} or {"_": 0} for m in metas]
        col = self._collection(name)
        for i in range(0, len(ids), 256):
            col.upsert(ids=ids[i : i + 256], documents=texts[i : i + 256], metadatas=clean[i : i + 256])

    # ------------------------------------------------------------------ write
    def add(self, namespace: str, items: list[tuple[str, str, dict[str, Any]]]) -> None:
        with self._lock:
            ns = self._ns.setdefault(namespace, _Namespace())
            existing = {id_: i for i, id_ in enumerate(ns.ids)}
            for id_, text, meta in items:
                if id_ in existing:
                    i = existing[id_]
                    ns.texts[i], ns.metas[i], ns.tokens[i] = text, meta, tokenize(text)
                else:
                    ns.ids.append(id_)
                    ns.texts.append(text)
                    ns.metas.append(meta)
                    ns.tokens.append(tokenize(text))
            ns.rebuild()
            if self.embedding_state == "ready":
                try:
                    self._upsert_dense(namespace, [i[0] for i in items], [i[1] for i in items], [i[2] for i in items])
                except Exception as exc:  # noqa: BLE001
                    log.warning("Dense upsert failed: %s", exc)

    def remove_where(self, namespace: str, key: str, value: Any) -> None:
        with self._lock:
            ns = self._ns.get(namespace)
            if not ns:
                return
            keep = [i for i, m in enumerate(ns.metas) if m.get(key) != value]
            removed = [ns.ids[i] for i in range(len(ns.ids)) if i not in set(keep)]
            ns.ids = [ns.ids[i] for i in keep]
            ns.texts = [ns.texts[i] for i in keep]
            ns.metas = [ns.metas[i] for i in keep]
            ns.tokens = [ns.tokens[i] for i in keep]
            ns.rebuild()
            if self._chroma and removed:
                try:
                    self._collection(namespace).delete(ids=removed)
                except Exception:  # noqa: BLE001
                    pass

    def count(self, namespace: str) -> int:
        ns = self._ns.get(namespace)
        return len(ns.ids) if ns else 0

    # ------------------------------------------------------------------- read
    def search(self, namespace: str, query: str, *, k: int = 8, where: dict[str, Any] | None = None) -> list[Hit]:
        with self._lock:
            ns = self._ns.get(namespace)
            if not ns or not ns.ids:
                return []
            allowed = None
            if where:
                allowed = {i for i, m in enumerate(ns.metas) if all(m.get(a) == b for a, b in where.items())}
            rankings: list[list[int]] = []
            bm25_rank: list[int] = []
            q_tokens = tokenize(query)
            if ns.bm25 and q_tokens:
                scores = ns.bm25.get_scores(q_tokens)
                order = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
                bm25_rank = [i for i in order if scores[i] > 0 and (allowed is None or i in allowed)][: k * 4]
                rankings.append(bm25_rank)
            dense_rank: list[int] = []
            if self.embedding_state == "ready" and self._chroma:
                try:
                    res = self._collection(namespace).query(
                        query_texts=[query], n_results=min(k * 4, len(ns.ids)), where=where or None
                    )
                    index = {id_: i for i, id_ in enumerate(ns.ids)}
                    dists = res.get("distances", [[]])[0]
                    for id_, dist in zip(res.get("ids", [[]])[0], dists):
                        if id_ in index and dist < 0.85:  # drop clearly unrelated neighbours
                            dense_rank.append(index[id_])
                    rankings.append(dense_rank)
                except Exception as exc:  # noqa: BLE001
                    log.warning("Dense query failed: %s", exc)
            fused: dict[int, float] = {}
            for ranking in rankings:
                for rank, i in enumerate(ranking):
                    fused[i] = fused.get(i, 0.0) + 1.0 / (60 + rank)
            top = sorted(fused, key=fused.get, reverse=True)[:k]
            hits = []
            for i in top:
                kind = "hybrid" if (i in bm25_rank and i in dense_rank) else ("dense" if i in dense_rank else "bm25")
                hits.append(Hit(id=ns.ids[i], score=round(fused[i], 5), text=ns.texts[i], metadata=ns.metas[i], retrieval=kind))
            return hits


_index: HybridIndex | None = None


def get_index() -> HybridIndex:
    global _index
    if _index is None:
        from app.core.config import get_settings

        _index = HybridIndex(get_settings().rag_embeddings)
    return _index


def reset_index(embeddings: str = "off") -> HybridIndex:
    global _index
    _index = HybridIndex(embeddings)
    return _index
