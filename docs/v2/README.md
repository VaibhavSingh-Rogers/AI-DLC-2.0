# AI DLC 2.0 — rebuilt upgrade of the original project

**Release type:** Local single-user integration candidate. This is real application source code, not a UI-only demo. **Not certified production-ready.**

AI DLC 2.0 retains the uploaded `AI-DLC-feature-vaibhav.zip` application's FastAPI, LangGraph/Copilot, Jira, GitHub, and CI/Sonar functionality. The new Angular command center, local architecture artifacts, QA investigation, knowledge search, workflow catalog and integration manager extend that existing system.

## First run on Windows — enterprise credentials configured in the UI

1. Unzip the release into a writable project folder; do not run it directly inside the ZIP.
2. Open PowerShell in the project root and run `./start-backend.ps1` (or ` .\start-backend.ps1`). On first launch, it generates `.env` with a **random local API login token** and prints the token in the terminal. Copy this token privately. No manual editing of GitHub/Jira/Sonar environment variables is necessary.
3. Start a separate PowerShell terminal and run `.\start-frontend.ps1`. Open `http://localhost:4200` (the Angular dev server) and log in using the local API token.
4. Go to **Settings → Integrations**. Select GitHub, Jira, SonarQube, Copilot, Confluence, Dynatrace or RAG and enter the approved URLs and credentials. Use **Save configuration**, then **Test connection**. Password/token values are masked and never returned in the configuration API.
5. Execution begins in **Demo** mode. Switch **Settings → Execution mode** to `false` only when ready to contact live corporate systems. Confirm the prompt and reload the UI. Live operations still require explicit human approvals.
6. Test Architecture upload/approval and exports, then the Developer workflow in a disposable permitted repository. Use separate modules or stage plans as needed.

If Citrix runs the backend while a browser runs outside it, `localhost` does not refer to the same machine; use approved host/network configuration. Python/Angular dependencies require approved package access. Do not bypass corporate controls.

### Alternate bash startup

```bash
./start-backend.sh
# second shell
./start-frontend.sh
```

### Optional separate read-only knowledge service

After backend dependencies and local API token have been initialized:

```bash
python -m uvicorn app.v2.knowledge_standalone:app --host 127.0.0.1 --port 8002
```

Its bearer-authenticated endpoints are `/api/v1/knowledge/search`, `/api/v1/knowledge/answer`, and `/api/v1/knowledge/stats`. This is an **independently runnable read-only query service**. The main FastAPI gateway remains the single authoritative writer for the file-backed knowledge index. The Angular UI currently calls the gateway, not this optional service.

## What the rebuild adds

| Area | Included features | Important caveat |
|---|---|---|
| UI | New four-module overview and navigation; themes, configurable windows, history, usage, settings | Angular build and interactive browser testing still required on target machine |
| UI credentials | GitHub/Jira/Sonar/Dynatrace/Confluence/Copilot/RAG settings, masked secret entry, update, clear, live authentication checks | Local single-user secret vault; not company-scale SSO or shared enterprise vault |
| Architecture | Upload transcript/docs, source-grounded requirement candidates, optional Copilot structured drafts, editable sections, human approval | Actual AI generation requires authenticated Copilot and live mode; blank or unsupported design is not fabricated |
| HLD/DDD | Actual DOCX/PDF, approval gate, diagrams, Excel/CSV stories and traceability | DDD uses styles/section structure from the supplied legacy template; **not pixel-exact** |
| Developer | Existing approval-gated Copilot and repo workflow retained, new or existing branch, multi-repo child runs | Corporate SDK, tests, repo permissions and CI must be checked in target environment |
| QA | Actual Jira issue retrieval, opt-in Dynatrace incident evidence, authorized repository checks, Copilot suggestions, opt-in developer handoff | Evidence-backed hypotheses are not automatically verified root causes |
| Ask Rogers | Local BM25 search, indexed source links, content hashes, caching, opt-in GitHub/Confluence sync jobs, source-grounded optional AI answer | Demo mode returns **evidence only**, not fabricated Copilot answers; full enterprise permission sync absent |
| RAG | Incremental upsert, Python AST-aware code extraction, approved optional embedding endpoint, dense/lexical fusion | Java/TS use structural fallback; no trained reranker or enterprise-scale vector DB yet |
| Workflow center | Architecture/Developer/QA/indexing/multi-repo records; human-approved stage plans with artifact/run checks | Stage plans are an evidence-checked ledger, not a full distributed transaction coordinator |
| Token usage | Actual provider-reported metrics when available; separately labeled configurable estimates | Exact quota values are shown only if SDK/provider exposes them |
| CI & Sonar | Existing per-commit checks, live polling, Sonar `auto`/`required`/`off` modes | Sonar remains genuinely optional; real CI statuses depend on upstream checks |
| Local storage | Local JSON artifacts, optional browser layout persistence, embedded original SQLite checkpoint database | No **external** DB server required; **not literally zero database files** |

### Critical boundaries

- No hardcoded enterprise passwords and no credentials embedded in frontend source.
- Backend uses Windows/system keyring when possible, otherwise a Fernet-encrypted **local-development** vault in `data/v2/settings`, protected by local file permissions where supported. Key and encrypted file live on the same machine; that **does not equal enterprise-grade secret management**.
- The single local API token only provides **local single-user authentication**, not role authorization or enterprise identity. All four modules are visible as requested. Remote system permission boundaries remain in force.
- No automatic Git writes, Jira publishing or PR creation without configured approvals and rights.
- The existing developer workflow's SQLite stores are preserved because deleting them would break safe checkpoint/review behavior. This release doesn't require installing PostgreSQL, Redis, Azure or any separate database server.
- Company documents/source must only be indexed or sent to AI endpoints authorized by your organization.
- RAG answers are not proof of correctness: source links and human review are required.
- Local file-backed writes assume **one authoritative writer**; don't run multiple stateful backend instances pointed at one storage folder.

## Developer validation

Verified here (without any company credentials):

```bash
python -m compileall -q app
python -m pytest -q tests/test_v2_local.py tests/test_v2_rebuild.py \
    tests/test_sonar.py tests/test_hybrid_ci.py tests/test_rebuild_unit.py
# Result: 32 passed
```

The full `pytest` suite was **not** runnable: test collection requires the uninstalled `copilot` SDK. The full Angular build was **not** runnable because the Node/npm package registry and required package cache were unavailable in this environment. TypeScript was checked syntactically, not type-checked through the Angular compiler. Corporate end-to-end and security testing are still outstanding.

When dependencies are available:

```powershell
cd frontend
npm ci
npm run build
npm test
```

Run the original project integration tests and manual UI workflows with **disposable authorized corporate projects** before live use.

## Modularity and Version 3

The source is split into `frontend/` Angular, `app/v2/` integration settings/RAG/agents/format/export/workflow modules, and original `app/` Developer LangGraph/Copilot/CI adapters. The knowledge query side can also run independently on port 8002. For 3.0, replace the storage adapter, background worker queue, local identity and token vault with multi-user SSO, PostgreSQL/shared checkpoints, dedicated queue workers, managed search/index and enterprise secrets—without changing the Angular public API contracts unnecessarily.

See [acceptance-matrix.md](acceptance-matrix.md) and [architecture.mmd](architecture.mmd).
