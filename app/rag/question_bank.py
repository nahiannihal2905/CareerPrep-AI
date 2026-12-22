"""RAG for interview questions.

Documents in ingestion/knowledge/*.txt|*.md (interview guides, cert guides, etc.)
are chunked, embedded with text-embedding-3-small and stored in ChromaDB.
At interview time we retrieve the chunks most relevant to the job description
so the questions are grounded in your own material.
"""
import os
from pathlib import Path

import chromadb

from app.services import openai_service

ROOT = Path(__file__).resolve().parents[2]
KNOWLEDGE_DIR = ROOT / "ingestion" / "knowledge"
DB_DIR = ROOT / "chroma_db"
COLLECTION = "career_knowledge"

CHUNK_SIZE = 500
OVERLAP = 50


def _collection():
    db = chromadb.PersistentClient(path=str(DB_DIR))
    return db.get_or_create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = OVERLAP) -> list[str]:
    words = text.split()
    chunks, step = [], max(size - overlap, 1)
    for i in range(0, len(words), step):
        piece = " ".join(words[i : i + size])
        if piece:
            chunks.append(piece)
    return chunks


def ingest() -> int:
    """Index every file in ingestion/knowledge. Returns number of chunks stored."""
    KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
    col = _collection()
    total = 0
    for path in KNOWLEDGE_DIR.rglob("*"):
        if path.suffix.lower() not in {".txt", ".md"}:
            continue
        chunks = chunk_text(path.read_text(encoding="utf-8", errors="ignore"))
        if not chunks:
            continue
        vectors = openai_service.embed(chunks)
        ids = [f"{path.name}-{i}" for i in range(len(chunks))]
        col.upsert(
            ids=ids,
            documents=chunks,
            embeddings=vectors,
            metadatas=[{"source": path.name}] * len(chunks),
        )
        total += len(chunks)
    return total


def retrieve(query: str, k: int = 5) -> list[str]:
    col = _collection()
    if col.count() == 0:
        return []
    vec = openai_service.embed([query])[0]
    res = col.query(query_embeddings=[vec], n_results=min(k, col.count()))
    return res["documents"][0] if res["documents"] else []


if __name__ == "__main__":
    print(f"Indexed {ingest()} chunks")
