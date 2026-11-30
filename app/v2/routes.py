"""AI DLC 2.0 API contracts. All writes are explicit, local, and review-gated."""
from __future__ import annotations
import base64
from datetime import datetime, timezone
import json
import os
import re
from pathlib import Path
from typing import Literal
import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from app.v2.engine import (knowledge, make_draft, extract_content, listing, save, read, now)
from app.v2.formats import (word_document, pdf_document, csv_requirements, xlsx_requirements, SECTIONS)

router = APIRouter(prefix='/api/v1', tags=['AI DLC 2.0'])


class Intake(BaseModel):
    title: str = Field(default='New architecture', max_length=180)
    source_text: str = Field(default='', max_length=200000)
    filename: str = Field(default='', max_length=240)
    content_base64: str | None = Field(default=None, max_length=12_000_000)


class DraftUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=180)
    requirements: list[dict] = Field(default_factory=list, max_length=60)
    design: dict[str, str] = Field(default_factory=dict)


class ApprovalInput(BaseModel):
    reviewer: str = Field(min_length=2, max_length=80)
    comment: str = Field(default='', max_length=1000)
    approved: bool = True


class JiraPublishInput(BaseModel):
    project_key: str = Field(min_length=2, max_length=16)
    publisher: str = Field(min_length=2, max_length=80)
    confirm: bool = False


class IndexDocument(BaseModel):
    source: str = Field(min_length=2, max_length=250)
    title: str = Field(min_length=2, max_length=200)
    content: str = Field(min_length=1, max_length=250000)
    source_url: str = Field(default='', max_length=1000)
    kind: Literal['code', 'document', 'issue', 'incident'] = 'document'
    acknowledge_authorized: bool = False


