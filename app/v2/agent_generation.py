"""Read-only structured generation, always persisted as an unapproved draft."""
from __future__ import annotations
import json
import re
from pathlib import Path
from fastapi import HTTPException
from app.v2.formats import SECTIONS
from app.v2.engine import now


def _json_response(text: str)->dict:
    text=text.strip()
    text=re.sub(r'^```(?:json)?\s*|\s*```$', '',text, flags=re.I)
    try:
        result=json.loads(text)
    except json.JSONDecodeError:
        match=re.search(r'\{[\s\S]*\}',text)
        if not match:raise ValueError('Copilot did not return structured JSON. No changes were applied.')
        try:result=json.loads(match.group(0))
        except json.JSONDecodeError as exc:raise ValueError('Copilot returned malformed JSON. No changes were applied.') from exc
    if not isinstance(result,dict):raise ValueError('Expected a JSON object')
    return result


async def generate_architecture_draft(draft:dict, model:str='auto')->dict:
    from app import main
    if main.settings.mock_mode:raise HTTPException(409,'Live AI generation is disabled in demo mode')
    if draft['status']!='draft':raise HTTPException(409,'Only an unapproved draft can be regenerated')
    context=draft.get('source_text') or draft.get('source_excerpt') or ''
    evidence=context[:22000]
    schema={'requirements':[{'title':'','description':'','acceptance_criteria':'','evidence':''}],
        'design':{key:'' for key in SECTIONS},'unknowns':['']}
    prompt=('Read-only enterprise solution-architecture assistant. Produce JSON ONLY, without code fences, '
        'matching the following schema:\n'+json.dumps(schema)+'\n'
        'Each requirement evidence must be an EXACT substring from SOURCE. '
        'Do not invent endpoints, services, API contracts or code structures. '
        'Keep uncertain details as "TBD (unverified)" and list them in unknowns. '
        'The "Sequence Diagram" section may contain Mermaid sequenceDiagram or flowchart TD syntax, '
        'but only if SOURCE supplies the participants/interactions. '
        'Do not modify files or call external publishing tools.\nSOURCE:\n'+evidence)
    workspace=Path(main.settings.workspace_root).resolve()
    workspace.mkdir(parents=True,exist_ok=True)
    result=await main.copilot.run_agent('solution-architect',prompt,str(workspace),read_only=True,model=model)
    try: output=_json_response(str(result.get('summary') or ''))
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc
    design=output.get('design') or {}
    if not isinstance(design,dict):raise HTTPException(422,'Invalid design structure from model')
    normalized={key:str(design.get(key,'')).strip()[:15000] for key in SECTIONS}
    requirements=[]
    for i,item in enumerate(output.get('requirements') or []):
        if not isinstance(item,dict):continue
        original=str(item.get('evidence','')).strip()[:800]
        if not original or original not in context:
            # Unverifiable requirements must not be presented as source-grounded.
            status='needs_evidence';evidence_excerpt='No exact supporting quotation was verified in the uploaded source'
        else:
            status='draft';evidence_excerpt=original
        requirements.append({'id':f'REQ-{i+1:03d}','title':str(item.get('title',''))[:130],
            'description':str(item.get('description',''))[:3000],
            'acceptance_criteria':str(item.get('acceptance_criteria',''))[:2000],
            'evidence':evidence_excerpt,'status':status})
        if len(requirements)>=60:break
    return {'requirements':requirements,'design':normalized,
            'unknowns':[str(value)[:500] for value in (output.get('unknowns') or [])[:30]],
            'source_verified_requirements':sum(r['status']=='draft' for r in requirements),
            'source_unverified_requirements':sum(r['status']=='needs_evidence' for r in requirements),
            'method':'COPILOT_LIVE_STRUCTURED','generated_at':now(), 'review_required':True}
