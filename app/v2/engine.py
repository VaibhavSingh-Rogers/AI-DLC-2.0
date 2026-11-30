"""Database-server-free, file-backed knowledge and artifact store.

This service is intentionally single-writer for local V2. Replace its interfaces for V3.
No pretense that keyword-only retrieval is an embedding model.
"""
from __future__ import annotations
import asyncio
import ast
import base64
from collections import Counter
from datetime import datetime, timezone
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import uuid
import time
from app.v2 import embeddings

DATA_ROOT = Path(os.getenv('AI_DLC_V2_DATA', 'data/v2')).resolve()
_lock = asyncio.Lock()


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def safe_id(item_id: str) -> str:
    if not re.fullmatch(r'[a-f0-9-]{36}', item_id):
        raise ValueError('Invalid artifact identifier')
    return item_id


def _folder(collection: str) -> Path:
    if collection not in {'architecture', 'qa', 'knowledge', 'multi', 'index_jobs', 'runs', 'plans', 'preferences'}:
        raise ValueError('Unrecognized collection')
    folder = DATA_ROOT / collection
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _load(path: Path, default=None):
    try:
        return json.loads(path.read_text('utf-8'))
    except FileNotFoundError:
        return default


def _write_atomic(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with temp.open('w', encoding='utf-8') as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


async def save(collection: str, item: dict) -> dict:
    async with _lock:
        item = dict(item)
        item.setdefault('id', str(uuid.uuid4()))
        item.setdefault('created_at', now())
        item['updated_at'] = now()
        _write_atomic(_folder(collection) / (safe_id(item['id']) + '.json'), item)
        return item


async def read(collection: str, item_id: str) -> dict | None:
    async with _lock:
        return _load(_folder(collection) / (safe_id(item_id) + '.json'))


async def listing(collection: str) -> list[dict]:
    async with _lock:
        entries = [_load(path) for path in _folder(collection).glob('*.json')]
    return sorted((row for row in entries if isinstance(row, dict)),
                  key=lambda row: row.get('updated_at', ''), reverse=True)


def extract_content(filename: str, content_base64: str) -> str:
    """Decode supported local document formats. Prevent oversized input and zip bombs."""
    data = base64.b64decode(content_base64, validate=True)
    if len(data) > 8 * 1024 * 1024:
        raise ValueError('File exceeds 8 MB document upload limit')
    suffix = Path(filename).suffix.lower()
    if suffix in {'.txt', '.md', '.csv', '.json'}:
        return data.decode('utf-8-sig', errors='replace')[:200000]
    if suffix == '.docx':
        from docx import Document
        doc = Document(io.BytesIO(data))
        paragraphs = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            paragraphs.extend(' | '.join(cell.text for cell in row.cells) for row in table.rows)
        return '\n'.join(paragraphs)[:200000]
    if suffix == '.pdf':
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        if len(reader.pages) > 70:
            raise ValueError('PDF exceeds 70-page input limit')
        return '\n'.join(page.extract_text() or '' for page in reader.pages)[:200000]
    if suffix == '.doc':
        with tempfile.NamedTemporaryFile(suffix='.doc') as source:
            source.write(data)
            source.flush()
            try:
                output = subprocess.run(['antiword', source.name], capture_output=True, timeout=15, check=True)
            except (FileNotFoundError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
                raise ValueError('Legacy .doc requires the optional antiword converter; convert to .docx') from exc
            return output.stdout.decode('utf-8', errors='replace')[:200000]
    raise ValueError('Supported uploads: TXT, Markdown, CSV, JSON, DOC, DOCX, PDF')


def requirements_from_text(text: str) -> list[dict]:
    """Conservative extraction, not a claim that a generative model understood the document."""
    lines = [re.sub(r'^\s*(?:[-*•]|\d+[.)])\s*', '', line).strip() for line in text.splitlines()]
    lines = [line for line in lines if 15 <= len(line) <= 420]
    requirement = re.compile(r'(?i)\b(must|shall|should|needs? to|required|allow|support|ensure|user can|when|as a|acceptance|shall be)\b')
    candidates = [line for line in lines if requirement.search(line)]
    if not candidates: candidates = lines[:15]
    seen = set()
    result = []
    for line in candidates:
        key = re.sub(r'\W+', ' ', line).casefold()
        if key in seen: continue
        seen.add(key)
        result.append({'id': f'REQ-{len(result)+1:03d}', 'title': line[:100],
                       'description': line, 'acceptance_criteria': line,
                       'evidence': line, 'status': 'draft'})
        if len(result) >= 35: break
    return result


def make_draft(title: str, text: str, filename: str = '', method: str = 'rules') -> dict:
    if len(text.strip()) < 24:
        raise ValueError('Provide at least 24 characters of meaningful source material')
    requirements = requirements_from_text(text)
    if not requirements:
        raise ValueError('Could not identify meaningful statements in the source document')
    return {'title': title.strip()[:180] or (filename or 'Untitled design'),
            'source_name': filename or 'Pasted text', 'source_hash': hashlib.sha256(text.encode()).hexdigest(),
            'source_excerpt': text[:15000], 'source_text': text[:200000], 'method': method, 'status': 'draft',
            'approved_by': None, 'approved_at': None, 'requirements': requirements,
            'design': {
                'Assumptions': '', 'Constraints': '', 'Overview': '',
                'Messaging / Interface': '', 'Sequence Diagram': '',
                'Solution': '', 'Request Validation': '', 'API Logic': '', 'Error Handling': ''},
            'notes': 'Source-supported requirement candidates. Architecture sections require review; empty sections are deliberately not invented.'}


def _split_long(text: str, limit: int) -> list[str]:
    if len(text) <= limit:
        return [text]
    stride = max(1, limit - min(120, limit // 4))
    return [text[i:i + limit] for i in range(0, len(text), stride)]


def chunks_from_text(text: str, kind: str, max_len: int = 1000, source: str = '') -> list[str]:
    """Semantic source boundaries when parsers are available; bounded fallback.

    Python files use the real stdlib abstract syntax tree. Tree-sitter is an
    optional enhancement for other languages, so indexing doesn't depend on
    corporate access to a package registry. Fallback is explicitly structural,
    not represented as AST parsing.
    """
    if kind == 'code' and source.lower().endswith('.py'):
        try:
            tree = ast.parse(text)
            lines = text.splitlines()
            nodes = [node for node in ast.walk(tree) if isinstance(
                node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                and getattr(node, 'end_lineno', None)]
            # Functions nested in a class are included as independent searchable
            # symbols while the enclosing class remains searchable as a whole.
            symbols=[]
            for node in nodes:
                body='\n'.join(lines[node.lineno-1:node.end_lineno]).strip()
                if body:
                    symbols.append(f'# AST symbol: {node.name} ({node.__class__.__name__})\n'+body)
            if symbols:
                return [part for item in symbols for part in _split_long(item,max_len)][:500]
        except (SyntaxError, ValueError):
            pass
    blocks = re.split(r'\n\s*\n|(?=^#{1,5}\s)|(?=^\s*(?:class|interface|def|async def|public |private |protected )\b)', text, flags=re.M)
    chunks: list[str] = []
    buf = ''
    for block in blocks:
        block = block.strip()
        if not block: continue
        if len(block) > max_len:
            if buf: chunks.append(buf); buf = ''
            # Long methods/paragraphs are preserved in overlapping windows.
            chunks.extend(_split_long(block,max_len))
        elif buf and len(buf) + len(block) > max_len:
            chunks.append(buf)
            buf = block
        else:
            buf = (buf + '\n\n' + block).strip()
    if buf: chunks.append(buf)
    return chunks[:500]


def tokens(text: str) -> list[str]:
    # Preserve exact software identifiers, API paths and Jira issue keys.
    return re.findall(r'[a-z0-9_./-]{2,}', text.lower())


class KnowledgeIndex:
    def __init__(self):
        self.path = _folder('knowledge') / 'index.json'
        self._cache: dict[str, tuple[float, dict]] = {}

    async def upsert(self, source: str, title: str, content: str, source_url: str = '',
                     access_scope: str = 'local-approved', kind: str = 'document') -> dict:
        if not source or not content.strip():
            raise ValueError('A source identifier and nonempty content are required')
        if len(content) > 250_000:
            raise ValueError('Document exceeds 250k character indexing limit')
        key = hashlib.sha256(source.encode()).hexdigest()
        checksum = hashlib.sha256(content.encode()).hexdigest()
        # Compute embeddings OUTSIDE the shared file-storage lock. A slow approved
        # embedding API must not stall reads, approvals or indexing of other sources.
        model = embeddings.model_id() if embeddings.enabled() else None
        async with _lock:
            previous = _load(self.path, {'documents': {}})['documents'].get(key, {})
            if previous.get('content_hash') == checksum and previous.get('embedding_model') == model:
                return {'source': source, 'status': 'unchanged', 'chunks': len(previous.get('chunks', []))}

        pieces = chunks_from_text(content, kind, source=source)
        indexed = [{'id': f'{key[:10]}-{i:03d}', 'text': chunk} for i, chunk in enumerate(pieces)]
        if model:
            # Explicitly opted-in model endpoints only. Fail closed on API errors.
            vectors = await embeddings.embed(pieces)
            if len(vectors) != len(indexed):
                raise ValueError('Embedding provider returned an incomplete batch')
            for chunk, vector in zip(indexed, vectors):
                chunk['vector'] = vector

        async with _lock:
            data = _load(self.path, {'documents': {}})
            previous = data['documents'].get(key, {})
            if previous.get('content_hash') == checksum and previous.get('embedding_model') == model:
                return {'source': source, 'status': 'unchanged', 'chunks': len(previous.get('chunks', []))}
            data['documents'][key] = {'source': source, 'title': title, 'source_url': source_url,
                'access_scope': access_scope, 'kind': kind, 'content_hash': checksum,
                'embedding_model': model, 'updated_at': now(), 'chunks': indexed}
            _write_atomic(self.path, data)
            self._cache.clear()
        return {'source': source, 'status': 'indexed', 'chunks': len(pieces),
                'mode': 'hybrid' if embeddings.enabled() else 'lexical_bm25'}

    async def search(self, query: str, access_scopes: list[str] | None = None, top_k: int = 6) -> dict:
        access_scopes = access_scopes or ['local-approved']
        async with _lock:
            data = _load(self.path, {'documents': {}})
        docs = [doc for doc in data['documents'].values() if doc.get('access_scope') in access_scopes]
        revision = max((doc.get('updated_at', '') for doc in docs), default='')
        cache_key = hashlib.sha256(json.dumps([query, access_scopes, top_k, revision, embeddings.model_id()], sort_keys=True).encode()).hexdigest()
        cached = self._cache.get(cache_key)
        if cached and cached[0] > time.monotonic():
            return {**cached[1], 'cache': 'hit'}
        parts = [(doc, ch) for doc in docs for ch in doc['chunks']]
        qwords = tokens(query)
        if not qwords: return {'mode': 'lexical_bm25', 'results': [], 'indexed_documents': len(docs)}
        N = len(parts)
        counts = [Counter(tokens(ch['text'])) for _, ch in parts]
        df = Counter()
        for count in counts:
            df.update(count.keys())
        avg_len = sum(sum(c.values()) for c in counts) / max(1, N)
        results = []
        for (doc, chunk), frequencies in zip(parts, counts):
            dl = sum(frequencies.values())
            score = 0.0
            for word in set(qwords):
                tf = frequencies[word]
                if tf:
                    idf = math.log(1 + (N - df[word] + 0.5) / (df[word] + 0.5))
                    score += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * dl / max(1, avg_len)))
            if score > 0:
                results.append({'score': round(score, 4), 'chunk_id': chunk['id'], 'excerpt': chunk['text'][:1600],
                                'source': doc['source'], 'title': doc['title'], 'source_url': doc.get('source_url', ''),
                                'updated_at': doc['updated_at'], 'kind': doc['kind']})
        results.sort(key=lambda r: r['score'], reverse=True)
        mode = 'lexical_bm25'
        if embeddings.enabled() and parts and all(
            'vector' in ch and doc.get('embedding_model') == embeddings.model_id() for doc, ch in parts):
            # Reciprocal rank fusion; BM25 preserves exact code identifiers, dense
            # similarity recovers semantically related wording.
            qvector = (await embeddings.embed([query]))[0]
            qnorm = math.sqrt(sum(v*v for v in qvector)) or 1
            scored = []
            for doc, chunk in parts:
                vector = chunk['vector']
                cosine = sum(a*b for a,b in zip(vector,qvector)) / (
                    (math.sqrt(sum(v*v for v in vector)) or 1) * qnorm)
                scored.append((cosine, chunk['id'], doc, chunk))
            scored.sort(reverse=True, key=lambda x:x[0])
            lexical_ranks = {result['chunk_id']: i for i,result in enumerate(results)}
            dense_ranks = {row[1]: i for i,row in enumerate(scored)}
            combined = []
            for _, id, doc, chunk in scored:
                reciprocal = 1 / (60 + dense_ranks[id] + 1)
                if id in lexical_ranks:
                    reciprocal += 1 / (60 + lexical_ranks[id] + 1)
                if reciprocal:
                    combined.append({'score': round(reciprocal, 5), 'chunk_id': id, 'excerpt': chunk['text'][:1600],
                                     'source': doc['source'], 'title': doc['title'], 'source_url': doc.get('source_url',''),
                                     'updated_at': doc['updated_at'], 'kind': doc['kind']})
            combined.sort(key=lambda row: row['score'], reverse=True)
            results = combined
            mode = 'hybrid_bm25_dense_rrf'
        answer = {'mode': mode, 'results': results[:max(1, min(top_k, 20))],
                'indexed_documents': len(docs), 'indexed_chunks': len(parts),
                'message': 'Evidence retrieval only. Generative answers require a separately approved Copilot call.'}
        self._cache[cache_key] = (time.monotonic() + 120, answer)
        if len(self._cache)>150: self._cache.clear()
        return answer

    async def stats(self) -> dict:
        async with _lock: data = _load(self.path, {'documents': {}})
        docs = list(data['documents'].values())
        return {'documents': len(docs), 'chunks': sum(len(d['chunks']) for d in docs),
                'mode': 'hybrid (opt-in)' if embeddings.enabled() else 'lexical_bm25', 'storage': 'local JSON',
                'last_updated': max((d.get('updated_at', '') for d in docs), default=None)}

knowledge = KnowledgeIndex()
