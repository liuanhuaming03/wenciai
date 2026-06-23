from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
from typing import Any

import requests


INTRO_REVERSE_DIR = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = INTRO_REVERSE_DIR.parent
DATA_DIR = INTRO_REVERSE_DIR / "data"
CORPUS_PATH = DATA_DIR / "intro_outline_corpus.json"
EMBEDDINGS_PATH = DATA_DIR / "intro_outline_embeddings.json"
MODEL_KEYS_PATH = WORKSPACE_ROOT / "novel-rewrite-engine" / "config" / "secrets" / "model_api_keys.json"
DEFAULT_BASE_URL = "https://ark.cn-beijing.volces.com/api/v3"
DEFAULT_TIMEOUT = 20.0
DEFAULT_BATCH_SIZE = 24


def _clean_text(value: Any) -> str:
    return str(value or "").strip()


def _norm_text(value: Any) -> str:
    return "".join(_clean_text(value).split())


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _load_model_keys_payload() -> dict[str, Any]:
    if not MODEL_KEYS_PATH.exists():
        return {}
    try:
        payload = json.loads(MODEL_KEYS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _pick_local_model_entry(*aliases: str) -> dict[str, Any]:
    payload = _load_model_keys_payload()
    for alias in aliases:
        entry = payload.get(alias, {})
        if isinstance(entry, dict):
            return entry
    return {}


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if not na or not nb:
        return 0.0
    return dot / (na * nb)


def _env_float(name: str, default: float) -> float:
    try:
        return max(1.0, float(os.getenv(name, "").strip() or default))
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, "").strip() or default))
    except ValueError:
        return default


