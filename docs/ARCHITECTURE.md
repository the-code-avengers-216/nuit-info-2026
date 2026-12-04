# Architecture

```
┌──────────────── React interface (frontend/) ─────────────────┐
│ Dashboard · Workspace (3 panes) · Document editor · Knowledge │
│ Reports · Agents monitor · Settings          FR / EN          │
└───────────────┬───────────────────────────────▲──────────────┘
          REST /api/*                   SSE /api/runs/{id}/events
┌───────────────▼───────────────────────────────┴──────────────┐
│ FastAPI (backend/app)                                         │
│  api/ ─▶ orchestration/runner ─▶ agents/ (7)                  │
│           │  intents → plan → steps (persisted) → events     │
│  document_processing/  extract → Markdown, structure,        │
│                        entities, chunks, injection flags     │
│  services/  rag (BM25 + Chroma/ONNX, RRF) · changes (diff,   │
│             change sets, versions) · export · documents      │
│  knowledge/ JSON records 2006–2046, validated at load        │
│  llm/      LLMProvider: Groq SDK · OpenAI-compatible · mock  │
│  database/ SQLAlchemy + SQLite (WAL)                          │
└──────────────────────────────────────────────────────────────┘
```

## Request lifecycle

1. **Prompt check (optional).** `POST /api/prompt/check` returns the original request, a suggestion and a word diff. The client asks the user to accept, reject or edit. The decision and both texts are stored with the message.
2. `POST /api/conversations/{id}/messages` stores the user message and creates an `AgentRun` (status `processing`). The run executes as a background task.
3. **Orchestrator · classify.** The LLM (with a JSON schema) or FR/EN keyword rules pick an intent: `qa`, `summarize`, `extract`, `contradictions`, `missing_info`, `correct`, `rewrite`, `compare_docs`, `kb_research` or `generate_report`.
4. **Plan.** `orchestration/intents.plan_for` turns the intent into an ordered list of steps, for example contradictions → analysis.analyze, knowledge.retrieve, consistency.verify (or `compare` when there are 2+ documents), then orchestrator.synthesize.
5. **Runner.**
   - Each step is persisted in `agent_steps` with its status (`waiting`, `processing`, `completed`, `needs_review` or `failed`), mode, duration, token usage, summary and warnings.
   - Each step emits SSE events: `run_started`, `plan`, `step_started`, `step_completed` / `step_failed`, `final`.
   - A client that connects late, or after the run has finished, receives a `snapshot` instead.
6. **Orchestrator · synthesize** assembles typed blocks: `text`, `analysis`, `entities`, `issues`, `changesets`, `knowledge`, `passages`, `report` and `warnings`. Each block carries a provenance tag, and the result becomes the assistant message.

The interface only displays statuses received from these events or read from the database, so there is no simulated activity.

## The agents

| Agent | Tasks | With an LLM | Without an LLM (demo mode) |
|---|---|---|---|
| Orchestrator | classify, plan, synthesize | intent classification, written answer citing `[D:]`/`[K:]` | keyword rules, template answer |
| Document Analysis | analyze | summary, key points, document type | section tree, extractive summary, entities, expected-section check |
| Writing & Correction | prompt check, correct, rewrite | corrections and rewrites as span-anchored changes | pyspellchecker FR/EN + common-mistakes rule tables; rewrite → corrections + warning |
| Consistency & Verification | verify, compare, missing | semantic contradictions (quote must exist verbatim) | conflicting values, reversed ranges, % > 100, KB cross-check, absolute claims, missing sections |
| Knowledge & Research | retrieve | — (retrieval is deterministic) | query filters (years, scopes, categories) + hybrid search over KB and document chunks |
| Report Generation | generate | sections written from the brief, documents and KB, with citations | template sections built from retrieved records and document facts |
| Final Review | review | quality pass | required sections, citation resolution, duplicates, uncited figures, labelled projections |

Every issue carries a quote, a reason, a suggestion (or `null` when there is not enough information), a verification status (`verified_kb`, `contradicted_kb`, `unsupported`, `needs_review` or `insufficient_info`) and its evidence.

## Human validation: change sets

