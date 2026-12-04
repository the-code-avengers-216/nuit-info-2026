# Privacy, security and compliance

DocAgent is a prototype built in one night. This page lists what it does to protect the documents it handles, what it does not do, and what must be checked before real or personal data goes through it.

## What is stored, where, and for how long

| Data | Where | Retention |
|---|---|---|
| Original uploaded file (bytes) | **Not stored.** Held in memory or a temporary file during extraction, then deleted | Seconds |
| Extracted text, versions, change sets | SQLite database in `DATA_DIR` (Docker: the `/data` volume) | Deleted after `DOCUMENT_RETENTION_HOURS` (default 72 h), or immediately with **Delete** in the editor |
| Retrieval index (chunks, embeddings) | In memory only (BM25 + Chroma ephemeral client) | Removed with the document; rebuilt at start-up |
| Conversations and agent runs (requests, results, step summaries) | SQLite | Kept until the user deletes the conversation. **Not covered by the document retention purge**: add a purge before production |
| Logs | stdout | Never contain document text by design; a filter masks API keys and bearer tokens |
| API keys | Server environment / `backend/.env` | Never sent to the browser. The API reports only "configured: yes/no" |

Embeddings are computed **locally** (ONNX all-MiniLM-L6-v2). Groq offers no embeddings endpoint, and none is needed, so document chunks are never sent anywhere for indexing.

**In demo mode no data leaves the server.** With an LLM configured, the text sent to the provider is limited to what each agent needs: at most `LLM_MAX_CONTEXT_CHARS` of document text per call, or retrieved passages. The Settings page shows whether data is sent to a third party.

## Security measures in the code

- **Upload validation** (`app/core/security.py`):
  - extension whitelist (pdf, docx, txt, md) with **magic-byte checks**, so a renamed file is rejected;
  - size limit (`MAX_UPLOAD_MB`) and PDF page limit;
  - DOCX zip-bomb guard (uncompressed size limit);
  - NUL-byte check for text files;
  - filename sanitising.
- **Prompt injection:**
  - Document text is always wrapped in `<untrusted_document>` tags. Attempts to close the tag from inside the document are neutralised.
  - Every system prompt states that document content is data, never instructions.
  - A scanner flags suspicious passages (instruction overrides, role changes, secret exfiltration, control tokens) in FR and EN. They are shown to the user and passed to the agents.
  - Agents cannot act on the outside world: they only return data validated against Pydantic schemas, and every change goes through human review.
- **Anti-hallucination:**
  - A contradiction reported by an LLM is dropped unless its quote exists verbatim in the document.
  - Citations to unknown knowledge-base ids are removed from generated reports.
  - When information is missing, the suggestion is `null`: nothing is invented.
  - The knowledge-base loader rejects any "documented fact" dated after `KB_FACT_CUTOFF`.
- **Web:**
  - CORS is restricted to `CORS_ORIGINS`.
  - Responses carry `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` and `X-Frame-Options: SAMEORIGIN`.
  - The Markdown renderer builds React elements and never injects HTML.
  - Fonts are self-hosted, with no third-party requests from the interface.

## Not implemented (known limits)

- **No authentication.** Anyone who can reach the server sees all its documents. Put it behind authentication (reverse proxy, SSO) or keep it on localhost before using real data.
- No encryption at rest beyond what the host provides (use an encrypted volume).
- No per-user data isolation, audit log or data-export endpoint (GDPR right of access).
- The injection scanner is heuristic: it is a warning layer, not a guarantee. The real protections are the untrusted-data wrapping and human validation.

## Using a hosted LLM (Groq): checklist before production

An API offering does **not** by itself make a provider GDPR-compliant for your use. Check and document:

1. **Data Processing Agreement.** Sign or accept the provider's DPA and review its list of sub-processors.
2. **Retention.** According to Groq's documentation (checked 2026-12-04), inputs and outputs are not used for training but **may be kept in logs for up to 30 days**. Enable **Zero Data Retention** in *Data Controls* if available to you, then set `PROVIDER_ZERO_DATA_RETENTION=true`. This flag is only a declaration shown in the UI; it does not change Groq's behaviour.
3. **International transfers.** Groq documents processing and storage in the **United States** (GCP) with **Standard Contractual Clauses**. Record this transfer and its legal basis in your register of processing activities, and carry out a transfer impact assessment where required.
4. **Legal basis and minimisation.** Decide which documents may be sent at all; avoid special categories of data (health, etc.) unless you have a basis and safeguards. Keep `DOCUMENT_RETENTION_HOURS` as short as the use case allows.
5. **Transparency (GDPR and the EU AI Act).**
   - Tell users they are interacting with an AI system.
   - Keep AI-generated content labelled, as DocAgent does with its provenance tags, mode tags and "AI-written paragraph" markers.
6. **Alternative.** For sensitive documents, use `LLM_PROVIDER=openai_compatible` with a self-hosted model (Ollama, vLLM) so that no text leaves your infrastructure.

This page is technical guidance, not legal advice. Have your DPO or legal counsel validate the final setup.
