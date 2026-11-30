"""Offline contract tests for AI DLC 2.0; no corporate credentials required."""
import asyncio
import io
import json
from pathlib import Path
import zipfile

import pytest
from fastapi import HTTPException
from docx import Document
from app.v2 import engine
from app.v2.formats import pdf_document, word_document, csv_requirements, xlsx_requirements
from app.v2.routes import Intake, DraftUpdate, ApprovalInput, create_architecture_draft, get_architecture_draft, update_architecture_draft, approve_architecture_draft, export_architecture_draft

SOURCE = 'The system must support account lookup.\nThe API shall return a 404 when the account is absent.\nThe user should download a reviewable DDD document.'


def test_extraction_keeps_source_evidence():
    draft=engine.make_draft('Account lookup',SOURCE,'requirements.txt')
    assert draft['status']=='draft'
    assert len(draft['requirements'])==3
    assert all(row['description']==row['evidence'] for row in draft['requirements'])
    assert all(not value for value in draft['design'].values())


def test_native_exports_and_formula_injection_guard():
    draft=engine.make_draft('Account lookup',SOURCE,'requirements.txt')
    draft['approved_by']='Test Reviewer';draft['approved_at']=engine.now()
    draft['requirements'][0]['title']='=2+3'
    docx=word_document(draft)
    assert any('TECHNICAL DESIGN' in p.text for p in Document(io.BytesIO(docx)).paragraphs)
    assert pdf_document(draft).startswith(b'%PDF')
    assert b'Acceptance criteria' in csv_requirements(draft)
    with zipfile.ZipFile(io.BytesIO(xlsx_requirements(draft))) as f:
        sheet=f.read('xl/worksheets/sheet1.xml').decode()
        assert "'=2+3" in sheet
        assert '<f>' not in sheet


def test_human_approval_gates_exports(tmp_path, monkeypatch):
    monkeypatch.setattr(engine, 'DATA_ROOT',tmp_path)
    async def exercise():
        draft=await create_architecture_draft(Intake(title='Account lookup',source_text=SOURCE))
        with pytest.raises(HTTPException) as err:
            await export_architecture_draft(draft['id'],'DDD','pdf')
        assert err.value.status_code==409
        edited=await update_architecture_draft(draft['id'], DraftUpdate(title=draft['title'], requirements=draft['requirements'], design={'Overview':'Confirmed by reviewer'}))
        assert edited['design']['Overview']=='Confirmed by reviewer'
        approved=await approve_architecture_draft(draft['id'],ApprovalInput(reviewer='Reviewer A', approved=True))
        assert approved['status']=='approved'
        response=await export_architecture_draft(draft['id'],'DDD','pdf')
        assert response.body.startswith(b'%PDF')
        with pytest.raises(HTTPException):
            await update_architecture_draft(draft['id'],DraftUpdate(title='Revised', requirements=[], design={}))
    asyncio.run(exercise())


def test_incremental_index_and_real_retrieval(tmp_path,monkeypatch):
    monkeypatch.setattr(engine,'DATA_ROOT',tmp_path)
    idx=engine.KnowledgeIndex()
    async def exercise():
        first=await idx.upsert('doc:one','Test document',SOURCE)
        assert first['status']=='indexed'
        same=await idx.upsert('doc:one','Test document',SOURCE)
        assert same['status']=='unchanged'
        result=await idx.search('404 account lookup')
        assert result['results']
        assert result['results'][0]['source']=='doc:one'
        assert result['mode']=='lexical_bm25'
        assert (await idx.search('404 account lookup'))['cache']=='hit'
        stats=await idx.stats()
        assert stats['documents']==1
    asyncio.run(exercise())


def test_existing_branch_mock_is_protection_aware():
    from app.integrations.github_client import GitHubClient, GitHubError
    client=GitHubClient('', 'https://api.github.com', mock=True)
    async def exercise():
        result=await client.branch_summary('RogersCommunications/test','feature/DEMO-101','main')
        assert result['exists'] and not result['protected']
        await client.prepare_existing_workspace('RogersCommunications/test','./workspaces','run','feature/DEMO-101','main')
        with pytest.raises(GitHubError):
            await client.prepare_existing_workspace('RogersCommunications/test','./workspaces','run','main','develop')
    asyncio.run(exercise())


def test_jira_publishing_requires_approval_and_prevents_duplicate(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace
    from app.v2.routes import JiraPublishInput, publish_approved_jira_stories
    from app.integrations.jira_client import JiraClient
    monkeypatch.setattr(engine, 'DATA_ROOT', tmp_path)
    fake = SimpleNamespace(jira=JiraClient('', '', '', mock=True), settings=SimpleNamespace(mock_mode=True))
    monkeypatch.setitem(sys.modules, 'app.main', fake)
    async def exercise():
        draft = await create_architecture_draft(Intake(title='Approval test', source_text=SOURCE))
        confirm = JiraPublishInput(project_key='POM', publisher='Reviewer A', confirm=True)
        with pytest.raises(HTTPException) as err:
            await publish_approved_jira_stories(draft['id'], confirm)
        assert err.value.status_code == 409
        await approve_architecture_draft(draft['id'],ApprovalInput(reviewer='Reviewer A'))
        with pytest.raises(HTTPException) as err:
            await publish_approved_jira_stories(draft['id'],JiraPublishInput(project_key='POM',publisher='Reviewer A',confirm=False))
        assert err.value.status_code == 422
        result=await publish_approved_jira_stories(draft['id'],confirm)
        assert result['mode']=='DEMO'
        assert len(result['results'])==3
        assert all(row['status']=='created' for row in result['results'])
        with pytest.raises(HTTPException) as err:
            await publish_approved_jira_stories(draft['id'],confirm)
        assert err.value.status_code==409
    asyncio.run(exercise())
