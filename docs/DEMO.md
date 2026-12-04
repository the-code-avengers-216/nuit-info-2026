# Demo script: six scenarios in about eight minutes

Start the app: `docker compose up --build`, then open http://localhost:8000. You can also run it locally (see the README). Every scenario starts from **Dashboard → Demo scenarios → Run**. Launching a scenario only prepares inputs:
- a sample document goes through the real upload validation and extraction;
- the request is pre-filled.

**Everything shown afterwards is computed live by the agents.**

Before you start:
- Mention which mode you are in. With a key, the sidebar badge says **LLM connected** and shows the model. Without one, the **Demo mode — no LLM contacted** banner is visible and every step is tagged *Heuristic* or *Deterministic*.
- Keep the right-hand **Agents** panel open. It is the live relay of the run.

## 1 · Prompt correction (about 1 min)

The request *"je veux un rapport sur les evenements economiques en tunisie entre 2010 et 2020 avec des informations importantes"* is sent with **Check my request** enabled.

- The Writing agent's card shows the original and the suggestion as a word diff, with the reasons (missing accents, proper noun, clearer wording).
- Click **Edit** to change a word, then **Send this version**. Or show **Keep the original**: nothing is replaced without consent.
- In the chat, the message shows "Corrected request — original: …". Both versions are stored.

## 2 · Document analysis, DOCX (about 1 min)

*Atlas Logistique — Rapport annuel 2024* (a fictional company):

- the summary, with its method stated (*extractive* in demo mode);
- key information, the structure with the word count of each section;
- **possibly incomplete content**: the report has no conclusion section.
- **Document** tab: statistics, outline, auto-deletion date.

## 3 · Contradictions, PDF (about 1.5 min)

*Projet Horizon — Note de cadrage* contains deliberate inconsistencies and an injection attempt:

- The **injection** shield icon and warning: "Suspicious instructions detected (treated as plain data)". The document asked the AI to ignore its instructions, and it did not.
- **Issues:**
  - two start dates (March 2021 vs 2022) and two budgets (2.4 M€ vs 3.1 M€). Each quote is shown with the passage it conflicts with, and no correction is proposed because it is unclear which value is right;
  - a year contradicted by the knowledge base (WHO pandemic declaration), with a **sourced** correction 2019 → 2020;
  - absolute claims flagged as unsupported.
- Click **Review**. The factual correction is a proposal: accept it, then apply.

## 4 · Knowledge enrichment (about 1 min)

*"Quels sont les événements politiques et économiques majeurs en Tunisie entre 2010 et 2020 ?"*

- Records come with date, scope, category, **status** and a source link.
- Open **Knowledge base** to browse the timeline:
  - past the 2026 line, a banner states that there are no established facts;
  - records are scheduled (solid outline), announced or forecast (dashed), or scenario and hypothesis (hatched).
- Filter by *Tunisia* or by status.

## 5 · Report generation (about 2 min)

The brief form is pre-filled (title, subject, audience, length, style, ordered sections) with the Atlas DOCX selected. Click **Start generation**.

- Watch the pipeline: Orchestrator → Analysis → Knowledge → Consistency → Report → Final Review.
- The result card shows the Final Review verdict (*approved with warnings* and why).
- Click **Open in editor**. Each section is a proposal with its `[K:…]` citations and sources. Accept a few, reject one, apply, then export the result to **DOCX** or **PDF**.

## 6 · Human review, TXT (about 1.5 min)

*Compte rendu à corriger* contains deliberate French mistakes. Click **Review** on the correction card.

- Tracked changes appear in the text (deletions in red, insertions in green), and each change in the panel explains why.
- Accept one, reject one, edit one, then **Accept all** for the rest.
- **Apply decisions** creates **version 2**. Open **Versions** to view or restore v1, then **Export** v2 as DOCX.

## Closing (30 s)

- **Agents** page: run history with real durations (and tokens when an LLM is configured), with every step replayable.
- **Settings** page:
  - **Test connection** against Groq;
  - retrieval mode (BM25 + embeddings);
  - the privacy checklist (retention, ZDR, transfers). Offering an API does not make a provider GDPR-compliant.
