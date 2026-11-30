"""Opt-in, authenticated enterprise connectors for the local RAG index.

Sources are fetched only after the user initiates an indexing operation; no
background sweeping of confidential systems. No remote embedding calls unless
an approved embedding endpoint is explicitly configured.
"""
from __future__ import annotations
import base64
import re
from urllib.parse import quote
import httpx
from app.v2.integration_config import get_value
from app.v2.engine import knowledge

class ConfluenceSource:
    def __init__(self):
        self.url = get_value('confluence_url').rstrip('/')
        self.token = get_value('confluence_api_token')
        self.email = get_value('confluence_email')
        self.mode = get_value('confluence_auth_type') or 'bearer'
        if not self.url or not self.token: raise ValueError('Configure Confluence access in Settings first')
        if self.mode=='basic' and not self.email: raise ValueError('Confluence Basic authentication requires email')

    def _headers(self):
        if self.mode=='basic':
            value=base64.b64encode(f'{self.email}:{self.token}'.encode()).decode()
            return {'Authorization':'Basic '+value,'Accept':'application/json'}
        return {'Authorization':'Bearer '+self.token,'Accept':'application/json'}

    async def find_pages(self, space: str='', query: str='', limit: int=25):
        if space and not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', space): raise ValueError('Invalid Confluence space')
        if len(query)>100: raise ValueError('Search query too long')
        cql='type=page'
        if space: cql+=f' and space="{space}"'
        if query: cql+=' and text~"'+query.replace('"','').replace('\\','')+'"'
        base='/wiki' if '/wiki' not in self.url.lower() else ''
        url=self.url+base+'/rest/api/content/search'
        async with httpx.AsyncClient(timeout=24) as client:
            response=await client.get(url,params={'cql':cql,'expand':'body.storage,version,space','limit':min(limit,50)},headers=self._headers())
            response.raise_for_status()
            data=response.json()
        pages=[]
        from html import unescape
        for row in data.get('results',[]):
            html=(row.get('body',{}).get('storage') or {}).get('value','')
            text=unescape(re.sub(r'<[^>]*>',' ',html))
            pageurl=(row.get('_links') or {}).get('webui','')
            pages.append({'id':str(row.get('id','')),'title':row.get('title','Untitled'),
                'text':text[:200000],'url':self.url+base+pageurl if pageurl.startswith('/') else '',
                'version':(row.get('version') or {}).get('number')})
        return pages

async def index_confluence(space: str, limit: int=20):
    pages=await ConfluenceSource().find_pages(space=space,limit=min(limit,50))
    result=[]
    for page in pages:
        if len(page['text'].strip())<15: continue
        indexed=await knowledge.upsert('confluence:'+page['id'],page['title'],page['text'],page['url'],kind='document')
        result.append({'title':page['title'],'source_id':page['id'],**indexed})
    return result

async def index_github(repository: str, branch: str, limit: int=30):
    from app import main
    client=main.github
    client.validate_repository(repository)
    client.validate_branch_name(branch)
    if limit<1 or limit>100: raise ValueError('Choose between 1 and 100 files')
    if main.settings.mock_mode: raise ValueError('Live GitHub indexing is unavailable in demo mode')
    info=await client._request('GET',f'/repos/{repository}/branches/{quote(branch,safe="")}')
    sha=(info.get('commit') or {}).get('sha')
    if not sha: raise ValueError('Could not determine branch revision')
    commit=await client._request('GET',f'/repos/{repository}/git/commits/{sha}')
    tree_sha=(commit.get('tree') or {}).get('sha')
    if not tree_sha: raise ValueError('Could not locate repository tree')
    tree=await client._request('GET',f'/repos/{repository}/git/trees/{tree_sha}',params={'recursive':1})
    if tree.get('truncated'): raise ValueError('Repository tree is truncated; choose a narrower indexed source')
    allow=('.java','.py','.ts','.tsx','.js','.jsx','.json','.md','.yml','.yaml','.xml','.go','.kt','.cs','.sql')
    candidates=[row for row in tree.get('tree',[]) if row.get('type')=='blob' and row.get('path','').endswith(allow)
                and 0 < row.get('size',0) <= 120_000 and not any(part in row.get('path','') for part in ('node_modules/','.git/','dist/','build/','target/','vendor/','.env'))]
    indexed=[]
    for file in candidates[:limit]:
        path=file['path']
        raw=await client._request('GET',f'/repos/{repository}/contents/{quote(path,safe="/")}',params={'ref':sha})
        if raw.get('encoding')!='base64': continue
        content=base64.b64decode(raw.get('content',''),validate=False).decode('utf-8',errors='replace')
        result=await knowledge.upsert('github:'+repository+':'+branch+':'+path,
            repository+' / '+path+' @ '+sha[:12],content,
            raw.get('html_url',''),kind='code')
        indexed.append({'path':path,'revision':sha[:12],**result})
    return {'repository':repository,'branch':branch,'sha':sha,'indexed_files':len(indexed),
            'candidate_files':len(candidates),'limit':limit,'truncated_by_limit':len(candidates)>limit,'items':indexed}
