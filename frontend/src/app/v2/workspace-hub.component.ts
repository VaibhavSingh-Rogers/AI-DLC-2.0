import { CommonModule } from '@angular/common';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { Component, EventEmitter, Input, OnChanges, Output, SimpleChanges } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { firstValueFrom } from 'rxjs';
import { MarkdownPipe } from '../markdown.pipe';
import { IntegrationManagerComponent } from './integration-manager.component';

export type WorkspaceModule = 'overview' | 'architecture' | 'developer' | 'qa' | 'knowledge' | 'workflows' | 'usage' | 'settings';

@Component({
  selector: 'app-workspace-hub', standalone: true,
  imports: [CommonModule, FormsModule, MarkdownPipe, IntegrationManagerComponent],
  templateUrl: './workspace-hub.component.html',
  styleUrl: './workspace-hub.component.scss'
})
export class WorkspaceHubComponent implements OnChanges {
  @Input() module: WorkspaceModule = 'overview';
  @Input() apiUrl = '';
  @Input() apiToken = '';
  @Input() mockMode = false;
  @Input() recentRuns: any[] = [];
  @Input() usage: any = null;
  @Output() navigate = new EventEmitter<WorkspaceModule>();
  @Output() refreshRuns = new EventEmitter<void>();
  @Output() openDeveloperRun = new EventEmitter<string>();
  @Output() openDeveloperFix = new EventEmitter<{issueKey:string; summary:string; repository:string}>();

  readonly sections = ['Assumptions','Constraints','Overview','Messaging / Interface','Sequence Diagram','Solution','Request Validation','API Logic','Error Handling'];
  readonly stages = [
    { label:'Architecture', sub:'Requirements → HLD / DDD', icon:'◇', to:'architecture' as WorkspaceModule, hue:'violet', count:'01' },
    { label:'Developer', sub:'Copilot → Code → CI', icon:'⌘', to:'developer' as WorkspaceModule, hue:'blue', count:'02' },
    { label:'Quality Assurance', sub:'Defects → Evidence → Fix', icon:'◎', to:'qa' as WorkspaceModule, hue:'amber', count:'03' },
    { label:'Ask Rogers', sub:'Search enterprise knowledge', icon:'✳', to:'knowledge' as WorkspaceModule, hue:'mint', count:'04' }
  ];
  connectedServices: any[] = [];
  knowledgeStats: any = null;
  loading = false;
  error = '';
  notice = '';
  sourceTitle = '';
  sourceText = '';
  uploadName = '';
  uploadBase64: string | null = null;
  uploadBusy = false;
  drafts: any[] = [];
  workflowRecords: any[] = []; plans:any[]=[];
  planTitle=''; planStart='architecture'; planEnd='qa'; planEvidence=''; planReviewer=''; planComment=''; selectedPlan:any=null;
  draft: any = null;
  designSection = 'Overview';
  reviewer = localStorage.getItem('ai-dlc-v2-reviewer') || '';
  reviewNote = '';
  publishProjectKey = '';
  publishedStories: any[] = [];
  aiSuggestion = '';
  searchQuery = '';
  searchResult: any = null;
  answerResult: any = null;
  answerWithCopilot = true;
  syncRepo = ''; syncBranch = 'main'; syncSpace = ''; syncLimit = 25; syncJobs: any[] = [];
  diagramPreview = '';
  selectedTemplate = 'DDD';
  qaRepositories = ''; 
  indexTitle = '';
  indexContent = '';
  indexSource = '';
  indexConfirm = false;
  jiraIndexKey = '';
  defectKey = '';
  defectContext = '';
  dynatraceProblem = '';
  checkDynatrace = false;
  investigation: any = null;
  qaSuggestion = '';
  settingsTab: 'connections'|'appearance'|'usage' = 'connections';
  themePreference = localStorage.getItem('ai-dlc-theme') || 'light';
  tokenEstimate = localStorage.getItem('ai-dlc-estimate-optin') === 'true';
  estimatePrefs:any={enabled:false,warning_input_tokens:50000,assumed_output_tokens:1500,input_price_per_million:null,output_price_per_million:null,currency:'USD'};
  testInputCharacters=6000; estimateResult:any=null;
  selectedModel = 'auto';
  activeArchitectureTab: 'requirements'|'design'|'preview' = 'requirements';
  activeKnowledgeTab: 'search'|'index' = 'search';

  constructor(private http: HttpClient) {}

  ngOnChanges(changes: SimpleChanges): void {
    if (this.apiToken && (changes['module'] || changes['apiToken'])) {
      void this.loadModule();
    }
  }

