"""Expanded offline acceptance checks. These never call company systems."""
import asyncio
import io
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from docx import Document

from app.v2 import engine, integration_config as cfg
from app.v2.diagrams import diagram_png, diagram_svg
from app.v2.formats import word_document
from app.v2.agent_generation import _json_response, generate_architecture_draft
from app.v2.workflow_center import PlanRequest, StageDecision, plan_workflow, decide_stage
from app.v2.usage_routes import Estimates, EstimateRequest, put_settings, estimate
from app.v2.knowledge_routes import AskQuestion, answer

SOURCE='The API must validate discount priority before processing.\nThe system shall reject invalid priority with HTTP 400.'


def test_vault_can_be_used_entirely_from_backend_without_env_file(tmp_path,monkeypatch):
    monkeypatch.setattr(cfg,'DATA',tmp_path)
    monkeypatch.setenv('GITHUB_TOKEN','OLD_ENV_TOKEN')
    cfg.update('github',{'github_organization':'RogersCommunications'}, {'github_token':'test_secret_not_real'},[])
    assert cfg.get_value('github_token')=='test_secret_not_real'
    view=cfg.settings_view()
    assert view['github']['secrets_configured']['github_token']
    assert 'test_secret_not_real' not in json.dumps(view)
    assert 'test_secret_not_real' not in (tmp_path/'configuration.json').read_text()
    assert (tmp_path/'secrets.enc').exists()
    cfg.update('github',{}, {}, ['github_token'])
    assert cfg.get_value('github_token')==''  # clear even if .env contains previous value
    assert not cfg.settings_view()['github']['secrets_configured']['github_token']


def test_runtime_setting_requires_values_and_types(tmp_path,monkeypatch):
    monkeypatch.setattr(cfg,'DATA',tmp_path)
    with pytest.raises(ValueError):cfg.update('runtime',{'mock_mode':'maybe'},{},[])
    cfg.update('runtime',{'mock_mode':'false','ci_poll_interval_seconds':'15'},{},[])
    fake=SimpleNamespace(mock_mode=True,ci_poll_interval_seconds=10)
    cfg.apply_overrides(fake)
    assert fake.mock_mode is False and fake.ci_poll_interval_seconds==15


def test_safe_local_diagram_rendering():
    flow='flowchart TD\nA[Requirement review] --> B[Approval]\nB --> C[Development]'
    assert b'<svg' in diagram_svg(flow)
    assert diagram_png(flow).startswith(b'\x89PNG')
    seq='sequenceDiagram\nparticipant UI\nparticipant API\nUI->>API: Start\nAPI-->>UI: Response'
    svg=diagram_svg(seq).decode()
    assert svg.count('width="140" height="50"')==2
    assert 'Response' in svg
    assert '&lt;script&gt;' in diagram_svg('flowchart TD\nA[<script>] --> B[Safe]').decode()
    with pytest.raises(ValueError):diagram_svg('not actually Mermaid')


def test_approved_ddd_contains_rendered_diagram_and_no_sample_narrative():
    draft=engine.make_draft('Priority planning',SOURCE)
    draft['design']['Sequence Diagram']='sequenceDiagram\nparticipant API\nparticipant DB\nAPI->>DB: Validate priority'
    draft['approved_by']='Human reviewer';draft['approved_at']=engine.now()
    result=word_document(draft,'DDD')
    document=Document(io.BytesIO(result))
    text=' '.join(p.text for p in document.paragraphs)
    assert 'TECHNICAL DESIGN' in text
    assert 'IVR IL APIs Error Handling' not in text
    assert len(document.inline_shapes)>=1


