"""Opt-in estimation settings; never mix computed values with provider telemetry."""
from __future__ import annotations
from fastapi import APIRouter
from pydantic import BaseModel, Field
from app.v2.engine import read,save

router=APIRouter(prefix='/copilot',tags=['Copilot usage preferences'])
PREF_ID='00000000-0000-0000-0000-000000000001'
class Estimates(BaseModel):
    enabled:bool=False
    warning_input_tokens:int=Field(default=50000,ge=0,le=10000000)
    assumed_output_tokens:int=Field(default=1500,ge=0,le=300000)
    input_price_per_million:float|None=Field(default=None,ge=0,le=10000)
    output_price_per_million:float|None=Field(default=None,ge=0,le=10000)
    currency:str=Field(default='USD',max_length=10)

class EstimateRequest(BaseModel):
    input_characters:int=Field(ge=0,le=2000000)
    output_tokens:int|None=Field(default=None,ge=0,le=300000)
    model:str=Field(default='unknown',max_length=100)

@router.get('/estimate-settings')
async def get_settings():
    item=await read('preferences',PREF_ID)
    return item or Estimates().model_dump()

@router.put('/estimate-settings')
async def put_settings(value:Estimates):
    return await save('preferences',{'id':PREF_ID,**value.model_dump()})

@router.post('/estimate')
async def estimate(value:EstimateRequest):
    pref=Estimates(**(await get_settings()))
    if not pref.enabled:
        return {'status':'disabled','estimated':True,'message':'Estimates disabled; only real provider metrics are displayed.'}
    # 3–5 chars/token is explicitly a rough heuristic, not a model tokenizer.
    input_low=value.input_characters//5
    input_high=(value.input_characters+2)//3
    output=value.output_tokens if value.output_tokens is not None else pref.assumed_output_tokens
    price_min=price_max=None
    if pref.input_price_per_million is not None and pref.output_price_per_million is not None:
        price_min=round((input_low*pref.input_price_per_million+output*pref.output_price_per_million)/1000000,6)
        price_max=round((input_high*pref.input_price_per_million+output*pref.output_price_per_million)/1000000,6)
    return {'status':'estimated','estimated':True,'model':value.model,'input_tokens_range':[input_low,input_high],
            'output_tokens_assumed':output,'estimated_cost_range':[price_min,price_max],
            'currency':pref.currency,'budget_warning':bool(pref.warning_input_tokens and input_high>pref.warning_input_tokens),
            'warning':'ROUGH ESTIMATE ONLY. Actual Copilot billing, provider usage and model token counts may differ significantly.'}