class DoubaoEmbeddingsClient:
    def __init__(self) -> None:
        local_embedding = _pick_local_model_entry("embedding", "doubao_embedding", "volc_embedding")
        local_doubao = _pick_local_model_entry("doubao", "deepseek")
        self.model = (
            os.getenv("VOLCENGINE_EMBEDDING_MODEL", "").strip()
            or str(local_embedding.get("model_id", "") or local_embedding.get("embedding_model", "")).strip()
        )
        self.api_key = (
            os.getenv("VOLCENGINE_API_KEY", "").strip()
            or str(local_embedding.get("api_key", "")).strip()
            or str(local_doubao.get("api_key", "")).strip()
        )
        if not self.model:
            raise RuntimeError("missing VOLCENGINE_EMBEDDING_MODEL")
        if not self.api_key:
            raise RuntimeError("missing VOLCENGINE_API_KEY")
        base_url = (
            os.getenv("VOLCENGINE_BASE_URL", "").strip()
            or str(local_embedding.get("base_url", "")).strip()
            or str(local_doubao.get("base_url", "")).strip()
            or DEFAULT_BASE_URL
        ).rstrip("/")
        endpoint_mode = os.getenv("VOLCENGINE_EMBEDDING_ENDPOINT", "").strip().lower()
        self.is_multimodal = endpoint_mode == "multimodal" or "vision" in self.model.lower()
        self.url = f"{base_url}/embeddings/multimodal" if self.is_multimodal else f"{base_url}/embeddings"
        self.timeout = _env_float("VOLCENGINE_EMBEDDING_TIMEOUT", DEFAULT_TIMEOUT)
        self.batch_size = _env_int("VOLCENGINE_EMBEDDING_BATCH_SIZE", DEFAULT_BATCH_SIZE)

    def _post_standard(self, inputs: list[str]) -> list[list[float]]:
        response = requests.post(
            self.url,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            json={
                "model": self.model,
                "input": inputs,
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        data = payload.get("data") or []
        if not isinstance(data, list):
            raise RuntimeError(f"unexpected embedding response: {str(payload)[:300]}")
        vectors: list[list[float]] = []
        for item in data:
            if not isinstance(item, dict) or not isinstance(item.get("embedding"), list):
                raise RuntimeError(f"unexpected embedding item: {str(item)[:200]}")
            vectors.append(item["embedding"])
        return vectors

    def _post_multimodal_one(self, text: str) -> list[float]:
        response = requests.post(
            self.url,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            json={
                "model": self.model,
                "input": [{"type": "text", "text": text}],
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        data = payload.get("data")
        if isinstance(data, dict) and isinstance(data.get("embedding"), list):
            return data["embedding"]
        if isinstance(data, list) and data and isinstance(data[0], dict) and isinstance(data[0].get("embedding"), list):
            return data[0]["embedding"]
        raise RuntimeError(f"unexpected multimodal embedding response: {str(payload)[:300]}")

    def embed_query(self, text: str) -> list[float]:
        if self.is_multimodal:
            return self._post_multimodal_one(text)
        return self._post_standard([text])[0]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if self.is_multimodal:
            return [self._post_multimodal_one(text) for text in texts]

        vectors: list[list[float]] = []
        batch_size = min(max(1, self.batch_size), 96)
        for start in range(0, len(texts), batch_size):
            chunk = texts[start:start + batch_size]
            vectors.extend(self._post_standard(chunk))
        return vectors


def load_intro_outline_corpus(corpus_path: Path = CORPUS_PATH) -> list[dict[str, Any]]:
    if not corpus_path.exists():
        return []
    try:
        payload = json.loads(corpus_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(payload, list):
        return []
    result: list[dict[str, Any]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        intro_text = _clean_text(item.get("intro_text"))
        outline_text = _clean_text(item.get("outline_text") or item.get("framework_text"))
        if not intro_text or not outline_text:
            continue
        result.append(
            {
                "sample_id": item.get("sample_id"),
                "title": _clean_text(item.get("title")),
                "intro_text": intro_text,
                "outline_text": outline_text,
            }
        )
    return result


def _tokenize_text(value: str) -> list[str]:
    text = _clean_text(value)
    if not text:
        return []
    parts = re.split(r"[，。！？；：、“”‘’（）()、,.!?\s/\-_\n]+", text)
    return [part.strip() for part in parts if len(part.strip()) >= 2]


def _lexical_score(query_text: str, intro_text: str) -> float:
    query_tokens = _tokenize_text(query_text)
    doc_tokens = _tokenize_text(intro_text)
    if not query_tokens or not doc_tokens:
        return 0.0
    doc_set = set(doc_tokens)
    overlap = sum(1 for token in query_tokens if token in doc_set)
    char_overlap = len(set(_norm_text(query_text)) & set(_norm_text(intro_text)))
    return overlap * 2.0 + char_overlap * 0.05


def retrieve_outline_examples_lexical(
    intro_text: str,
    *,
    top_k: int = 3,
    corpus_path: Path = CORPUS_PATH,
) -> list[dict[str, Any]]:
    query = _clean_text(intro_text)
    if not query:
        return []

    corpus = load_intro_outline_corpus(corpus_path)
    if not corpus:
        return []

    scored: list[dict[str, Any]] = []
    for item in corpus:
        score = _lexical_score(query, str(item.get("intro_text") or ""))
        scored.append(
            {
                "sample_id": item.get("sample_id"),
                "title": item.get("title"),
                "intro_text": item.get("intro_text"),
                "outline_text": item.get("outline_text"),
                "similarity_score": round(score, 6),
            }
        )
    scored.sort(key=lambda item: item["similarity_score"], reverse=True)
    return scored[: max(1, top_k)]


def _build_corpus_signature(corpus: list[dict[str, Any]], model: str) -> str:
    raw = json.dumps(
        [
            {
                "sample_id": item.get("sample_id"),
                "intro_text": item.get("intro_text"),
            }
            for item in corpus
        ],
        ensure_ascii=False,
        sort_keys=True,
    )
    return _sha256_text(f"{model}\n{raw}")


def _load_cached_embeddings(
    embeddings_path: Path,
    corpus_signature: str,
) -> list[list[float]] | None:
    if not embeddings_path.exists():
        return None
    try:
        payload = json.loads(embeddings_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("corpus_signature") != corpus_signature:
        return None
    vectors = payload.get("vectors")
    if not isinstance(vectors, list):
        return None
    if not all(isinstance(item, list) for item in vectors):
        return None
    return vectors


def _write_cached_embeddings(
    embeddings_path: Path,
    *,
    corpus_signature: str,
    model: str,
    vectors: list[list[float]],
) -> None:
    embeddings_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "corpus_signature": corpus_signature,
        "model": model,
        "vector_count": len(vectors),
        "vectors": vectors,
    }
    embeddings_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _ensure_doc_embeddings(
    corpus: list[dict[str, Any]],
    client: DoubaoEmbeddingsClient,
    embeddings_path: Path = EMBEDDINGS_PATH,
) -> list[list[float]]:
    signature = _build_corpus_signature(corpus, client.model)
    cached_vectors = _load_cached_embeddings(embeddings_path, signature)
    if cached_vectors and len(cached_vectors) == len(corpus):
        return cached_vectors

    doc_texts = [_clean_text(item.get("intro_text")) for item in corpus]
    vectors = client.embed_documents(doc_texts)
    if len(vectors) != len(corpus):
        raise RuntimeError("embedding vector count does not match corpus size")
    _write_cached_embeddings(
        embeddings_path,
        corpus_signature=signature,
        model=client.model,
        vectors=vectors,
    )
    return vectors


def retrieve_outline_examples(
    intro_text: str,
    *,
    top_k: int = 3,
    corpus_path: Path = CORPUS_PATH,
    embeddings_path: Path = EMBEDDINGS_PATH,
) -> list[dict[str, Any]]:
    query = _clean_text(intro_text)
    if not query:
        return []

    corpus = load_intro_outline_corpus(corpus_path)
    if not corpus:
        return []

    try:
        client = DoubaoEmbeddingsClient()
        doc_vectors = _ensure_doc_embeddings(corpus, client, embeddings_path=embeddings_path)
        query_vector = client.embed_query(query)
    except Exception:
        return retrieve_outline_examples_lexical(query, top_k=top_k, corpus_path=corpus_path)

    scored: list[dict[str, Any]] = []
    for item, vector in zip(corpus, doc_vectors):
        score = _cosine(query_vector, vector)
        scored.append(
            {
                "sample_id": item.get("sample_id"),
                "title": item.get("title"),
                "intro_text": item.get("intro_text"),
                "outline_text": item.get("outline_text"),
                "similarity_score": round(score, 6),
            }
        )

    scored.sort(key=lambda item: item["similarity_score"], reverse=True)
    return scored[: max(1, top_k)]
