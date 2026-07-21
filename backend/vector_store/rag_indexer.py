"""
ChromaDB / local vector indexer for Hybrid Graph-RAG.
Falls back to in-memory TF-IDF-like scoring if Chroma is unavailable.
"""
from __future__ import annotations

import hashlib
import math
import os
import re
from collections import Counter
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv()

VECTOR_DB_DIR = os.getenv("VECTOR_DB_DIR", "./vector_store/chroma")


class RAGIndexer:
    def __init__(self, persist_dir: str | None = None) -> None:
        self.persist_dir = Path(persist_dir or VECTOR_DB_DIR)
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self._chunks: list[dict[str, Any]] = []
        self._collection = None
        self._use_chroma = False
        self._init_chroma()

    def _init_chroma(self) -> None:
        try:
            import chromadb
            from chromadb.config import Settings

            client = chromadb.PersistentClient(
                path=str(self.persist_dir),
                settings=Settings(anonymized_telemetry=False),
            )
            self._collection = client.get_or_create_collection(
                name="opsbrain_docs",
                metadata={"hnsw:space": "cosine"},
            )
            self._use_chroma = True
            print(f"[RAGIndexer] ChromaDB ready at {self.persist_dir}")
        except Exception as exc:  # noqa: BLE001
            print(f"[RAGIndexer] Chroma unavailable, using in-memory index: {exc}")
            self._use_chroma = False

    @staticmethod
    def chunk_text(text: str, source: str, chunk_size: int = 700, overlap: int = 100) -> list[dict[str, Any]]:
        text = re.sub(r"\r\n?", "\n", text).strip()
        if not text:
            return []
        chunks = []
        start = 0
        idx = 0
        while start < len(text):
            end = min(len(text), start + chunk_size)
            # Prefer paragraph boundaries
            if end < len(text):
                split_at = text.rfind("\n\n", start, end)
                if split_at > start + chunk_size // 3:
                    end = split_at
            piece = text[start:end].strip()
            if piece:
                cid = hashlib.md5(f"{source}:{idx}:{piece[:40]}".encode()).hexdigest()[:16]
                line_start = text[:start].count("\n") + 1
                chunks.append(
                    {
                        "id": cid,
                        "text": piece,
                        "source": source,
                        "metadata": {
                            "source": source,
                            "chunk_index": idx,
                            "line_start": line_start,
                        },
                    }
                )
                idx += 1
            if end >= len(text):
                break
            start = max(end - overlap, start + 1)
        return chunks

    def index_document(self, text: str, source: str) -> int:
        chunks = self.chunk_text(text, source)
        if not chunks:
            return 0

        # Replace existing chunks for same source in memory
        self._chunks = [c for c in self._chunks if c["source"] != source]
        self._chunks.extend(chunks)

        if self._use_chroma and self._collection is not None:
            try:
                # Delete prior ids for source if present
                existing = self._collection.get(where={"source": source})
                if existing and existing.get("ids"):
                    self._collection.delete(ids=existing["ids"])
                self._collection.add(
                    ids=[c["id"] for c in chunks],
                    documents=[c["text"] for c in chunks],
                    metadatas=[c["metadata"] for c in chunks],
                )
            except Exception as exc:  # noqa: BLE001
                print(f"[RAGIndexer] Chroma add failed, memory only: {exc}")
                self._use_chroma = False
        return len(chunks)

    def index_file(self, path: str | Path) -> int:
        p = Path(path)
        text = p.read_text(encoding="utf-8", errors="ignore")
        return self.index_document(text, p.name)

    def index_directory(self, directory: str | Path) -> dict[str, int]:
        directory = Path(directory)
        results = {}
        for path in sorted(directory.glob("*")):
            if path.suffix.lower() in {".txt", ".md", ".csv", ".log"}:
                results[path.name] = self.index_file(path)
        return results

    def query(
        self,
        question: str,
        n_results: int = 5,
        prefer_terms: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        prefer = [t.upper() for t in (prefer_terms or []) if t]
        fetch_n = max(n_results * 3, n_results)

        hits: list[dict[str, Any]] = []
        if self._use_chroma and self._collection is not None:
            try:
                raw = self._collection.query(query_texts=[question], n_results=fetch_n)
                docs = (raw.get("documents") or [[]])[0]
                metas = (raw.get("metadatas") or [[]])[0]
                ids = (raw.get("ids") or [[]])[0]
                dists = (raw.get("distances") or [[]])[0]
                for i, doc in enumerate(docs):
                    dist = dists[i] if i < len(dists) else 1.0
                    score = max(0.0, 1.0 - float(dist))
                    meta = metas[i] if i < len(metas) else {}
                    text_u = (doc or "").upper()
                    if prefer:
                        score += 0.35 * sum(1 for t in prefer if t in text_u)
                    hits.append(
                        {
                            "id": ids[i] if i < len(ids) else str(i),
                            "text": doc,
                            "source": meta.get("source", "unknown"),
                            "score": round(score, 4),
                            "metadata": meta,
                        }
                    )
            except Exception as exc:  # noqa: BLE001
                print(f"[RAGIndexer] Chroma query failed: {exc}")
                hits = []

        if not hits:
            hits = self._memory_query(question, fetch_n, prefer_terms=prefer)

        hits.sort(key=lambda h: float(h.get("score") or 0), reverse=True)
        return hits[:n_results]

    def _memory_query(
        self,
        question: str,
        n_results: int,
        prefer_terms: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        q_tokens = self._tokenize(question)
        if not q_tokens or not self._chunks:
            return []
        prefer = [t.upper() for t in (prefer_terms or []) if t]
        scored = []
        for chunk in self._chunks:
            c_tokens = self._tokenize(chunk["text"])
            score = self._overlap_score(q_tokens, c_tokens)
            text_u = chunk["text"].upper()
            if prefer:
                score += 0.35 * sum(1 for t in prefer if t in text_u)
            if score > 0:
                scored.append((score, chunk))
        scored.sort(key=lambda x: x[0], reverse=True)
        hits = []
        for score, chunk in scored[:n_results]:
            hits.append(
                {
                    "id": chunk["id"],
                    "text": chunk["text"],
                    "source": chunk["source"],
                    "score": round(min(score, 1.0), 4),
                    "metadata": chunk["metadata"],
                }
            )
        return hits

    @staticmethod
    def _tokenize(text: str) -> Counter:
        tokens = re.findall(r"[a-z0-9][a-z0-9\-_./]*", text.lower())
        stop = {
            "the", "a", "an", "and", "or", "of", "to", "for", "in", "on", "is", "are",
            "with", "by", "at", "from", "this", "that", "be", "as", "it", "was",
        }
        return Counter(t for t in tokens if t not in stop and len(t) > 1)

    @staticmethod
    def _overlap_score(q: Counter, c: Counter) -> float:
        if not q or not c:
            return 0.0
        overlap = sum((q & c).values())
        return overlap / math.sqrt(sum(q.values()) * sum(c.values()))

    def stats(self) -> dict[str, Any]:
        sources = Counter(c["source"] for c in self._chunks)
        return {
            "chunk_count": len(self._chunks),
            "sources": dict(sources),
            "backend": "chromadb" if self._use_chroma else "memory",
            "persist_dir": str(self.persist_dir),
        }