  get title(): string { return ({overview:'Command center',architecture:'Architecture studio',developer:'Developer workspace',qa:'Quality intelligence',knowledge:'Ask Rogers',workflows:'Workflow history',usage:'Copilot telemetry',settings:'Preferences & integrations'} as any)[this.module] || 'AI DLC'; }
  get subtitle(): string { return ({overview:'One workspace, every stage of delivery.',architecture:'Turn source requirements into reviewable design artifacts.',qa:'Investigate first. Fix only when authorized.',knowledge:'Search trusted source evidence across your authorized knowledge.',workflows:'Every decision, approval and execution in one place.',usage:'Actual metered usage, never invented numbers.',settings:'Configure your local engineering environment.'} as any)[this.module] || ''; }

  private url(path: string): string { return `${this.apiUrl.replace(/\/$/,'')}${path}`; }
  private headers(): HttpHeaders { return new HttpHeaders({Authorization:`Bearer ${this.apiToken}`}); }
  private async get(path: string): Promise<any> { return firstValueFrom(this.http.get(this.url(path), {headers:this.headers()})); }
  private async post(path: string, body: any): Promise<any> { return firstValueFrom(this.http.post(this.url(path), body, {headers:this.headers()})); }
  private async put(path: string, body: any): Promise<any> { return firstValueFrom(this.http.put(this.url(path), body, {headers:this.headers()})); }
  private problem(error: any): void { this.error = error?.error?.detail || error?.message || 'Request failed; check backend logs and connection.'; }
  private async action(cb: () => Promise<void>): Promise<void> {
    this.error=''; this.notice=''; this.loading=true;
    try { await cb(); } catch (err) { this.problem(err); } finally { this.loading=false; }
  }

  async loadModule(): Promise<void> {
    if (!this.apiToken) return;
    try {
      if (this.module==='settings') this.estimatePrefs=await this.get('/api/v1/copilot/estimate-settings');
      if (['overview','settings'].includes(this.module)) {
        const data = await this.get('/api/v1/integrations/status');
        this.connectedServices = data.connectors || [];
      }
      if (['overview','knowledge'].includes(this.module)) this.knowledgeStats = await this.get('/api/v1/knowledge/stats');
      if (this.module==='knowledge') await this.refreshIndexJobs();
      if (['overview','workflows'].includes(this.module)) {
        this.workflowRecords=(await this.get('/api/v1/workflows/summary')).records || [];
        this.plans=(await this.get('/api/v1/workflows/plans')).plans || [];
      }
      if (this.module === 'architecture') this.drafts = (await this.get('/api/v1/architecture/drafts')).drafts || [];
    } catch (err) { this.problem(err); }
  }

