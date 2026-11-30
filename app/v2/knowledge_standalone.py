"""Optional, independently runnable read-only RAG API.

Run: python -m uvicorn app.v2.knowledge_standalone:app --host 127.0.0.1 --port 8002

This process never mutates the knowledge index and can share a snapshot with the
main gateway's single writer. Its auth and URL contracts are compatible with
version 3, but do not pretend this is a distributed job-processing service.
"""
from __future__ import annotations
import hmac
from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field
from app.core.config import settings
from app.v2.engine import knowledge


async def authenticated(request: Request):
    token = settings.api_token
    if not token:
        raise HTTPException(503, 'Run local bootstrap to configure API_TOKEN first')
    if not hmac.compare_digest(request.headers.get('authorization', ''), f'Bearer {token}'):
        raise HTTPException(401, 'Valid local API token required')


app = FastAPI(title='AI DLC Knowledge Service (Read Only)', version='2.0', dependencies=[Depends(authenticated)])


class SearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    top_k: int = Field(default=6, ge=1, le=20)


@app.get('/api/v1/knowledge/stats')
async def stats():
    return await knowledge.stats()


@app.post('/api/v1/knowledge/search')
async def search(request: SearchRequest):
    return await knowledge.search(request.query, top_k=request.top_k)


@app.post('/api/v1/knowledge/answer')
async def answer(request: SearchRequest):
    result = await knowledge.search(request.query, top_k=request.top_k)
    sources = result.get('results', [])
    if not sources:
        return {'mode': 'NO_EVIDENCE', 'verified': False,
                'answer': 'No indexed source evidence matched the query.', 'citations': []}
    return {'mode': 'EVIDENCE_ONLY', 'verified': False,
            'answer': 'Evidence from the local index is listed below. No generative AI was used.',
            'citations': sources}