- `ChangeSet` belongs to a document and points to the **base version** it was computed on.
- `Change` records a kind (`grammar`, `style`, `factual`, `structure`, `generated`, `missing_info`), the `[start, end)` span in the base text, the original and suggested text, an explanation, sources, a verification status and a status (`pending`, `accepted`, `rejected` or `edited`, with `final_text`).
- `POST /api/changesets/{id}/apply`:
  - refuses while changes are pending;
  - refuses if the document moved on since the base version, or if the original text no longer matches;
  - otherwise applies accepted and edited changes from the end of the text to the start and creates a new `DocumentVersion`.
- Version 1 is the extracted original and is never modified. Restoring a version creates a new version.

## Retrieval

- Documents are chunked by section, about 800 characters with overlap, and indexed in the `docs` namespace. Knowledge-base records are indexed in the `kb` namespace.
- **BM25** (`rank_bm25`, FR/EN stop words and light stemming) is fused with **dense search** (Chroma in-memory, default ONNX all-MiniLM-L6-v2) by reciprocal rank fusion.
- The embedding model loads in a background thread. Until it is ready, or with `RAG_EMBEDDINGS=off` or if loading fails, retrieval is BM25 only, and `/api/health` and Settings say so.

## Knowledge base

- Records are stored in `backend/app/knowledge/data/*.json`, and extra folders can be added with `KB_EXTRA_DIR`.
- The schema is in `knowledge/schema.py`. Fields: id `EVT-YYYY-NNNN`, title (EN and FR), description, category (11 domains), scope, dates and their precision, source name and URL, status and verification.
- The loader rejects:
  - duplicate ids;
  - dates outside 2006–2046;
  - records without a source, unless the status is `hypothetical`;
  - **any `documented_fact` dated after `KB_FACT_CUTOFF` (2026-06-30)**.
- Rejected records are reported in `/api/knowledge/stats`.

## LLM provider layer

The interface is `complete(messages, schema=None, temperature, max_tokens) -> LLMResult(text, data, usage, model, provider, request_id)`.

- `GroqProvider` uses the official `groq` SDK and sends `max_completion_tokens`. `OpenAICompatibleProvider` uses the `openai` SDK with any `base_url`.
- Retries are the provider layer's own; the SDK's retries are disabled:
  - exponential backoff, honouring `retry-after` on 429 and 5xx;
  - no retry on 401, 403, 404 or 400, which map to explicit user-facing errors.
- Structured output uses `json_object` or `json_schema`. The reply is validated with Pydantic, and one repair attempt is made if validation fails.
- `MockProvider` (demo mode) raises `not_configured`. Agents check `ctx.use_llm` and use their deterministic path, labelled `Heuristic` or `Deterministic` in the UI.

## Data model (SQLite)

`conversations` · `messages` (original_text, prompt_decision, blocks, run_id, is_mock) · `documents` · `document_versions` · `changesets` · `changes` · `agent_runs` · `agent_steps` · `reports`

## Main endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health`, `/api/llm/status`, `/api/llm/models` · POST `/api/llm/test` | Status, provider check |
| GET/POST | `/api/conversations`, `/api/conversations/{id}/messages` | Chat and runs |
| POST | `/api/prompt/check` | Prompt correction proposal |
| GET | `/api/runs`, `/api/runs/{id}`, `/api/runs/{id}/events` (SSE) | Agent monitoring |
| POST/GET | `/api/documents`, `/api/documents/text`, `/api/documents/{id}` | Upload, paste, detail |
| GET/POST | `/api/documents/{id}/versions…`, `/restore/{vid}`, `/export?format=` | Versions and exports |
| GET/PATCH/POST | `/api/changesets/{id}`, `/changes/{cid}`, `/bulk`, `/apply`, `/discard` | Human validation |
| GET | `/api/knowledge/events`, `/api/knowledge/stats` | Knowledge base |
| POST/GET | `/api/reports` | Report generation |
| GET/POST | `/api/demo/scenarios`, `/api/demo/scenarios/{id}/load` | Demo inputs |

Interactive documentation is generated by FastAPI at `/docs` while the server runs.
