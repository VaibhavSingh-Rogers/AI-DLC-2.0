"""UI-configurable connectors. All endpoints inherit API bearer authentication."""
from __future__ import annotations
import base64
from datetime import datetime, timezone
import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.v2 import integration_config as cfg

router = APIRouter(prefix='/integrations', tags=['Integration configuration'])

class ConfigUpdate(BaseModel):
    values: dict[str,str] = Field(default_factory=dict)
    secrets: dict[str,str] = Field(default_factory=dict)
    clear_secrets: list[str] = Field(default_factory=list)
    confirm_live: bool=False

@router.get('/configuration')
async def list_configuration():
    return cfg.settings_view()

@router.put('/configuration/{name}')
async def set_configuration(name: str, body: ConfigUpdate):
    from app import main
    if any(not task.done() for task in main.run_tasks.values()) or any(not task.done() for task in main.tasks):
        raise HTTPException(409, 'Finish running developer workflows before modifying integration credentials')
    if name=='runtime' and body.values.get('mock_mode')=='false' and not body.confirm_live:
        raise HTTPException(422, 'Explicit confirmation required before activating live integration calls')
    try:
        result = cfg.update(name, body.values, body.secrets, body.clear_secrets)
        cfg.refresh_clients(main.settings, main)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {'integration':name, 'configuration':result, 'saved':True, 'restart_required':name=='runtime',
            'note':'Reload the Angular page after changing execution mode to refresh badges and available controls.' if name=='runtime' else ''}

@router.post('/{name}/test')
async def test_connection(name: str):
    if name not in cfg.ALL: raise HTTPException(404, 'Unknown integration')
    if name=='runtime':return {'name':name,'status':'LOCAL','verified':True,'message':'Runtime settings are managed by the backend; there is no remote connection to test.'}
    from app import main
    if main.settings.mock_mode:
        return {'name':name, 'status':'DEMO', 'verified':False,
                'message':'Demo mode is active. A real connection has not been tested.'}
    try:
        if name == 'github':
            result = await main.github._request('GET','/user')
            return {'name':name,'status':'CONNECTED','verified':True,'identity':result.get('login')}
        if name == 'jira':
            result = await main.jira._request('GET','myself')
            return {'name':name,'status':'CONNECTED','verified':True,'identity':result.get('displayName') or result.get('name')}
        if name == 'sonar':
            url=cfg.get_value('sonar_url').rstrip('/')
            token=cfg.get_value('sonar_token')
            if not url or not token: raise ValueError('Configure SonarQube URL and token first')
            async with httpx.AsyncClient(timeout=12) as c:
                r=await c.get(url+'/api/authentication/validate', auth=(token,''))
                r.raise_for_status()
                if not r.json().get('valid'): raise ValueError('SonarQube rejected the token')
            return {'name':name,'status':'CONNECTED','verified':True}
        if name == 'dynatrace':
            url=cfg.get_value('dynatrace_url').rstrip('/')
            token=cfg.get_value('dynatrace_api_token')
            if not url or not token: raise ValueError('Configure Dynatrace URL and API token first')
            async with httpx.AsyncClient(timeout=12) as c:
                r=await c.get(url+'/api/v2/problems',params={'pageSize':1},headers={'Authorization':'Api-Token '+token})
                r.raise_for_status()
            return {'name':name,'status':'CONNECTED','verified':True}
        if name == 'confluence':
            from app.v2.enterprise_sources import ConfluenceSource
            pages=await ConfluenceSource().find_pages(limit=1)
            return {'name':name,'status':'CONNECTED','verified':True,
                    'message':f'Confluence search authenticated ({len(pages)} visible page(s) sampled).'}
        if name == 'copilot':
            models=await main.copilot.list_models()
            return {'name':name,'status':'CONNECTED','verified':True,
                    'models':len(models) if isinstance(models,list) else None}
        if name == 'rag':
            from app.v2.embeddings import enabled, embed
            if not enabled(): raise ValueError('Embedding endpoint and model are not configured')
            vector=(await embed(['test embedding connection']))[0]
            return {'name':name,'status':'CONNECTED','verified':True,'vector_dimensions':len(vector)}
    except Exception as exc:
        # Sanitized: NEVER echo request URLs, credentials or untrusted exception text.
        return {'name':name,'status':'ERROR','verified':False,
                'message':f'{type(exc).__name__}: connection/authentication failed. Check backend diagnostics and permissions.'}

@router.get('/health-summary')
async def health_summary():
    from app import main
    return {'mode':'DEMO' if main.settings.mock_mode else 'LIVE',
            'connectors': [{'name':name, 'configured':bool(cfg.get_value(name+'_token') or cfg.get_value(name+'_api_token') or cfg.get_value(name+'_url') or cfg.get_value(name+'_base_url')),
                            'tested':False} for name in cfg.ALL]}