def test_json_model_output_requires_real_evidence(monkeypatch,tmp_path):
    class FakeCopilot:
        async def run_agent(self,*args,**kwargs):
            return {'summary':json.dumps({'requirements':[
               {'title':'Validate priority','description':'Ensure valid values',
                'acceptance_criteria':'Return 400 on invalid input','evidence':'The API must validate discount priority before processing.'},
               {'title':'Invented behavior','description':'No actual source','evidence':'Data not present'}],
                'design':{'Overview':'Source-supported design, details TBD'},'unknowns':['Downstream API unknown']})}
    monkeypatch.setitem(sys.modules,'app.main',SimpleNamespace(settings=SimpleNamespace(mock_mode=False,workspace_root=str(tmp_path)),copilot=FakeCopilot()))
    async def run():
        draft=engine.make_draft('Test',SOURCE)
        result=await generate_architecture_draft(draft)
        assert result['source_verified_requirements']==1
        assert result['source_unverified_requirements']==1
        assert result['review_required']
        assert result['design']['Overview'].startswith('Source')
    asyncio.run(run())


def test_stage_workflow_cannot_advance_without_approved_artifact(tmp_path,monkeypatch):
    monkeypatch.setattr(engine,'DATA_ROOT',tmp_path)
    async def run():
        draft=await engine.save('architecture',engine.make_draft('Architecture',SOURCE))
        plan=await plan_workflow(PlanRequest(title='Priority workflow',start_stage='architecture',end_stage='qa'))
        with pytest.raises(HTTPException):
            await decide_stage(plan['id'],StageDecision(reviewer='Reviewer',approved=True,evidence_id=draft['id']))
        draft['status']='approved';draft['approved_by']='Reviewer';await engine.save('architecture',draft)
        result=await decide_stage(plan['id'],StageDecision(reviewer='Reviewer',approved=True,evidence_id=draft['id']))
        assert result['stages'][result['current_index']]=='developer'
    asyncio.run(run())


def test_estimate_is_explicit_and_opt_in(tmp_path,monkeypatch):
    monkeypatch.setattr(engine,'DATA_ROOT',tmp_path)
    async def run():
        await put_settings(Estimates(enabled=False))
        out=await estimate(EstimateRequest(input_characters=8000))
        assert out['status']=='disabled'
        await put_settings(Estimates(enabled=True, input_price_per_million=2.0,output_price_per_million=8.0))
        out=await estimate(EstimateRequest(input_characters=8000,model='test'))
        assert out['estimated'] is True and out['input_tokens_range'][1]>out['input_tokens_range'][0]
        assert out['estimated_cost_range'][1] is not None
    asyncio.run(run())


def test_ask_rogers_demo_returns_only_real_indexed_evidence(tmp_path,monkeypatch):
    monkeypatch.setattr(engine,'DATA_ROOT',tmp_path)
    index=engine.KnowledgeIndex();monkeypatch.setattr('app.v2.knowledge_routes.knowledge',index)
    monkeypatch.setitem(sys.modules,'app.main',SimpleNamespace(settings=SimpleNamespace(mock_mode=True)))
    async def run():
        result=await answer(AskQuestion(query='discount priority'))
        assert result['mode']=='NO_EVIDENCE' and not result['verified']
        await index.upsert('local:priority','Real requirement',SOURCE)
        result=await answer(AskQuestion(query='discount priority'))
        assert result['mode']=='EVIDENCE_ONLY' and result['citations']
        assert not result['verified']
    asyncio.run(run())


def test_python_ast_semantic_code_chunking():
    source = 'class PromotionService:\n    def calculate_priority(self, priority):\n        return priority + 1\n'
    found = engine.chunks_from_text(source, 'code', source='github:org/repo:main:services/promotion.py')
    assert any('AST symbol: PromotionService' in x for x in found)
    assert any('AST symbol: calculate_priority' in x for x in found)


def test_separate_knowledge_api_demands_local_auth(monkeypatch):
    from fastapi.testclient import TestClient
    from app.v2 import knowledge_standalone
    monkeypatch.setattr(knowledge_standalone.settings, 'api_token', 'test-only-secret')
    client = TestClient(knowledge_standalone.app)
    assert client.get('/api/v1/knowledge/stats').status_code == 401
    response = client.get('/api/v1/knowledge/stats', headers={'Authorization': 'Bearer test-only-secret'})
    assert response.status_code == 200
    assert 'documents' in response.json()
