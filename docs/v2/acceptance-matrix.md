# AI DLC 2.0 — requirement-by-requirement acceptance matrix

**Legend:** IMPLEMENTED = code and focused offline validation present; PARTIAL = useful behavior exists but a requested advanced capability remains incomplete; UNVERIFIED = code present but cannot execute against target environment here.

| Requirement | Status | Evidence / limitation |
|---|---|---|
| Upgrade original codebase, preserve existing development workflow | IMPLEMENTED / UNVERIFIED | Original Angular, FastAPI, LangGraph, Copilot, GitHub, Jira, Sonar code retained; original live workflows unverified |
| Login and all 4 modules visible, no RBAC | IMPLEMENTED | One local bearer token; Architecture, Developer, QA, Ask Rogers visible; no enterprise identity |
| UI-driven tokens/URLs for GitHub, Jira, Sonar, Copilot, Confluence, Dynatrace, RAG | IMPLEMENTED / UNVERIFIED | Save/edit/clear/test APIs + Angular integration manager; remote authentication not tested |
| Secret storage no code edits | IMPLEMENTED | System keyring where supported, encrypted local development vault fallback; bootstrap token generated once |
| Beautiful UI, themes and floating windows | PARTIAL / UNVERIFIED | 5 draggable/resizable/movable Developer windows, dock/stack modes, local layout persistence; full visual QA and complete IDE docking unavailable |
| Mermaid presentation | PARTIAL | Local SVG/PNG renderer supports documented flowcharts and sequence diagrams; not the full Mermaid language/runtime |
| Transcript/doc intake | IMPLEMENTED | DOC/PDF/DOCX/plain text parse; audio transcription not part of tested V2 |
| Jira candidate generation + approval | IMPLEMENTED / UNVERIFIED | Rules + optional structured read-only Copilot; approved publishing real Jira untested |
| HLD/DDD preview and downloads | IMPLEMENTED / PARTIAL | DOCX/PDF with generated text and local diagrams; legacy DDD style reused; exact original formatting not guaranteed |
| Excel/CSV story export | IMPLEMENTED | Actual XLSX/CSV files in offline tests |
| New and existing branch selection | IMPLEMENTED / UNVERIFIED | Backend branch checks and branch selection; actual corporate repo test required |
| Multi-repository feature orchestration | PARTIAL | Parent + child runs, separate approvals, aggregate status; no multi-service transaction coordinator |
| CI/Sonar 15s polling, Sonar optional | IMPLEMENTED / UNVERIFIED | Original tests for CI/Sonar passed; actual runners/corporate project access not validated |
| QA actual Jira defect + Dynatrace opt-in | IMPLEMENTED / UNVERIFIED | Source evidence and repo access checks; corporate telemetry access unverified |
| QA suggestions then optional authorized fix | IMPLEMENTED / PARTIAL | Read-only suggestions and Developer workflow handoff; human must approve; automatic root-cause proof not possible |
| RAG separate source indexing and source links | IMPLEMENTED / PARTIAL | Local index, GitHub/Confluence opt-in jobs, external index sync not tested, optional read-only service |
| RAG caching, selective incremental indexing, hybrid retrieval | IMPLEMENTED / PARTIAL | Content hashes, BM25, optional approved dense embeddings/RRF, local result cache; no trained reranker |
| AST-aware code chunking | PARTIAL | Real Python AST; Java/TS require structural fallback or future optional grammar parsers |
| RAG user ACL synchronization | PARTIAL | Single-user authorized source ingestion; no company-wide per-user ACL synchronization in V2 |
| Grounded Ask Rogers answers | IMPLEMENTED / UNVERIFIED | Evidence-only demo, optional read-only live Copilot generation with citation list; Copilot SDK unavailable for live validation |
| Live tokens and marked estimates | IMPLEMENTED / UNVERIFIED | Existing telemetry with N/A gaps and separate estimate controls; real model totals require Copilot provider |
| Stop/start stages, unified record center | PARTIAL | Human-reviewed stage ledger and collated records; stages not automatically chained end-to-end |
| File persistence without deployed database | IMPLEMENTED | Local JSON, existing local SQLite; no external DB server/cloud |
| Enterprise deployment and scalability | INTENTIONALLY OUT OF V2 | Design seams present; production SSO, queue, hosting and distributed state remain V3 |
| Complete Angular production build/browser testing | UNVERIFIED | Offline npm install failed due to missing cached `zone.js` |
| Corporate connector end-to-end tests | UNVERIFIED | Requires approved credentials, remote systems and network |

**Bottom line:** This ZIP is a substantially more complete upgrade, **not a claim of perfect, production-ready A–Z completion**. Items marked PARTIAL/UNVERIFIED are still acceptance blockers for a fully certified release.
