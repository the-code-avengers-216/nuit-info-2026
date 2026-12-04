# Connecting DocAgent to Groq

DocAgent works without any key, in a clearly labelled demo mode. Follow these steps to have the agents use a real language model through Groq.

> Facts below were checked against Groq's official documentation on 2026-12-04. Model names and limits change, so treat the **model list returned by your own account** as the source of truth. That is why DocAgent never hardcodes a model id.

## 1. Get an API key

1. Sign in at **https://console.groq.com** (a free tier exists, with rate limits).
2. Open **API Keys**: https://console.groq.com/keys
3. Click **Create API Key** and give it a name (for example `docagent-dev`). Copy it now, because it is only shown once. Groq keys start with `gsk_`.
4. Treat it like a password:
   - Never commit it.
   - Never put it in frontend code or in a variable starting with `VITE_`, because those end up in the public JavaScript.
   - Never paste it into the browser.

## 2. The endpoint

| | Value |
|---|---|
| OpenAI-compatible base URL | `https://api.groq.com/openai/v1` |
| Chat completions | `POST /openai/v1/chat/completions` |
| List models | `GET /openai/v1/models` |
| Auth header | `Authorization: Bearer $GROQ_API_KEY` |

DocAgent uses the official `groq` Python SDK. **`GROQ_BASE_URL` can stay empty**: the default is `https://api.groq.com`, and the SDK adds `/openai/v1` itself. If you set it to `https://api.groq.com/openai/v1` (the OpenAI-style form), DocAgent normalises it, so both forms work. Only change it if you go through a proxy or gateway.

## 3. Choose a model

List the models your key can use:

```bash
# macOS / Linux / Git Bash
curl -s https://api.groq.com/openai/v1/models -H "Authorization: Bearer $GROQ_API_KEY"

# PowerShell
curl.exe -s https://api.groq.com/openai/v1/models -H "Authorization: Bearer $env:GROQ_API_KEY"
```

Each entry has an `id`, an `active` flag and a `context_window`. Once the key is configured, DocAgent's **Settings → List models** shows the same list and highlights the configured model.

What to look for:
- **Production models**, not preview ones (Groq's *Models* page separates them). Preview models can disappear without notice.
- A **context window of 32k tokens or more**. Agents send up to `LLM_MAX_CONTEXT_CHARS` (24,000 by default, about 6–8k tokens) of document text per call.
- **Good French**, if your documents are in French. The larger general models handle it best.

At the time of checking, Groq listed production models such as `llama-3.3-70b-versatile`, `llama-3.1-8b-instant`, `openai/gpt-oss-120b` and `openai/gpt-oss-20b`. **Confirm these ids against your own `/models` output** before you use them: a 70B/120B-class model gives better analyses and reports, an 8B/20B-class one is faster and uses less of the rate limit.

**Reasoning models (`openai/gpt-oss-*`).** These spend part of the output budget on hidden reasoning before they answer. Tested on 2026-12-04 with `openai/gpt-oss-120b` at Groq's default reasoning effort (medium), a report was cut off at the token limit and took 84 s. With the settings below it completed in 19 s:

```ini
LLM_REASONING_EFFORT=low          # low | medium | high (gpt-oss only); leave empty for other models
LLM_MAX_COMPLETION_TOKENS=4096    # floor for every call; agents ask for more when they need it
```

Structured output: DocAgent asks for JSON with `response_format: {"type": "json_object"}` (`LLM_STRUCTURED_OUTPUT=json_object`), which works on all chat models, and validates the result with Pydantic. `json_schema` (strict structured outputs) is only supported by some models: set `LLM_STRUCTURED_OUTPUT=json_schema` only if your model is listed as supporting it.

## 4. Configure the server

Copy the template, then edit it:

```bash
cp backend/.env.example backend/.env
```

```ini
LLM_PROVIDER=groq            # or "auto": Groq is used whenever GROQ_API_KEY is set
GROQ_API_KEY=gsk_...         # your key
GROQ_MODEL=<model id from step 3>
LLM_REASONING_EFFORT=low         # only for openai/gpt-oss-* models
LLM_MAX_COMPLETION_TOKENS=4096
# GROQ_BASE_URL=             # leave empty unless you use a proxy
LLM_TIMEOUT_S=45
LLM_MAX_RETRIES=3
```

Restart the backend. Docker reads `backend/.env` through `docker-compose.yml`: run `docker compose up -d --build` again.

### On a hosting platform

Set the same variables as **secrets or environment variables** in the platform's dashboard, never in the image or the repository:
- **Render:** Environment
- **Railway:** Variables
- **Hugging Face Spaces:** Settings → Secrets
- **Fly.io:** `fly secrets set GROQ_API_KEY=...`

The frontend never needs the key, so the GitHub Pages build only needs `API_BASE_URL`, the public URL of your API.

## 5. Verify

1. Open **Settings**. The provider shows `groq`, your model and "API key: configured (never exposed)".
2. Click **Test connection**. DocAgent sends a one-word request and shows the latency and the tokens used.
3. Click **List models** to check that your configured model is in the list and active.
4. Run scenario 1 or 3 from the dashboard. The agent steps now show the `LLM` mode tag and token counts, and the demo-mode banner disappears.

## Errors you may see

| Message in DocAgent | Cause | Fix |
|---|---|---|
| *The API key was rejected (401)* | Wrong, revoked or truncated key | Create a new key and check for spaces or quotes in `.env` |
| *Model or endpoint not found (404)* | Model id is misspelt or was retired, or the base URL is wrong | Copy an id from **List models**; leave `GROQ_BASE_URL` empty |
| *Rate limit reached (429)* | Free-tier requests or tokens per minute/day exceeded | DocAgent retries automatically, honouring Groq's `retry-after` header. Wait, use a smaller model, or upgrade your plan |
| *The provider did not answer in time* | Network problem or overloaded model | Raise `LLM_TIMEOUT_S`; it is retried `LLM_MAX_RETRIES` times |
| *The model returned output that did not match the expected format* | The model failed the JSON schema twice | Use a larger model; keep `LLM_STRUCTURED_OUTPUT=json_object` |

When a call fails, the agent falls back to its deterministic method and **says so** on the step ("Heuristic fallback" plus a warning). It never presents a fallback result as an LLM result.

## Data handling: read before using real documents

Groq's documentation (checked 2026-12-04) states:
- By default, inputs and outputs are not retained for training, but they **may be kept in logs for up to 30 days**.
- **Zero Data Retention** can be enabled in the console under **Data Controls**.
- Data is processed and stored by Groq in the **United States** (on GCP), with transfers from the EU covered by **Standard Contractual Clauses**.

Offering an API does not by itself make a provider GDPR-compliant for your use case. See [PRIVACY.md](PRIVACY.md) for the checklist, then set `PROVIDER_ZERO_DATA_RETENTION=true` only after you have actually enabled ZDR.
