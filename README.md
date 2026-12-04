# DocAgent — a chatbot with a memory from 2006 to 2046

**Nuit de l'Info 2026 · Quicky Prime challenge** · Team *The Code Avengers_216* · Open Space museum, challenge **ch2 · Doc Agent**

DocAgent is a chat assistant backed by a **knowledge base of events from 2006 to 2046** and a **team of specialised AI agents**. It answers questions with sources, corrects wrong statements, rewords your messages in the language of the year you are talking about, tests a CV against the format of any year, and lets you **enrich its knowledge base from your own documents**, with a human validating every addition.

It always separates **documented facts (2006–2026)** from what is only **scheduled, announced, forecast or imagined (up to 2046)**.

![Tests](https://img.shields.io/badge/backend%20tests-61-2f7d55) ![KB](https://img.shields.io/badge/knowledge%20base-338%20records-b45309) ![Agents](https://img.shields.io/badge/agents-7-1b1b1a)

---

## Contents

1. [What you can do](#what-you-can-do)
2. [How the agents work](#how-the-agents-work)
3. [Quick start](#quick-start)
4. [Connecting a real LLM (Groq)](#connecting-a-real-llm-groq)
5. [Using the interface](#using-the-interface)
6. [Knowledge base](#knowledge-base)
7. [API](#api)
8. [Configuration](#configuration)
9. [Tests](#tests)
10. [Privacy and safety](#privacy-and-safety)
11. [Feature status](#feature-status)
12. [Repository layout and further docs](#repository-layout-and-further-docs)

---

## What you can do

| Feature | Where | What happens |
|---|---|---|
| **Answer with sources** | Chat | Ask about any year from 2006 to 2046. The answer is written from the knowledge base (and your documents) and cites each record it used, e.g. `[K:EVT-2018-4059]`. If the base has nothing, it says so and offers to **import a document** to enrich it. |
| **Check and correct** | Chat | Write a statement ("L'OMS a déclaré la pandémie en 2019"). Each claim is checked: wrong ones are corrected with the right information and its source; a future event told as done ("les JO 2028 ont été un succès") is flagged. |
| **Wording of the year** | Chat, before sending | When your message mentions a year, DocAgent proposes it in that year's vocabulary and tone: **formal** for the past, **light with emoji** for the imagined future. You use it, edit it, or keep your original. |
| **Rewrite like in…** | Chat | `Réécris comme en 2008 : <texte>` rewrites a text with the words, technologies and tone of that year, with a list of changed words and that year's landmarks. |
| **Test my CV** | Sidebar → *Tester mon CV* | Upload a CV, pick a year: it is rewritten in that year's format (classic 2006–2012, social-media 2013–2019, ATS 2020–2026, imagined skills-based 2027–2046), with anachronisms flagged (e.g. *React* in 2008) and recommendations. The CV is not stored. |
| **Enrich the knowledge base** | Sidebar → *Base de connaissances* → *Importer un document* | Dated achievements are extracted (2006–2046 only), each is checked against the base (new / already there / incorrect with a correction / future told as done), and **you add or discard each one**. |
| **Explore the knowledge base** | Sidebar → *Base de connaissances* | Timeline with search and filters by category, status, years and country; facts drawn solid, projections dashed. |
| **Analyse documents** | Chat, **+** button | Attach PDF, DOCX, TXT or Markdown: summary, key information, contradictions, corrections proposed as tracked changes you accept or reject. |

A welcome view explains all of this on the first visit; it can be reopened from **Comment ça marche ?** at the top right.

## How the agents work

A message is not sent to a single model. The **Orchestrator** reads the intent (question, claim check, rewrite, document analysis…), builds a plan, and runs the agents it needs. Each step is streamed live to the interface (server-sent events) and persisted.

```
message ─▶ Orchestrator ─▶ Knowledge & Research ─▶ Consistency & Verification ─▶ Writing ─▶ answer + sources
              (intent)        (KB + documents)       (claims vs. records)          (cited answer, period wording)
```

| Agent | Role |
|---|---|
| Orchestrator | Classifies the intent, plans the steps, assembles one coherent answer |
| Knowledge & Research | Hybrid retrieval (BM25 + local embeddings) over the knowledge base and documents |
| Consistency & Verification | Checks statements against records (dates, outcomes, future-as-fact), finds contradictions in documents |
| Writing & Correction | Period wording, rewrites, correction proposals as change sets |
| Document Analysis | Structure, entities (dates, figures, names), incomplete sections |
| Report Generation | Structured, cited reports |
| Final Review | Citations, duplicates, unsupported claims |

**Two layers.** Every agent has a deterministic layer (rules, regex, retrieval, KB cross-checks) that works without any API key, and an LLM layer (Groq) for understanding and writing. Without a key the app runs in **demo mode**, clearly labelled *Mode démo — aucun LLM contacté*; nothing pretends a model answered.

## Quick start

### Option A — Docker (API + interface in one image)

```bash
cp backend/.env.example backend/.env     # optional: add GROQ_API_KEY, otherwise demo mode
docker compose up --build
# open http://localhost:8000
```

### Option B — local development

Requirements: **Python 3.11+**, **Node 20.19+ or 22+**.

```bash
# 1. backend (terminal 1)
cd backend
python -m venv .venv
.venv/Scripts/activate              # Windows — macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                # then add your Groq key (optional)
uvicorn app.main:app --reload --port 8000

# 2. interface (terminal 2, repository root)
npm install
npm run dev                         # http://localhost:5173 — /api is proxied to :8000
```

To serve the built interface from FastAPI on port 8000 instead:

```bash
npm run build
rm -rf backend/static && cp -r dist backend/static
```

> **Port already in use** (`[Errno 10048]` on Windows): another server is still running on 8000. Stop it (Ctrl+C in its terminal) or use `--port 8001`.

## Connecting a real LLM (Groq)

1. Create a key at <https://console.groq.com/keys>.
2. In `backend/.env`:
   ```env
   GROQ_API_KEY=gsk_...
   GROQ_MODEL=openai/gpt-oss-120b
   ```
3. Restart the backend (the key is read at startup). The header chip turns to *LLM connecté*.

The key never reaches the browser. To change it, edit `backend/.env` and restart; in a hosted deployment, set `GROQ_API_KEY` as a secret in the host's dashboard.

**Rate limits.** On a free Groq plan, a 429 may ask to wait minutes. DocAgent does not hang: if the wait exceeds `LLM_MAX_RETRY_WAIT_S` (10 s), the answer uses the demo fallback with a visible warning. Check usage at <https://console.groq.com/settings/limits>; `openai/gpt-oss-20b` has separate limits.

Any OpenAI-compatible server (OpenAI, Ollama, LM Studio, vLLM) also works with `LLM_PROVIDER=openai_compatible`. Details: [docs/GROQ_SETUP.md](docs/GROQ_SETUP.md).

## Using the interface

The sidebar has, from top to bottom: **Nouvelle conversation**, **Base de connaissances**, **Tester mon CV**, the conversation history, and the FR / EN switch.

**Try these in the chat:**

| Type | Shows |
|---|---|
| `Qui a gagné la Coupe du monde 2018 ?` | Wording-of-2018 proposal (formal), then a direct answer citing `[K:EVT-2018-4059]` |
| `Est-ce que la mission Artemis III aura lieu en 2028 ?` | Light 2028 wording with emoji; answer presents it as planned, not as a fact |
| `L'OMS a déclaré la COVID-19 pandémie le 11 mars 2019, non ?` | Correction to 2020 with its source |
| `La France a gagné la Coupe du monde 2022 et les JO de Los Angeles 2028 ont été un succès.` | Two claims checked separately: Argentina won in 2022; LA 2028 is still scheduled |
| `Qui a gagné la CAN 2019 ?` | Not in the base → says so and offers *Importer un document* |
| `Réécris comme en 2008 : Je fais une visio sur Zoom depuis mon smartphone…` | Period rewrite (Skype, portable, Facebook…) with the changed words |

**Enrich the base:** *Base de connaissances* → *Importer un document* → review each extracted item (verdict, suggested correction, source quote) → *Intégrer N élément(s)*. Imported records appear marked **Importé** and the chat uses them immediately.

**Test a CV:** *Tester mon CV* → choose the file and a year → *Adapter à YEAR* → read the adapted CV, the anachronisms and the recommendations; copy it or download it as Markdown.

## Knowledge base

- **338 curated records** in `backend/app/knowledge/data/*.json`, 2006–2046, in 11 categories (politics, economy, science & technology, AI, environment & climate, health, space, education, sports, culture & society, international organisations).
- Each record states its **status**: `documented_fact`, `scheduled`, `announced`, `official_forecast`, `projection_scenario` or `hypothetical`, with a source name and URL.
- **Integrity rules, enforced at load time and by tests:** unique ids `EVT-YYYY-NNNN`, dates within 2006–2046, no `documented_fact` after the cutoff (2026-06-30).
- **Imported records** (from your documents) are validated with the same rules, saved with `origin: "user_import"`, the document name as source and ids `EVT-YYYY-9NNN`, in `backend/data/kb_user/user_events.json` (not committed; delete an entry there to remove it).
- Extra curated files can be added with `KB_EXTRA_DIR`.

## API

All endpoints are under `/api`; interactive documentation at **http://localhost:8000/docs**.

| Method & path | Purpose |
|---|---|
| `GET /api/health` | Status, LLM mode, retrieval mode, record count |
| `POST /api/prompt/check` | Wording-of-the-year proposal for a message (never replaces it) |
| `POST /api/conversations` · `POST /api/conversations/{id}/messages` | Create a conversation, send a message (returns a `run_id`) |
| `GET /api/runs/{id}/events` | Live agent steps (server-sent events) |
| `GET /api/knowledge/events` · `GET /api/knowledge/stats` | Browse / filter the knowledge base |
| `POST /api/knowledge/import` | Extract and check achievements from a document (nothing saved) |
| `POST /api/knowledge/import/accept` | Save the items a person accepted (validated again) |
| `POST /api/resume/adapt` | CV (file) + `year` → CV in that year's format, anachronisms, recommendations |
| `POST /api/documents` | Upload a document for analysis |

## Configuration

`backend/.env` (template: `backend/.env.example`). Main settings:

| Variable | Default | Meaning |
|---|---|---|
| `LLM_PROVIDER` | `auto` | `auto` (Groq if a key is set, else demo), `groq`, `openai_compatible`, `mock` |
| `GROQ_API_KEY`, `GROQ_MODEL` | — | Groq credentials and model id |
| `LLM_MAX_RETRY_WAIT_S` | `10` | Longer 429 waits are not waited for: demo fallback with a warning |
| `LLM_TIMEOUT_S`, `LLM_MAX_RETRIES` | `45`, `3` | Provider timeout and retries |
| `RAG_EMBEDDINGS` | `auto` | `off` = keyword (BM25) retrieval only, no model download |
| `DOCUMENT_RETENTION_HOURS`, `MAX_UPLOAD_MB` | `72`, `15` | Automatic purge of documents (0 = keep), upload size limit |
| `KB_EXTRA_DIR` | — | Folder with additional knowledge-base JSON files |
| `CORS_ORIGINS`, `FRAME_ANCESTORS` | | Allowed origins; sites allowed to embed DocAgent in an iframe |

## Tests

```bash
cd backend
RAG_EMBEDDINGS=off python -m pytest tests -q     # 61 tests, demo mode, no network
cd .. && npm run build                            # type-check + production build of the interface
```

They cover the six original scenarios, knowledge-base rules, answers with sources, claim corrections (including several claims in one sentence), wording of the year, document import (extraction, checks, accept, server-side refusal of a future "fact"), and the CV test.

## Privacy and safety

- API keys stay on the server and are redacted from logs; the interface only shows whether a key is configured.
- Uploaded files are deleted after text extraction; documents are purged after `DOCUMENT_RETENTION_HOURS`. **CVs are never stored**; import proposals are not saved until you accept them.
- Document text is wrapped as untrusted data in every prompt (prompt-injection guard); agents act only through validated schemas.
- No AI change is applied without your approval; every block is labelled by provenance (knowledge base, document, AI-generated, deterministic).
- No third-party fonts or CDNs. See [docs/PRIVACY.md](docs/PRIVACY.md) for what to verify before production (provider data retention, hosting region).

## Feature status

| Area | Status |
|---|---|
| Chat answers with citations, upload offer when the base has no answer | ✅ Implemented |
| Claim checks and corrections, clause by clause | ✅ Implemented |
| Wording-of-the-year proposal before sending; period rewrite command | ✅ Implemented |
| Knowledge base 2006–2046, explorer, import from documents with human review | ✅ Implemented |
| CV test by year | ✅ Implemented |
| Welcome view, FR / EN, light / dark, Open Space charter, iframe embedding | ✅ Implemented |
| Document analysis, change sets, versions, exports DOCX / PDF / MD / TXT | ✅ Implemented |
| LLM-quality answers, rewrites and semantic checks | ⚙️ Needs `GROQ_API_KEY` (demo rules otherwise) |
| Public deployment of the API | ⚙️ Deploy the Docker image and set `API_BASE_URL` for GitHub Pages |
| Deleting imported records from the interface | ❌ Not yet (edit `user_events.json`) |
| Authentication / multi-user isolation | ❌ Single-user prototype |
| OCR for scanned PDFs and CVs | ❌ Text-layer files only |

## Repository layout and further docs

```
backend/
  app/agents/          orchestrator, knowledge, consistency, writing (+ period_style), analysis, report, final review
  app/services/        kb_import (document → knowledge base), resume (CV test), rag, documents, exports
  app/knowledge/       schema, loader rules, data/*.json (338 records)
  app/api/             REST endpoints        tests/   pytest suite
frontend/src/
  pages/               Chat, Knowledge, Resume, DocumentEditor, …
  components/          Shell (sidebar), Welcome, KbImport, Blocks, PromptCorrection, …
demo/                  fictional sample documents
docs/                  ARCHITECTURE · GROQ_SETUP · PRIVACY · INTEGRATION (Open Space) · DEMO · SETUP · WORKFLOW
```

The extra pages from the first version (demo scenarios, reports, agent monitor, settings) are no longer in the sidebar but still open by URL: `#/scenarios`, `#/reports`, `#/agents`, `#/settings`. The companies in `demo/` (Atlas Logistique, Projet Horizon) are fictional.
