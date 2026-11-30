"""Opt-in embedding adapter; disabled unless an approved endpoint is configured.

Source text is never sent to any remote model by default. A compatible endpoint
must be explicitly configured by the local administrator.
"""
from __future__ import annotations
import os
import httpx
from app.v2.integration_config import get_value


def enabled() -> bool:
    return bool(get_value('rag_embedding_api_url').strip() and get_value('rag_embedding_model').strip())


def model_id() -> str:
    return get_value('rag_embedding_model')


async def embed(texts: list[str]) -> list[list[float]]:
    if not enabled():
        raise ValueError('Embedding provider is not configured')
    url = get_value('rag_embedding_api_url').strip()
    if not url.startswith('https://') and not url.startswith('http://127.0.0.1:') and not url.startswith('http://localhost:'):
        raise ValueError('Embedding URL must be HTTPS or a loopback-only local service')
    headers = {'Content-Type': 'application/json'}
    key = get_value('rag_embedding_api_key')
    if key: headers['Authorization'] = 'Bearer ' + key
    vectors = []
    async with httpx.AsyncClient(timeout=45) as client:
        for offset in range(0, len(texts), 16):
            batch = texts[offset:offset + 16]
            response = await client.post(url, headers=headers, json={'input': batch, 'model': model_id()})
            response.raise_for_status()
            ordered = sorted(response.json().get('data', []), key=lambda row: row.get('index', 0))
            if len(ordered) != len(batch):
                raise ValueError('Embedding provider returned an unexpected vector count')
            vectors.extend([[float(value) for value in row['embedding']] for row in ordered])
    if vectors and any(len(v) != len(vectors[0]) for v in vectors):
        raise ValueError('Embedding dimensions were inconsistent')
    return vectors
