"""Unified local workflow catalog and explicit stage-completion ledger."""
from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.v2.engine import now,read,save,listing

router=APIRouter(prefix='/workflows',tags=['AI DLC workflow center'])
STAGES=['architecture','developer','qa']

class PlanRequest(BaseModel):
    title: str=Field(min_length=3,max_length=180)
    start_stage: str
    end_stage: str
    reference: str=Field(default='',max_length=140)

class StageDecision(BaseModel):
    approved: bool
    reviewer: str=Field(min_length=2,max_length=80)
    evidence_id: str=Field(default='',max_length=140)
    comment: str=Field(default='',max_length=1200)

@router.post('/plans',status_code=201)
async def plan_workflow(body:PlanRequest):
    if body.start_stage not in STAGES or body.end_stage not in STAGES:
        raise HTTPException(422,'Use Architecture, Developer or QA as the start/end stage')
    if STAGES.index(body.start_stage)>STAGES.index(body.end_stage):
        raise HTTPException(422,'End stage must not precede start stage')
    stages=STAGES[STAGES.index(body.start_stage):STAGES.index(body.end_stage)+1]
    return await save('plans',{'title':body.title,'reference':body.reference,'stages':stages,'current_index':0,
         'state':'awaiting_stage_completion','decisions':[], 'requires_evidence':True})

@router.get('/plans')
async def get_plans():return {'plans':await listing('plans')}

@router.post('/plans/{id}/decision')
async def decide_stage(id:str,body:StageDecision):
    plan=await read('plans',id)
    if not plan:raise HTTPException(404,'Workflow plan not found')
    if plan['state']!='awaiting_stage_completion':raise HTTPException(409,'Workflow is no longer active')
    stage=plan['stages'][plan['current_index']]
    if body.approved:
        if not body.evidence_id:raise HTTPException(422,'An actual approved artifact/run reference is required')
        if stage=='architecture':
            artifact=await read('architecture',body.evidence_id)
            if not artifact or artifact.get('status')!='approved':
                raise HTTPException(409,'Architecture stage requires a human-approved architecture draft ID')
        elif stage=='qa':
            artifact=await read('qa',body.evidence_id)
            if not artifact or artifact.get('status')!='investigation_ready':
                raise HTTPException(409,'QA stage requires an existing investigation ID')
        else:
            from app import main
            try:artifact=await main.store.get(body.evidence_id)
            except Exception:artifact=None
            if not artifact or artifact.get('phase')!='completed':
                raise HTTPException(409,'Developer stage requires a completed developer workflow run ID')
    plan['decisions'].append({'stage':stage,'approved':body.approved,'reviewer':body.reviewer,
                               'evidence_id':body.evidence_id if body.approved else '',
                               'comment':body.comment,'at':now()})
    if not body.approved:plan['state']='rejected'
    elif plan['current_index']==len(plan['stages'])-1:plan['state']='completed'
    else:plan['current_index']+=1
    return await save('plans',plan)

@router.get('/summary')
async def workflow_summary():
    from app import main
    records=[]
    try:
        for id,item in await main.store.list_runs():
            records.append({'id':id,'kind':'Developer','title':item.get('jira_key') or item.get('repository') or 'Developer run',
                            'state':item.get('phase','unknown'),'updated_at':item.get('updated_at') or item.get('created_at') or '',
                            'open_as':'developer'})
    except Exception:pass
    for collection,name in [('architecture','Architecture'),('qa','QA'),('multi','Multi-repository'),('index_jobs','Indexing'),('plans','Stage plan')]:
        for item in await listing(collection):
            records.append({'id':item['id'],'kind':name,'title':item.get('title') or item.get('issue_key') or
                item.get('request',{}).get('repository') or item.get('request',{}).get('space') or name,
                'state':item.get('status') or item.get('state') or 'unknown',
                'updated_at':item.get('updated_at',''),'open_as':collection})
    return {'records':sorted(records,key=lambda r:r['updated_at'],reverse=True)[:350],
            'count':len(records)}

@router.get('/multi/{id}')
async def multi_run_status(id:str):
    from app import main
    record=await read('multi',id)
    if not record:raise HTTPException(404,'Multi-repository run not found')
    results=[]
    for row in record.get('children',[]):
        if not row.get('run_id'):
            results.append(row)
            continue
        try:
            current=await main.store.get(row['run_id'])
            results.append({**row,'phase':current.get('phase'), 'pending_approval':current.get('pending_approval'),
                            'status':current.get('phase')})
        except Exception:
            results.append({**row,'status':'unknown','note':'Could not retrieve child status'})
    return {'parent_id':id,'children':results,
            'aggregate':'failed_or_partial' if any(x.get('status') in {'failed','unknown'} for x in results) else
                'completed' if results and all(x.get('status')=='completed' for x in results) else 'in_progress',
            'note':'Each repository has its own independent human approvals and CI checks.'}