class KnowledgeQuestion(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    top_k: int = Field(default=6, ge=1, le=20)


class QAQuestion(BaseModel):
    issue_key: str = Field(min_length=3, max_length=120)
    additional_context: str = Field(default='', max_length=6000)
    dynatrace_problem_id: str = Field(default='', max_length=140)
    check_dynatrace: bool = False
    repositories: list[str] = Field(default_factory=list, max_length=12)


class AIGenerationInput(BaseModel):
    model: str = Field(default='auto', max_length=120)


@router.get('/architecture/templates')
async def get_templates():
    return {'sections': SECTIONS, 'references': [
        {'name': 'Detailed Design Document', 'original': 'Detail-design-document (1).doc',
         'sections': SECTIONS, 'status': 'reference structure — visually adapted export'},
        {'name': 'MSST solution example', 'original': 'MSST-PS4SP-DRS PCR 3.docx',
         'sections': ['In-Scope', 'Assumptions', 'High Level Solution', 'Backend Service Changes'],
         'status': 'secondary supplied example'}]}


@router.post('/architecture/drafts', status_code=201)
async def create_architecture_draft(input: Intake):
    try:
        source = input.source_text
        if input.content_base64:
            source = (source + '\n' + extract_content(input.filename, input.content_base64)).strip()
        item = make_draft(input.title, source, input.filename)
        return await save('architecture', item)
    except Exception as err:
        if isinstance(err, (ValueError, UnicodeError)):
            raise HTTPException(422, str(err)) from err
        raise


@router.get('/architecture/drafts')
async def get_architecture_drafts():
    return {'drafts': await listing('architecture')}


@router.get('/architecture/drafts/{id}')
async def get_architecture_draft(id: str):
    try: item = await read('architecture', id)
    except ValueError: raise HTTPException(400, 'Invalid draft identifier')
    if not item: raise HTTPException(404, 'Draft not found')
    return item


@router.put('/architecture/drafts/{id}')
async def update_architecture_draft(id: str, patch: DraftUpdate):
    item = await get_architecture_draft(id)
    if item['status'] != 'draft':
        raise HTTPException(409, 'Approved drafts are immutable. Create a new draft for changes.')
    item['title'] = patch.title
    item['requirements'] = [dict(row) for row in patch.requirements]
    item['design'] = {k: str(patch.design.get(k, ''))[:15000] for k in SECTIONS}
    return await save('architecture', item)


@router.post('/architecture/drafts/{id}/approval')
async def approve_architecture_draft(id: str, input: ApprovalInput):
    item = await get_architecture_draft(id)
    if item['status'] != 'draft': raise HTTPException(409, 'Already reviewed')
    item.update(status='approved' if input.approved else 'rejected',
                approved_by=input.reviewer if input.approved else None,
                approved_at=now() if input.approved else None,
                review_comment=input.comment)
    return await save('architecture', item)


@router.get('/architecture/drafts/{id}/export/{kind}/{extension}')
async def export_architecture_draft(id: str, kind: str, extension: str):
    item = await get_architecture_draft(id)
    if item['status'] != 'approved':
        raise HTTPException(409, 'Human approval required before exporting an approved design')
    kind = kind.upper()
    if kind not in ('DDD', 'HLD', 'REQUIREMENTS', 'STORIES'):
        raise HTTPException(422, 'Supported artifact types: DDD, HLD, Requirements, Stories')
    extension = extension.lower()
    if extension == 'docx':
        content, media = word_document(item, kind), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    elif extension == 'pdf':
        content, media = pdf_document(item, kind), 'application/pdf'
    elif extension == 'csv':
        content, media = csv_requirements(item), 'text/csv; charset=utf-8'
    elif extension == 'xlsx':
        content, media = xlsx_requirements(item), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    elif extension == 'json':
        content, media = json.dumps(item['requirements'], ensure_ascii=False, indent=2).encode(), 'application/json'
    else: raise HTTPException(422, 'Unsupported export format')
    safe = re.sub(r'[^A-Za-z0-9_-]+', '-', item['title']).strip('-')[:50] or 'design'
    return Response(content, media_type=media, headers={'Content-Disposition': f'attachment; filename="{safe}-{kind.lower()}.{extension}"', 'Cache-Control': 'no-store'})


@router.get('/architecture/drafts/{id}/diagram/{extension}')
async def render_architecture_diagram(id: str, extension: str):
    from app.v2.diagrams import diagram_png, diagram_svg
    item = await get_architecture_draft(id)
    source = (item.get('design') or {}).get('Sequence Diagram','')
    if not source.strip(): raise HTTPException(422, 'Add Mermaid flowchart or sequenceDiagram source in the design editor first')
    try:
        if extension == 'png': return Response(diagram_png(source), media_type='image/png', headers={'Cache-Control':'no-store'})
        if extension == 'svg': return Response(diagram_svg(source), media_type='image/svg+xml', headers={'Cache-Control':'no-store'})
    except ValueError as exc: raise HTTPException(422, str(exc)) from exc
    raise HTTPException(422, 'Supported diagram formats: PNG, SVG')


@router.post('/architecture/drafts/{id}/publish-jira')
async def publish_approved_jira_stories(id: str, input: JiraPublishInput):
    """Explicit reviewed publishing, one story at a time, with partial outcomes recorded."""
    from app.main import jira, settings
    from app.integrations.jira_client import JiraError
    item = await get_architecture_draft(id)
    if item['status'] != 'approved':
        raise HTTPException(409, 'Human review and approval required before publishing Jira stories')
    if not input.confirm:
        raise HTTPException(422, 'Confirm explicitly before publishing approved Jira stories')
    if not item.get('approved_by'):
        raise HTTPException(409, 'Missing approval record')
    if item.get('published_stories'):
        raise HTTPException(409, 'Already published at least one story; inspect results to avoid duplicate Jira issues')
    # The local demo is NOT a real Jira publish; always mark it explicitly.
    results = []
    for row in item.get('requirements', [])[:35]:
        title = str(row.get('title') or row.get('description') or 'Untitled story')[:240]
        description = str(row.get('description', ''))[:6000]
        acceptance = str(row.get('acceptance_criteria', ''))[:4000]
        try:
            result = await jira.create_story(input.project_key.strip().upper(), title,
                                             description + '\n\nAcceptance criteria:\n' + acceptance)
            results.append({'id': row.get('id'), 'title': title, 'issue_key': result.get('key'),
                            'mode': 'DEMO' if result.get('demo') or settings.mock_mode else 'LIVE', 'status':'created'})
        except JiraError as error:
            results.append({'id':row.get('id'), 'title':title, 'status':'failed',
                            'error':str(error)[:350]})
            # Stop; the already-created Jira issues MUST remain recorded and not be re-published automatically.
            break
        item['published_stories'] = results
        item['published_at'] = now()
        item['published_by'] = input.publisher.strip()
        await save('architecture', item)
    if not results:
        raise HTTPException(422, 'No approved Jira story candidates were found')
    return {'results':results, 'mode':'DEMO' if settings.mock_mode else 'LIVE',
            'note':'Partial results are recorded; never retry publishing blindly.'}


@router.post('/knowledge/documents', status_code=201)
async def index_knowledge(input: IndexDocument):
    if not input.acknowledge_authorized:
        raise HTTPException(422, 'Confirm that this information is authorized for the local knowledge index')
    # V2's single-user local mode does not claim enterprise multi-user RBAC.
    try:
        return await knowledge.upsert(input.source, input.title, input.content, input.source_url, kind=input.kind)
    except ValueError as err: raise HTTPException(422, str(err))


@router.get('/knowledge/stats')
async def knowledge_stats():
    return await knowledge.stats()


@router.post('/knowledge/search')
async def search_knowledge(input: KnowledgeQuestion):
    return await knowledge.search(input.query, top_k=input.top_k)


@router.post('/knowledge/from-jira/{issue_key}')
async def index_jira_story(issue_key: str):
    # Enforce source authorization through configured Jira credentials.
    from app.main import jira, settings
    story = await jira.get_story(issue_key)
    result = await knowledge.upsert('jira:' + issue_key, f'{issue_key}: {story.get("summary", "")}',
                                    story.get('description', '') + '\n' + '\n'.join(story.get('acceptance_criteria') or []),
                                    source_url=f'{settings.jira_base_url.rstrip("/")}/browse/{issue_key}' if settings.jira_base_url else '', kind='issue')
    result['mode'] = 'DEMO' if settings.mock_mode else 'LIVE'
    return result


@router.get('/integrations/status')
async def integration_status():
    from app.main import settings
    def status(enabled): return 'DEMO' if settings.mock_mode else 'CONFIGURED' if enabled else 'NOT_CONFIGURED'
    return {'mode': 'DEMO' if settings.mock_mode else 'LIVE', 'note': 'Configured means credentials are present; use the original connector endpoints to verify access.',
            'connectors': [
                {'name': 'GitHub', 'status': status(bool(settings.github_token or settings.github_app_id))},
                {'name': 'Jira', 'status': status(bool(settings.jira_base_url and settings.jira_api_token))},
                {'name': 'SonarQube', 'status': status(bool(settings.sonar_url and settings.sonar_token))},
                {'name': 'Copilot', 'status': 'DEMO' if settings.mock_mode else 'AUTH_CHECK_REQUIRED'},
                {'name': 'Confluence', 'status': status(bool(__import__('app.v2.integration_config', fromlist=['get_value']).get_value('confluence_url') and __import__('app.v2.integration_config', fromlist=['get_value']).get_value('confluence_api_token')))},
                {'name': 'Dynatrace', 'status': status(bool(__import__('app.v2.integration_config', fromlist=['get_value']).get_value('dynatrace_url') and __import__('app.v2.integration_config', fromlist=['get_value']).get_value('dynatrace_api_token')))}]}


@router.post('/qa/investigations', status_code=201)
async def investigate_qa(input: QAQuestion):
    from app.main import jira, github, settings
    defect = await jira.get_story(input.issue_key)
    description = (defect.get('description', '') + '\n' + input.additional_context).strip()
    candidates = list(dict.fromkeys([*input.repositories, *re.findall(r'https?://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)', description)]))[:12]
    repos = []
    for repo in candidates:
        try:
            details = await github.repository(repo)
            permission = details.get('permissions') or {}
            writable = permission.get('push') is True
            repos.append({'repository': repo, 'access': 'writable' if writable else 'read_only',
                          'can_fix': writable and not settings.mock_mode})
        except Exception:
            repos.append({'repository': repo, 'access': 'not_verified', 'can_fix': False})
    telemetry = {'status': 'not_requested'}
    if input.check_dynatrace:
        from app.v2.integration_config import get_value
        url = get_value('dynatrace_url').rstrip('/')
        token = get_value('dynatrace_api_token')
        if not url or not token:
            telemetry = {'status': 'not_configured', 'message': 'Dynatrace access not configured'}
        elif not input.dynatrace_problem_id:
            telemetry = {'status': 'not_queried', 'message': 'Supply an actual Dynatrace problem ID to correlate'}
        elif not re.fullmatch(r'[A-Za-z0-9_-]{3,140}', input.dynatrace_problem_id):
            raise HTTPException(422, 'Invalid Dynatrace problem identifier')
        else:
            try:
                async with httpx.AsyncClient(timeout=15) as client:
                    result = await client.get(url + '/api/v2/problems/' + input.dynatrace_problem_id,
                                               headers={'Authorization': 'Api-Token ' + token})
                    result.raise_for_status()
                    data = result.json()
                    telemetry = {'status': 'retrieved', 'display_id': data.get('displayId'),
                                 'title': data.get('title'), 'severity': data.get('severityLevel'),
                                 'impact': data.get('impactLevel'), 'start_time': data.get('startTime'),
                                 'problem_id': input.dynatrace_problem_id}
            except (httpx.HTTPError, ValueError):
                telemetry = {'status': 'unavailable', 'message': 'Could not retrieve Dynatrace problem; confirm permissions and ID'}
    evidence = await knowledge.search(defect.get('summary', '') + ' ' + description[:250], top_k=5)
    item = {'issue_key': input.issue_key, 'summary': defect.get('summary',''), 'description': description,
            'status': 'investigation_ready', 'repositories': repos, 'dynatrace': telemetry,
            'knowledge_results': evidence.get('results', []), 'method': 'evidence_collector',
            'suggestion': 'Review the defect, affected code and monitoring evidence. Confirm reproduction and expected behavior before proposing a code change.',
            'confidence': 'undetermined', 'requires_human_review': True,
            'root_cause': None, 'can_autofix': False,
            'warnings': ['No root cause or automated fix has been generated; this is an evidence-first investigation.',
                         'Repository write permission must be verified again before starting a separate developer workflow.'],
            'mode': 'DEMO' if settings.mock_mode else 'LIVE'}
    return await save('qa', item)


@router.get('/qa/investigations')
async def qa_history():
    return {'investigations': await listing('qa')}


@router.post('/architecture/drafts/{id}/copilot-suggestion')
async def suggest_architecture(id: str, input: AIGenerationInput):
    from app.main import copilot, settings
    draft = await get_architecture_draft(id)
    if settings.mock_mode:
        raise HTTPException(409, 'Real Copilot analysis unavailable in DEMO mode; no invented design produced')
    workspace = Path(settings.workspace_root).resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    prompt = ('Analyze these requirements, identify only source-supported design decisions and explicit unknowns. '
              'Produce Markdown with headings for assumptions, constraints, overview, interface, sequence diagram, '
              'solution, request validation, API logic and error handling. No file edits.\n\n' + draft['source_excerpt'][:12000])
    result = await copilot.run_agent('solution-architect', prompt, str(workspace), read_only=True, model=input.model)
    return {'suggestion': result['summary'], 'mode': 'COPILOT_LIVE', 'review_required': True,
            'note': 'Suggestion not applied; copy approved content into editable design sections.'}


@router.post('/architecture/drafts/{id}/generate-structured')
async def generate_structured_architecture(id: str, input: AIGenerationInput):
    from app.v2.agent_generation import generate_architecture_draft
    item = await get_architecture_draft(id)
    result = await generate_architecture_draft(item, model=input.model)
    # Generation modifies the local unapproved draft only. Publishing still needs approval.
    item['requirements'] = result['requirements'] or item['requirements']
    item['design'] = result['design']
    item['ai_generation'] = {key:value for key,value in result.items() if key not in ('requirements','design')}
    return await save('architecture', item)


@router.post('/qa/investigations/{id}/copilot-suggestion')
async def suggest_qa(id: str, input: AIGenerationInput):
    from app.main import copilot, settings
    item = await read('qa', id)
    if not item: raise HTTPException(404, 'Investigation not found')
    if settings.mock_mode: raise HTTPException(409, 'Real Copilot analysis unavailable in DEMO mode')
    workspace = Path(settings.workspace_root).resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    prompt = ('Read-only defect investigation. Propose hypotheses with confidence and evidence gaps. '
              'Do not pretend any logs or source files were retrieved unless included below. '
              'Do not modify or write files.\nDefect:\n' + item.get('description','')[:7000]
              + '\nDynatrace:\n' + json.dumps(item.get('dynatrace', {}))[:1500]
              + '\nKnowledge evidence:\n' + json.dumps(item.get('knowledge_results', []))[:4500])
    result = await copilot.run_agent('code-review', prompt, str(workspace), read_only=True, model=input.model)
    return {'suggestion': result['summary'], 'review_required': True, 'mode': 'COPILOT_LIVE',
            'note': 'No source changes made. Start developer workflow only with verified write access and user approval.'}


@router.post('/developer/multi-run', status_code=202)
async def start_multi_run(payload: dict):
    """One parent record, independent child workflows and approvals. Partial success is visible."""
    from app.main import create_workflow
    from app.schemas.models import WorkflowRequest
    items = payload.get('repositories') or []
    if not isinstance(items, list) or not (1 <= len(items) <= 8):
        raise HTTPException(422, 'Choose 1–8 repositories for a multi-run')
    if payload.get('confirm') is not True:
        raise HTTPException(422, 'Explicitly confirm launching individual approval-gated child workflows')
    results = []
    for item in items:
        try:
            request = WorkflowRequest(**{**payload.get('common', {}), **item})
            child = await create_workflow(request)
            results.append({'repository': request.repository, 'run_id': child['run_id'], 'status': 'started'})
        except Exception as err:
            results.append({'repository': str(item.get('repository', 'unknown')), 'run_id': None,
                            'status': 'failed', 'error': str(getattr(err, 'detail', type(err).__name__))[:400]})
    parent = await save('multi', {'children': results, 'status': 'partial' if any(r['status']=='failed' for r in results) else 'started',
                                  'note': 'Each child has independent approvals and CI results. Not an atomic multi-repository transaction.'})
    return parent


@router.get('/developer/multi-run')
async def multi_run_history():
    return {'runs': await listing('multi')}

# UI-first configuration endpoints, sharing V2 authorization.
from app.v2.settings_routes import router as configuration_router
router.include_router(configuration_router)

from app.v2.knowledge_routes import router as enterprise_knowledge_router
router.include_router(enterprise_knowledge_router)

from app.v2.workflow_center import router as workflow_center_router
router.include_router(workflow_center_router)

from app.v2.usage_routes import router as usage_preferences_router
router.include_router(usage_preferences_router)
