# DocAgent — a document assistant run by a team of agents

**Nuit de l'Info 2026 · Quicky Prime challenge** · Team *The Code Avengers_216*

DocAgent is the **ch2 · Doc Agent** challenge of the Open Space museum. It is a chat interface that looks like the museum: one input bar, one **+** button for documents, and the answers. Upload PDF, DOCX, TXT or Markdown files and ask in plain language. Seven specialised agents then analyse, correct, verify, research and write. You watch each step live, and **no change is applied to a document until you approve it**.

- **Seven real agents** each have their own role, prompt and output schema: Orchestrator, Document Analysis, Writing & Correction, Consistency & Verification, Knowledge & Research, Report Generation, Final Review. Each step's status comes from the backend over server-sent events, and the UI shows only what the backend reports.
- **Human in the loop.**
  - Spelling corrections, rewrites, factual fixes and generated report sections arrive as a *change set*.
  - You accept, reject or edit each change, or accept or reject them all.
  - Applying creates a new version. Version 1, the original, can always be restored.
  - When the Writing agent proposes a better version of your request, you can accept, reject or edit it. Both versions are kept.
- **Traceable sources.** Every block is labelled by provenance: *document*, *knowledge base*, *AI-generated* or *deterministic*. Knowledge-base claims carry `[K:EVT-…]` citations with their source link.
- **Knowledge base 2006–2046.** It holds 338 hand-curated records, and each one states what it is:
  - documented fact, scheduled, announced, official forecast, projection scenario or hypothetical;
  - documented facts stop at 2026-06-30, and the loader rejects any "fact" dated after that;
  - 2027–2046 is limited to the other statuses.
- **Honest demo mode.** Without an API key, every agent falls back to clearly labelled deterministic rules and heuristics. The UI shows *Demo mode — no LLM contacted* everywhere, and nothing pretends a model answered.
- **Privacy by design.**
  - Original files are deleted after text extraction.
  - Documents are purged after `DOCUMENT_RETENTION_HOURS`.
  - API keys stay on the server and are redacted from logs.
  - Documents are treated as untrusted data, guarding against prompt injection.
  - No third-party fonts or CDNs are used.