  async handleDocument(event: Event): Promise<void> {
    const file = (event.target as HTMLInputElement)?.files?.[0];
    if (!file) return;
    if (file.size > 8 * 1024 * 1024) { this.error = 'Maximum upload size is 8 MB.'; return; }
    this.uploadName = file.name;
    this.uploadBusy = true;
    try {
      const raw = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || '').split(',')[1] || '');
        reader.onerror = () => reject(new Error('Could not read selected document'));
        reader.readAsDataURL(file);
      });
      this.uploadBase64 = raw;
      if (!this.sourceTitle) this.sourceTitle = file.name.replace(/\.[^.]+$/, '');
    } catch (err) { this.problem(err); } finally { this.uploadBusy = false; }
  }

  createDraft(): Promise<void> {
    return this.action(async () => {
      this.draft = await this.post('/api/v1/architecture/drafts', {
        title:this.sourceTitle || 'New architecture', source_text:this.sourceText,
        filename:this.uploadName, content_base64:this.uploadBase64 });
      this.diagramPreview='';
      this.activeArchitectureTab='requirements';
      this.notice='Source material extracted. Review each requirement and complete the design before approval.';
      await this.loadModule();
    });
  }

  openDraft(draft: any): void { this.diagramPreview=''; this.draft = JSON.parse(JSON.stringify(draft)); this.activeArchitectureTab='requirements'; this.aiSuggestion=''; }

  saveDraft(): Promise<void> {
    return this.action(async () => {
      if (!this.draft) return;
      this.diagramPreview='';
      this.draft = await this.put(`/api/v1/architecture/drafts/${this.draft.id}`, {
        title:this.draft.title, requirements:this.draft.requirements, design:this.draft.design});
      this.notice='Edits saved to local project storage.';
    });
  }

  approveDraft(approved: boolean): Promise<void> {
    return this.action(async () => {
      if (!this.draft || this.draft.status !== 'draft') return;
      if (!this.reviewer.trim()) { this.error='Enter the human reviewer name before making a decision.'; return; }
      localStorage.setItem('ai-dlc-v2-reviewer', this.reviewer.trim());
      // Never approve stale data: save the exact current editor state first.
      this.draft = await this.put(`/api/v1/architecture/drafts/${this.draft.id}`, {
        title:this.draft.title, requirements:this.draft.requirements, design:this.draft.design });
      this.draft = await this.post(`/api/v1/architecture/drafts/${this.draft.id}/approval`, {
        reviewer:this.reviewer.trim(), comment:this.reviewNote, approved });
      this.notice=approved?'Design approved. Document downloads are now available.':'Draft rejected and preserved in history.';
    });
  }

  publishJiraStories(): Promise<void> {
    return this.action(async () => {
      if (!this.draft || this.draft.status !== 'approved') return;
      const key=this.publishProjectKey.trim().toUpperCase();
      if (!/^[A-Z][A-Z0-9_]{1,15}$/.test(key)) { this.error='Enter a valid Jira project key.'; return; }
      if (!window.confirm(`Publish ${this.draft.requirements?.length || 0} approved Jira story candidates to ${key}? ${this.mockMode ? 'DEMO mode will not create real issues.' : 'This will create REAL Jira issues.'}`)) return;
      const result=await this.post(`/api/v1/architecture/drafts/${this.draft.id}/publish-jira`, {
        project_key:key, publisher:this.reviewer.trim() || this.draft.approved_by, confirm:true
      });
      this.publishedStories=result.results || [];
      this.draft=await this.get(`/api/v1/architecture/drafts/${this.draft.id}`);
      this.notice=`${result.mode}: ${this.publishedStories.filter(x=>x.status==='created').length} story records created. Check recorded results for failures.`;
    });
  }

  generateSuggestion(): Promise<void> {
    return this.action(async () => {
      const response = await this.post(`/api/v1/architecture/drafts/${this.draft.id}/copilot-suggestion`, {model:this.selectedModel});
      this.aiSuggestion=response.suggestion;
      this.notice='Copilot suggestion received. Review and copy evidence-backed details into the design sections.';
    });
  }

  openPlan(id:string):void{this.selectedPlan=this.plans.find(p=>p.id===id) || null;}

  createStagePlan(): Promise<void> {
    return this.action(async()=>{
      const plan=await this.post('/api/v1/workflows/plans',{title:this.planTitle,start_stage:this.planStart,end_stage:this.planEnd});
      this.selectedPlan=plan;
      this.notice='Workflow plan created. Every stage needs real evidence and explicit human review before advancing.';
      await this.loadModule();
    });
  }
  decideStage(approved:boolean): Promise<void> {
    return this.action(async()=>{
      if(!this.selectedPlan)return;
      this.selectedPlan=await this.post(`/api/v1/workflows/plans/${this.selectedPlan.id}/decision`,{
        approved,reviewer:this.planReviewer,evidence_id:this.planEvidence,comment:this.planComment
      });
      this.notice='Human decision saved to the stage audit record.';
      await this.loadModule();
    });
  }

  generateStructured(): Promise<void> {
    return this.action(async()=>{
      if (!this.draft || this.draft.status!=='draft') return;
      if (!window.confirm('Generate editable story and design drafts using live Copilot? Source text may be sent to the approved Copilot provider.')) return;
      this.draft=await this.post(`/api/v1/architecture/drafts/${this.draft.id}/generate-structured`,{model:this.selectedModel});
      this.activeArchitectureTab='design';
      this.notice='Structured design generated as an UNAPPROVED draft. Check source evidence and assumptions before approving.';
    });
  }

  renderDiagram(): Promise<void> {
    return this.action(async()=>{
      if (!this.draft) return;
      const uri=`/api/v1/architecture/drafts/${this.draft.id}/diagram/png`;
      const blob=await firstValueFrom(this.http.get(this.url(uri),{headers:this.headers(),responseType:'blob'}));
      if (this.diagramPreview) URL.revokeObjectURL(this.diagramPreview);
      this.diagramPreview=URL.createObjectURL(blob);
    });
  }
  downloadDiagram(format:'png'|'svg'): Promise<void> {
    return this.action(async()=>{
      if(!this.draft)return;
      const blob=await firstValueFrom(this.http.get(this.url(`/api/v1/architecture/drafts/${this.draft.id}/diagram/${format}`),{headers:this.headers(),responseType:'blob'}));
      const uri=URL.createObjectURL(blob);const a=document.createElement('a');a.href=uri;a.download=`${this.draft.title.replace(/[^a-z0-9_-]+/gi,'-')}-diagram.${format}`;a.click();
      window.setTimeout(()=>URL.revokeObjectURL(uri),3000);
    });
  }
  syncEnterprise(kind:'github'|'confluence'): Promise<void> {
    return this.action(async()=>{
      if (!this.indexConfirm) {this.error='Confirm you are authorized to index this content first.';return;}
      const body=kind==='github'?{repository:this.syncRepo.trim(),branch:this.syncBranch.trim(),max_files:this.syncLimit,acknowledge_authorized:true}:{space:this.syncSpace.trim(),max_pages:this.syncLimit,acknowledge_authorized:true};
      const result=await this.post(`/api/v1/knowledge/sync/${kind}`,body);
      this.notice=`${kind}: indexing job queued (${result.job_id}). Refresh the jobs panel to inspect results.`;
      await this.refreshIndexJobs();
    });
  }
  async refreshIndexJobs():Promise<void>{try{this.syncJobs=(await this.get('/api/v1/knowledge/jobs')).jobs||[];this.knowledgeStats=await this.get('/api/v1/knowledge/stats');}catch(e){this.problem(e);}}

  download(type: 'DDD'|'HLD'|'REQUIREMENTS'|'STORIES', extension: 'pdf'|'docx'|'csv'|'xlsx'|'json'): Promise<void> {
    return this.action(async () => {
      if (!this.draft || this.draft.status !== 'approved') return;
      const path=`/api/v1/architecture/drafts/${this.draft.id}/export/${type}/${extension}`;
      const blob = await firstValueFrom(this.http.get(this.url(path), {headers:this.headers(),responseType:'blob'}));
      const address=URL.createObjectURL(blob);
      const link=document.createElement('a'); link.href=address;
      link.download=`${this.draft.title.replace(/[^a-z0-9_-]+/gi,'-')}-${type.toLowerCase()}.${extension}`;
      link.click();
      window.setTimeout(()=>URL.revokeObjectURL(address),3000);
    });
  }

  search(): Promise<void> { return this.action(async()=>{
    this.answerResult=await this.post('/api/v1/knowledge/answer',{query:this.searchQuery,top_k:8,use_copilot:this.answerWithCopilot,model:this.selectedModel});
    this.searchResult={results:this.answerResult.citations||[],mode:this.answerResult.retrieval_mode || this.answerResult.mode};
  }); }

  index(): Promise<void> { return this.action(async()=>{
    const result=await this.post('/api/v1/knowledge/documents',{
      source:this.indexSource || this.indexTitle,title:this.indexTitle,content:this.indexContent,
      kind:'document',acknowledge_authorized:this.indexConfirm});
    this.notice=`${result.status}: ${result.chunks} searchable chunks.`;
    this.knowledgeStats=await this.get('/api/v1/knowledge/stats');
  }); }

  indexJira(): Promise<void> { return this.action(async()=>{
    const result=await this.post(`/api/v1/knowledge/from-jira/${encodeURIComponent(this.jiraIndexKey.trim())}`,{});
    this.notice=`Jira ${this.jiraIndexKey}: ${result.status} (${result.mode}).`;
    this.knowledgeStats=await this.get('/api/v1/knowledge/stats');
  }); }

  investigate(): Promise<void> { return this.action(async()=>{
    this.investigation=await this.post('/api/v1/qa/investigations',{
      issue_key:this.defectKey.trim(),additional_context:this.defectContext,
      dynatrace_problem_id:this.dynatraceProblem,check_dynatrace:this.checkDynatrace,
      repositories:this.qaRepositories.split(/[,\s]+/).map(x=>x.trim()).filter(Boolean) });
    this.qaSuggestion='';
    this.notice='Evidence collected. No code changes have been made.';
  }); }

  generateQASuggestion(): Promise<void> { return this.action(async()=>{
    const response=await this.post(`/api/v1/qa/investigations/${this.investigation.id}/copilot-suggestion`,{model:this.selectedModel});
    this.qaSuggestion=response.suggestion;
  }); }

  setTheme(value: string): void {
    this.themePreference=value;
    localStorage.setItem('ai-dlc-theme',value);
    document.documentElement.setAttribute('data-ai-dlc-theme',value);
  }

  setEstimate(value: boolean): void { this.tokenEstimate=value; this.estimatePrefs.enabled=value; localStorage.setItem('ai-dlc-estimate-optin',String(value)); }
  saveEstimatePrefs():Promise<void>{return this.action(async()=>{
    this.estimatePrefs=await this.put('/api/v1/copilot/estimate-settings',this.estimatePrefs);
    this.notice='Token estimate preferences saved locally. All computed values are clearly labeled estimates.';
  });}
  runEstimate():Promise<void>{return this.action(async()=>{
    this.estimateResult=await this.post('/api/v1/copilot/estimate',{
      input_characters:this.testInputCharacters,model:this.selectedModel,
      output_tokens:this.estimatePrefs.assumed_output_tokens
    });
  });}


  get usageTotals(): any { return this.usage?.workflow_totals || null; }
  get usageQuota(): any { return this.usage?.quota?.premium_interactions || null; }
  get integrationsConnected(): number { return this.connectedServices.filter(x=>x.status==='CONFIGURED').length; }
  get estimatedTokensPerRequest(): string { return this.tokenEstimate ? 'Estimates must be entered from measured runs; no synthetic prediction configured.' : 'Disabled — real usage only'; }
}
