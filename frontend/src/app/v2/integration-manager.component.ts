import { CommonModule } from '@angular/common';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { Component, Input, OnChanges, SimpleChanges } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { firstValueFrom } from 'rxjs';

type Connector = 'runtime'|'github'|'jira'|'sonar'|'copilot'|'confluence'|'dynatrace'|'rag';
type Field = {key:string;label:string;placeholder?:string;type?:'select'|'password'|'text';options?:string[]};
const serviceDefs: {id:Connector;title:string;description:string;symbol:string;fields:Field[];secrets:Field[]}[] = [
  {id:'runtime',title:'Execution mode',description:'Demo or live connections • CI polling preferences',symbol:'⚙',fields:[
   {key:'mock_mode',label:'Execution mode',type:'select',options:['true','false']},
   {key:'ci_poll_interval_seconds',label:'CI polling interval (seconds)',placeholder:'15'},
   {key:'ci_timeout_seconds',label:'CI timeout (seconds)',placeholder:'1800'},
   {key:'sonar_required',label:'Legacy Sonar requirement',type:'select',options:['true','false']}],secrets:[]},
  {id:'github', title:'GitHub', description:'PAT or GitHub App • Organization • Repository access',symbol:'⌘',fields:[
   {key:'github_organization',label:'Organization',placeholder:'RogersCommunications'},
   {key:'github_api_url',label:'GitHub API URL',placeholder:'https://api.github.com'},
   {key:'github_app_id',label:'GitHub App ID (optional)'},
   {key:'github_installation_id',label:'Installation ID (optional)'},
   {key:'github_private_key_path',label:'Private-key file path (optional)'}],secrets:[{key:'github_token',label:'Personal access token'}]},
  {id:'jira',title:'Jira',description:'Jira API • Story creation • Defect investigation',symbol:'◇',fields:[
   {key:'jira_base_url',label:'Jira URL',placeholder:'https://jira.example.com'},
   {key:'jira_email',label:'Account email (Basic auth)'},
   {key:'jira_project_key',label:'Default project key'},
   {key:'jira_auth_type',label:'Authentication',type:'select',options:['basic','bearer']},
   {key:'jira_api_version',label:'API version',type:'select',options:['2','3']}],secrets:[{key:'jira_api_token',label:'API token'}]},
  {id:'sonar',title:'SonarQube',description:'Quality gate checks • Project discovery',symbol:'⬡',fields:[
   {key:'sonar_url',label:'SonarQube URL',placeholder:'https://sonarqube.example.com'},
   {key:'sonar_project_key',label:'Global project key override (optional)'}],secrets:[{key:'sonar_token',label:'Sonar token'}]},
  {id:'copilot',title:'GitHub Copilot',description:'Model preferences • Runtime authorization',symbol:'✳',fields:[
   {key:'copilot_model',label:'Preferred model ID',placeholder:'auto'}],secrets:[{key:'copilot_github_token',label:'Optional Copilot authorized token'}]},
  {id:'confluence',title:'Confluence',description:'Knowledge pages • RAG content ingestion',symbol:'▤',fields:[
   {key:'confluence_url',label:'Confluence base URL',placeholder:'https://company.atlassian.net'},
   {key:'confluence_email',label:'Account email (Basic auth)'},
   {key:'confluence_auth_type',label:'Authentication',type:'select',options:['basic','bearer']}],secrets:[{key:'confluence_api_token',label:'Confluence API token'}]},
  {id:'dynatrace',title:'Dynatrace',description:'Incident evidence • QA investigations',symbol:'◉',fields:[
   {key:'dynatrace_url',label:'Environment API URL',placeholder:'https://myenv.live.dynatrace.com'}],secrets:[{key:'dynatrace_api_token',label:'API token'}]},
  {id:'rag',title:'Embeddings / RAG',description:'Optional approved semantic model endpoint',symbol:'⌁',fields:[
   {key:'rag_embedding_api_url',label:'Embeddings endpoint',placeholder:'https://approved-model.example.com/v1/embeddings'},
   {key:'rag_embedding_model',label:'Embedding model ID'}],secrets:[{key:'rag_embedding_api_key',label:'Model API key'}]}
];

@Component({selector:'app-integration-manager',standalone:true,imports:[CommonModule,FormsModule],
 templateUrl:'./integration-manager.component.html',styleUrl:'./integration-manager.component.scss'})
export class IntegrationManagerComponent implements OnChanges {
  @Input() apiUrl=''; @Input() apiToken=''; @Input() mockMode=false;
  readonly services=serviceDefs;
  selected:Connector='runtime';
  configuration:any={}; publicValues:Record<string,string>={}; pendingSecrets:Record<string,string>={};
  clearSecrets:string[]=[]; testResult:any=null; busy=false; error=''; message='';
  constructor(private http:HttpClient){}
  ngOnChanges(changes:SimpleChanges):void { if(this.apiToken && (changes['apiToken'] || changes['apiUrl'])) void this.refresh(); }
  get current(){return this.services.find(x=>x.id===this.selected)!;}
  get configuredCount(){return this.services.filter(s=>Object.values(this.configuration[s.id]?.secrets_configured || {}).some(Boolean)).length;}
  private headers(){return new HttpHeaders({Authorization:'Bearer '+this.apiToken});}
  private url(path:string){return this.apiUrl.replace(/\/$/,'')+'/api/v1/integrations'+path;}
  private async send(method:'GET'|'PUT'|'POST',path:string,body?:any):Promise<any>{
    const req=this.http.request(method,this.url(path),{headers:this.headers(),body});return firstValueFrom(req);
  }
  private failure(err:any){this.error=err?.error?.detail || err?.message || 'Connection failed';}
  async refresh(){this.error='';try{this.configuration=await this.send('GET','/configuration');this.pick(this.selected);}catch(e){this.failure(e);}}
  pick(id:Connector){this.selected=id;this.testResult=null;this.error='';this.message='';this.pendingSecrets={};this.clearSecrets=[];this.publicValues={...(this.configuration[id]?.values || {})};}
  isConfigured(name:string):boolean{return !!this.configuration[this.selected]?.secrets_configured?.[name] && !this.clearSecrets.includes(name);}
  markClear(name:string){if(!this.clearSecrets.includes(name))this.clearSecrets.push(name);this.pendingSecrets[name]='';}
  async save(){this.busy=true;this.error='';this.message='';this.testResult=null;
    try{
      const activateLive=this.selected==='runtime' && this.publicValues['mock_mode']==='false';
      if (activateLive && !window.confirm('Activate LIVE mode? Future approved workflow actions can contact and modify real enterprise systems.')) return;
      await this.send('PUT','/configuration/'+this.selected,{values:this.publicValues,secrets:this.pendingSecrets,clear_secrets:this.clearSecrets,confirm_live:activateLive});
      this.configuration=await this.send('GET','/configuration');this.pick(this.selected);
      this.message='Saved on the backend. Stored credentials are never returned to the browser.';
    }catch(e){this.failure(e);}finally{this.busy=false;}
  }
  async test(){this.busy=true;this.error='';this.testResult=null;
    try{this.testResult=await this.send('POST','/'+this.selected+'/test',{});}
    catch(e){this.failure(e);}finally{this.busy=false;}
  }
}
