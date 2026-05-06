from __future__ import annotations

import hashlib
import math
import os
import re
import uuid
from pathlib import Path
from typing import Any, Callable

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]")
_EMBEDDER_CACHE: dict[tuple[str, bool], Callable[[list[str]], list[list[float]]]] = {}
_QDRANT_CLIENT_CACHE: dict[str, Any] = {}


def build_sentence_embedder(model_name: str, local_files_only: bool = False) -> Callable[[list[str]], list[list[float]]]:
    cache_key = (str(model_name), bool(local_files_only))
    cached = _EMBEDDER_CACHE.get(cache_key)
    if cached is not None:
        return cached
    if local_files_only:
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        os.environ["HF_DATASETS_OFFLINE"] = "1"
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(model_name, local_files_only=local_files_only)

    def _embed(texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = model.encode(texts, normalize_embeddings=True)
        return [list(map(float, row)) for row in vectors]

    _EMBEDDER_CACHE[cache_key] = _embed
    return _embed


def _tokenize_sparse(text: str) -> list[str]:
    raw = str(text or "").lower()
    tokens: list[str] = []
    for unit in _TOKEN_RE.findall(raw):
        unit = unit.strip()
        if not unit:
            continue
        tokens.append(unit)
    compact = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", raw)
    for n in (2, 3):
        if len(compact) < n:
            continue
        for idx in range(len(compact) - n + 1):
            gram = compact[idx: idx + n]
            if gram:
                tokens.append(gram)
    return tokens


def _hash_token(token: str, modulo: int = 2_000_000) -> int:
    digest = hashlib.md5(token.encode("utf-8")).hexdigest()
    return int(digest[:12], 16) % modulo


def build_sparse_vector(text: str, max_features: int = 160) -> tuple[list[int], list[float]]:
    freq: dict[int, float] = {}
    for token in _tokenize_sparse(text):
        idx = _hash_token(token)
        freq[idx] = freq.get(idx, 0.0) + 1.0
    if not freq:
        return [], []
    ranked = sorted(freq.items(), key=lambda item: (-item[1], item[0]))[:max_features]
    indices = [idx for idx, _ in ranked]
    values = [1.0 + math.log(val) for _, val in ranked]
    return indices, values


def _qdrant_filter_from_where(where: dict | None):
    if not where:
        return None
    from qdrant_client.http import models as qmodels

    if "$and" in where:
        must = []
        for clause in where.get("$and", []) or []:
            built = _qdrant_filter_from_where(clause)
            if built is None:
                continue
            if isinstance(built, qmodels.Filter):
                must.extend(list(built.must or []))
        return qmodels.Filter(must=must)

    conditions = []
    for key, value in (where or {}).items():
        if key.startswith("$"):
            continue
        if isinstance(value, dict) and "$in" in value:
            any_values = [item for item in value.get("$in", []) if item not in (None, "")]
            if any_values:
                conditions.append(
                    qmodels.FieldCondition(
                        key=key,
                        match=qmodels.MatchAny(any=any_values),
                    )
                )
        else:
            conditions.append(
                qmodels.FieldCondition(
                    key=key,
                    match=qmodels.MatchValue(value=value),
                )
            )
    if not conditions:
        return None
    return qmodels.Filter(must=conditions)


class QdrantCollectionAdapter:
    def __init__(
        self,
        *,
        db_dir: Path,
        collection_name: str,
        model_name: str,
        local_files_only: bool = False,
        reset: bool = False,
        url: str = "",
        api_key: str = "",
    ) -> None:
        from qdrant_client import QdrantClient
        from qdrant_client.http import models as qmodels

        self.backend = "qdrant"
        self.db_dir = Path(db_dir)
        self.collection_name = collection_name
        self.url = str(url or os.getenv("QDRANT_URL", "") or "").strip()
        self.api_key = str(api_key or os.getenv("QDRANT_API_KEY", "") or "").strip()
        if self.url:
            cache_key = f"server:{self.url}"
        else:
            self.db_dir.mkdir(parents=True, exist_ok=True)
            cache_key = f"local:{self.db_dir.resolve()}"
        self.client = _QDRANT_CLIENT_CACHE.get(cache_key)
        if self.client is None:
            if self.url:
                self.client = QdrantClient(url=self.url, api_key=self.api_key or None)
            else:
                self.client = QdrantClient(path=str(self.db_dir))
            _QDRANT_CLIENT_CACHE[cache_key] = self.client
        self.embedder = build_sentence_embedder(model_name, local_files_only=local_files_only)
        warmup = self.embedder(["warmup"])
        if not warmup:
            raise RuntimeError("嵌入模型初始化失败")
        self.vector_size = len(warmup[0])
        if reset:
            try:
                self.client.delete_collection(collection_name=collection_name)
            except Exception:
                pass
        try:
            self.client.get_collection(collection_name=collection_name)
        except Exception:
            self.client.create_collection(
                collection_name=collection_name,
                vectors_config={
                    "dense": qmodels.VectorParams(
                        size=self.vector_size,
                        distance=qmodels.Distance.COSINE,
                    ),
                },
                sparse_vectors_config={
                    "lexical": qmodels.SparseVectorParams(
                        index=qmodels.SparseIndexParams(
                            on_disk=False,
                        )
                    ),
                },
            )

    def add(self, *, documents: list[str], metadatas: list[dict], ids: list[str]) -> None:
        from qdrant_client.http import models as qmodels

        dense_texts = []
        sparse_pairs = []
        payloads = []
        for doc, meta, rid in zip(documents, metadatas, ids):
            meta = dict(meta or {})
            retrieval_text = str(meta.get("retrieval_text", "") or "").strip()
            search_text = retrieval_text or str(doc or "")
            dense_texts.append(search_text)
            sparse_pairs.append(build_sparse_vector(search_text))
            payload = dict(meta)
            payload["_record_id"] = str(rid)
            payload["_document"] = str(doc or "")
            payload["_search_text"] = search_text
            payloads.append(payload)
        dense_vectors = self.embedder(dense_texts)
        points = []
        for pid, payload, dense_vector, sparse_pair in zip(ids, payloads, dense_vectors, sparse_pairs):
            indices, values = sparse_pair
            points.append(
                qmodels.PointStruct(
                    id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{self.collection_name}:{pid}")),
                    vector={
                        "dense": dense_vector,
                        "lexical": qmodels.SparseVector(indices=indices, values=values),
                    },
                    payload=payload,
                )
            )
        self.client.upsert(collection_name=self.collection_name, points=points, wait=True)

    def count(self) -> int:
        return int(self.client.count(collection_name=self.collection_name, exact=True).count)

    def _scroll_all(self, where: dict | None = None) -> list[Any]:
        points = []
        offset = None
        flt = _qdrant_filter_from_where(where)
        while True:
            batch, offset = self.client.scroll(
                collection_name=self.collection_name,
                limit=256,
                offset=offset,
                with_payload=True,
                with_vectors=False,
                scroll_filter=flt,
            )
            points.extend(batch or [])
            if offset is None:
                break
        return points

    def _hybrid_search(self, query_text: str, n_results: int, where: dict | None = None) -> list[Any]:
        from qdrant_client.http import models as qmodels

        dense_vector = self.embedder([query_text])[0]
        indices, values = build_sparse_vector(query_text)
        query_filter = _qdrant_filter_from_where(where)
        response = self.client.query_points(
            collection_name=self.collection_name,
            prefetch=[
                qmodels.Prefetch(
                    query=dense_vector,
                    using="dense",
                    filter=query_filter,
                    limit=max(n_results * 3, 16),
                ),
                qmodels.Prefetch(
                    query=qmodels.SparseVector(indices=indices, values=values),
                    using="lexical",
                    filter=query_filter,
                    limit=max(n_results * 3, 16),
                ),
            ],
            query=qmodels.FusionQuery(fusion=qmodels.Fusion.RRF),
            limit=n_results,
            query_filter=query_filter,
            with_payload=True,
            with_vectors=False,
        )
        return list(getattr(response, "points", []) or [])

    def query(self, *, query_texts: list[str], n_results: int, where: dict | None = None, include: list[str] | None = None) -> dict:
        del include
        query = (query_texts or [""])[0]
        hits = self._hybrid_search(query, n_results, where)
        docs, metas, ids, dists, scores = [], [], [], [], []
        for rank, hit in enumerate(hits, 1):
            payload = dict(hit.payload or {})
            doc = str(payload.pop("_document", "") or "")
            docs.append(doc)
            metas.append(payload)
            ids.append(str(payload.get("_record_id", hit.id)))
            score = float(getattr(hit, "score", 0.0) or 0.0)
            scores.append(score)
            dists.append(max(0.0, 1.0 - score))
        return {
            "documents": [docs],
            "metadatas": [metas],
            "ids": [ids],
            "distances": [dists],
            "scores": [scores],
        }

    def get(self, *, limit: int | None = None, offset: int | None = None, include: list[str] | None = None) -> dict:
        del include
        points = self._scroll_all()
        start = int(offset or 0)
        end = None if limit is None else start + int(limit)
        selected = points[start:end]
        docs, metas, ids = [], [], []
        for point in selected:
            payload = dict(point.payload or {})
            docs.append(str(payload.pop("_document", "") or ""))
            metas.append(payload)
            ids.append(str(payload.get("_record_id", point.id)))
        return {
            "documents": docs,
            "metadatas": metas,
            "ids": ids,
        }

    def close(self) -> None:
        try:
            self.client.close()
        except Exception:
            pass


def create_vector_store(
    *,
    db_dir: Path | str,
    collection_name: str,
    model_name: str,
    local_files_only: bool = False,
    reset: bool = False,
    url: str = "",
    api_key: str = "",
):
    return QdrantCollectionAdapter(
        db_dir=Path(db_dir).expanduser(),
        collection_name=collection_name,
        model_name=model_name,
        local_files_only=local_files_only,
        reset=reset,
        url=url,
        api_key=api_key,
    )
