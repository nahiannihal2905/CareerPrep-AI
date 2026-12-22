"""Backwards-compatible wrapper: sessions now live in the memory layer (Cosmos DB or local)."""
from app.services import memory_store


def create(data: dict) -> str:
    return memory_store.create_session(data)


def get(sid: str) -> dict | None:
    return memory_store.get_session(sid)


def save(sid: str, data: dict) -> None:
    memory_store.save_session(sid, data)