![Agents](https://img.shields.io/badge/agents-7-1c2b4a) ![Tests](https://img.shields.io/badge/backend%20tests-50-2f7d55) ![KB](https://img.shields.io/badge/knowledge%20base-338%20records-b4532a)

---

## Quick start

### Option A — Docker (one image: API + interface)

```bash
cp backend/.env.example backend/.env     # optional: add GROQ_API_KEY + GROQ_MODEL, otherwise demo mode
docker compose up --build
# open http://localhost:8000
```

### Option B — local development

Requirements: **Python 3.11+** and **Node 20.19+ or 22+**.

```bash
# backend (terminal 1)
cd backend
python -m venv .venv
.venv/Scripts/activate            # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
cp .env.example .env              # optional
uvicorn app.main:app --reload --port 8000

# frontend (terminal 2, repo root)
npm install
npm run dev                       # http://localhost:5173  (/api is proxied to :8000)
```

To serve the built interface from FastAPI instead, run `npm run build`, then copy `dist/` to `backend/static/`.

### Tests

```bash
cd backend && python -m pytest tests -q          # 50 tests, demo mode, no network needed
npm run build                                    # type-check + production build of the interface
```

## Connecting a real LLM (Groq)

See **[docs/GROQ_SETUP.md](docs/GROQ_SETUP.md)**. In short:
1. Create a key at console.groq.com.
2. Put `GROQ_API_KEY` and `GROQ_MODEL` in `backend/.env`.
3. Restart the server.
4. Open **Settings**, then click **Test connection** and **List models**.

Any other OpenAI-compatible server (OpenAI, Ollama, LM Studio, vLLM) works with `LLM_PROVIDER=openai_compatible`.

## Demo scenarios

The **Scénarios de démo** page (in the sidebar) launches the six challenge scenarios. Each one prepares real inputs: a sample document converted to DOCX, PDF or TXT goes through the real upload validation and extraction. The real agents then run on it, and no result is pre-recorded. The script for presenting them is in **[docs/DEMO.md](docs/DEMO.md)**.

| # | Scenario | What it shows |
|---|---|---|
| 1 | Prompt correction | Original vs. suggestion as a word diff; Accept / Reject / Edit; both versions stored |
| 2 | Document analysis (DOCX) | Structure, extractive summary, key information, dates/figures, incomplete sections |
| 3 | Contradictions (PDF) | Conflicting dates/figures with quotes, a KB-contradicted year with a sourced fix, unsupported claims, injection warning |
| 4 | Knowledge enrichment | Tunisia 2010–2020 events with dates, sources and fact/forecast status |
| 5 | Report generation | Brief → research → verification → writing → final review; sections arrive as proposals |
| 6 | Human review (TXT) | Tracked changes, accept some / reject others, apply as v2, export DOCX/PDF/MD/TXT |

## Feature status

| Area | Status | Notes |
|---|---|---|
| Seven agents, orchestration, live SSE statuses, run history | ✅ Implemented | Statuses persisted in `agent_steps`; the monitor replays past runs |
| Upload PDF / DOCX / TXT / MD, paste text | ✅ Implemented | Extension + magic-byte checks, size/page limits, DOCX zip-bomb guard |
| Structure, entities (dates, amounts, %, figures, names) | ✅ Implemented | FR/EN, deterministic in every mode |
| Hybrid retrieval (BM25 + local embeddings, RRF) | ✅ Implemented | Embedding model downloaded once (~80 MB, baked into the Docker image); BM25-only fallback |
| Consistency checks | ✅ Implemented | Conflicting values, reversed ranges, % > 100, KB cross-check, absolute claims; LLM quotes must exist verbatim |
| Prompt correction with Accept / Reject / Edit | ✅ Implemented | LLM, or spellchecker + rule table in demo mode |
| Change sets, versioning, restore, conflict detection | ✅ Implemented | Version 1 never modified |
| Report generation with spec + citations + final review | ✅ Implemented | Unknown citations stripped; approved / approved with warnings / needs revision |
| Exports DOCX / PDF / MD / TXT | ✅ Implemented | python-docx, ReportLab |
| Knowledge base 2006–2046 (338 records) + explorer | ✅ Implemented | Loader rules enforced by tests |
| Bilingual interface FR / EN | ✅ Implemented | French by default |
| Open Space visual charter, light/dark, iframe embedding | ✅ Implemented | `?theme=`, `FRAME_ANCESTORS`, `docagent:close` message — see docs/INTEGRATION.md |
| LLM-quality summaries, rewrites, semantic contradictions, report prose | ⚙️ Needs configuration | Requires `GROQ_API_KEY` + `GROQ_MODEL` (or an OpenAI-compatible server) |
| Public deployment of the API | ⚙️ Needs configuration | Deploy the Docker image (Render, Railway, HF Spaces…) and set `API_BASE_URL` for GitHub Pages |
| KB source links | ⚠️ Partly verified | URLs were authored by hand; politics links were HTTP-checked, others are marked `source_cited` |
| Authentication / multi-user isolation | ❌ Not implemented | Single-user prototype: add auth before sharing an instance |
| OCR for scanned PDFs | ❌ Not implemented | Text-layer PDFs only |

## Architecture at a glance

```
React (Vite, Tailwind)  ──REST + SSE──▶  FastAPI
                                           ├─ Orchestrator → plan → runner ─▶ agents (7)
                                           ├─ document processing (PyMuPDF, python-docx) → Markdown + structure + entities
                                           ├─ retrieval: BM25 + Chroma (in-memory, local ONNX embeddings)
                                           ├─ knowledge base (JSON, validated at load)
                                           ├─ change sets & versions (SQLite) · exports
                                           └─ LLM provider layer: Groq SDK · OpenAI-compatible · demo
```

Details: **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** · Privacy and compliance: **[docs/PRIVACY.md](docs/PRIVACY.md)** · Embedding in the Open Space: **[docs/INTEGRATION.md](docs/INTEGRATION.md)**

## Deployment

- **Docker image.** Self-contained: `PORT` is honoured, `/data` is a volume, and the health check is `/api/health`.
- **GitHub Pages.** The existing pipeline still publishes the interface for every environment. Set the repository variable `API_BASE_URL` to the URL of a deployed API, and add the Pages origin to `CORS_ORIGINS` on the server. Without an API URL, the page shows a clear "server unreachable" screen.
- **Team workflow.** Branches, previews and promotion are described in [docs/WORKFLOW.md](docs/WORKFLOW.md), and first-time repository setup in [docs/SETUP.md](docs/SETUP.md).

## Repository layout

```
backend/   FastAPI app (agents, orchestration, llm, document_processing, knowledge, services, api) + tests
frontend/  React interface (pages, components, i18n)
demo/      fictional sample documents used by the scenarios
docs/      setup, Groq, privacy, architecture, demo script, team workflow
```

The companies in `demo/` (Atlas Logistique, Projet Horizon) are fictional.
