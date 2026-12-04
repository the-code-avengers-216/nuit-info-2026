"""End-to-end API runs of the six demonstration scenarios in demo (mock) mode."""
from __future__ import annotations

from conftest import last_assistant, wait_document, wait_run


def _load(client, scenario: str) -> list[dict]:
    res = client.post(f"/api/demo/scenarios/{scenario}/load")
    assert res.status_code == 200, res.text
    docs = [wait_document(client, d["id"]) for d in res.json()["documents"]]
    for d in docs:
        assert d["status"] == "ready", d
    return docs


def _ask(client, text: str, doc_ids: list[str]) -> tuple[dict, dict]:
    conv = client.post("/api/conversations", json={}).json()
    res = client.post(f"/api/conversations/{conv['id']}/messages", json={"text": text, "document_ids": doc_ids})
    assert res.status_code == 200, res.text
    run = wait_run(client, res.json()["run_id"])
    return run, last_assistant(client, conv["id"])


def _block(message: dict, kind: str) -> dict | None:
    return next((b for b in message["blocks"] if b["type"] == kind), None)


def test_health_reports_mock_mode(client):
    health = client.get("/api/health").json()
    assert health["llm"]["is_mock"] is True
    assert health["knowledge_base"]["records"] > 300
    assert health["retrieval"]["mode"] == "bm25"


def test_scenario1_prompt_proposes_the_lexicon_of_the_year(client):
    original = "I need a report about the economic events in tunisia between 2010 and 2020 with some important informations."
    res = client.post("/api/prompt/check", json={"text": original}).json()
    assert res["needs_correction"] is True
    assert res["original"] == original  # never replaced
    assert res["year"] == 2010 and res["style"]["key"] == "formal" and "Dear Sir or Madam" in res["suggestion"]
    assert res["mode"] == "heuristic" and any(op["op"] == "insert" for op in res["diff"])
    # A message without a year (or about today) is left untouched.
    assert client.post("/api/prompt/check", json={"text": "Summarize this document."}).json()["needs_correction"] is False
    assert client.post("/api/prompt/check", json={"text": "Que se passe-t-il en 2026 ?"}).json()["needs_correction"] is False


def test_prompt_decision_is_recorded(client):
    conv = client.post("/api/conversations", json={}).json()
    body = {"text": "Generate a report on Tunisia.", "original_text": "generate a raport on tunisia",
            "prompt_decision": "accepted", "document_ids": []}
    run_id = client.post(f"/api/conversations/{conv['id']}/messages", json=body).json()["run_id"]
    wait_run(client, run_id)
    msgs = client.get(f"/api/conversations/{conv['id']}").json()["messages"]
    user = next(m for m in msgs if m["role"] == "user")
    assert user["original_text"] == "generate a raport on tunisia" and user["prompt_decision"] == "accepted"


def test_scenario2_document_analysis(client):
    docs = _load(client, "document_analysis")
    doc = docs[0]
    assert doc["kind"] == "docx"
    assert any(s["title"] == "Activité et résultats" for s in doc["structure"])
    assert any(d["year"] == 2024 for d in doc["entities"]["dates"])
    run, msg = _ask(client, "Résume ce document et identifie les informations les plus importantes.", [doc["id"]])
    assert run["intent"] == "summarize" and run["status"] == "completed"
    assert [s["agent"] for s in run["steps"]] == ["orchestrator", "analysis", "orchestrator"]
    assert all(s["status"] == "completed" for s in run["steps"])
    analysis = _block(msg, "analysis")
    assert analysis and analysis["documents"][0]["key_points"]
    assert msg["is_mock"] is True


def test_scenario3_contradictions(client):
    doc = _load(client, "contradictions")[0]
    assert doc["kind"] == "pdf"
    assert doc["injection_flags"], "prompt-injection line should be flagged"
    run, msg = _ask(client, "Trouve les contradictions et les incohérences de dates ou de chiffres dans ce document.", [doc["id"]])
    assert run["intent"] == "contradictions"
    issues = _block(msg, "issues")["items"]
    reasons = {i.get("reason_key") for i in issues}
    assert "value_conflict" in reasons  # 2.4 M€ vs 3.1 M€, 12 vs 9 people, 2021 vs 2022
    assert "range_reversed" in reasons  # 15 Sept 2023 -> 30 June 2022
    assert "percent_overflow" in reasons  # 110 %
    assert "kb_contradiction" in reasons  # COVID-19 pandemic "2019"
    assert "future_as_fact" in reasons  # LA 2028 Olympics written in the past tense
    factual = [c for c in _block(msg, "changesets")["items"] if c["agent"] == "consistency"]
    assert factual and factual[0]["preview"][0]["suggested_text"] == "2020"
    warnings = _block(msg, "warnings")
    assert warnings and any("instructions to an AI" in w for w in warnings["items"])


def test_scenario4_knowledge(client):
    run, msg = _ask(client, "Quels sont les événements politiques et économiques majeurs en Tunisie entre 2010 et 2020 ?", [])
    assert run["intent"] == "kb_research"
    events = _block(msg, "knowledge")["events"]
    assert len(events) >= 5
    assert all(2010 <= int(e["date"][:4]) <= 2020 or e.get("matched_from") for e in events)
    assert any("Tunisia" in e["scope"] for e in events)
    assert all(e.get("source_url") for e in events if e["status"] == "documented_fact")


def test_scenario5_report_generation(client):
    doc = _load(client, "report")[0]
    spec = {"title": "Atlas Logistique et son environnement", "subject": "Atlas Logistique et le contexte économique de la Tunisie depuis 2011",
            "language": "fr", "length": "medium", "sections": []}
    res = client.post("/api/reports", json={"spec": spec, "document_ids": [doc["id"]]}).json()
    run = wait_run(client, res["run_id"])
    assert run["status"] == "needs_review"
    agents = [s["agent"] for s in run["steps"]]
    assert agents == ["orchestrator", "analysis", "knowledge", "consistency", "report", "final_review", "orchestrator"]
    msg = last_assistant(client, res["conversation_id"])
    report = _block(msg, "report")
    assert report["review"]["status"] in ("approved", "approved_with_warnings", "needs_revision")
    assert report["citations"] > 0
    # The generated document starts as a skeleton; sections arrive as reviewable 'generated' changes.
    gen = client.get(f"/api/documents/{report['document_id']}").json()
    assert gen["version_count"] == 1 and gen["changesets"][0]["status"] == "open"
    cs = client.get(f"/api/changesets/{gen['changesets'][0]['id']}").json()
    assert all(c["kind"] == "generated" for c in cs["changes"])
    assert any("[K:EVT-" in c["suggested_text"] for c in cs["changes"])


def test_scenario6_human_review_and_export(client):
    doc = _load(client, "review")[0]
    run, msg = _ask(client, "Corrige les fautes d'orthographe et de grammaire de ce document.", [doc["id"]])
    assert run["intent"] == "correct" and run["status"] == "needs_review"
    cs_id = _block(msg, "changesets")["items"][0]["id"]
    cs = client.get(f"/api/changesets/{cs_id}").json()
    texts = {c["original_text"].lower(): c for c in cs["changes"]}
    assert "pallier à" in texts and "malgré que" in texts
    original_content = client.get(f"/api/documents/{doc['id']}").json()["content"]

    changes = cs["changes"]
    client.patch(f"/api/changesets/{cs_id}/changes/{changes[0]['id']}", json={"status": "accepted"})
    client.patch(f"/api/changesets/{cs_id}/changes/{changes[1]['id']}", json={"status": "rejected"})
    client.patch(f"/api/changesets/{cs_id}/changes/{changes[2]['id']}", json={"status": "edited", "final_text": "MANUEL"})
    # Apply refuses while changes are pending.
    assert client.post(f"/api/changesets/{cs_id}/apply").status_code == 409
    for c in changes[3:]:
        client.patch(f"/api/changesets/{cs_id}/changes/{c['id']}", json={"status": "accepted"})
    applied = client.post(f"/api/changesets/{cs_id}/apply").json()
    new_content = applied["document"]["content"]
    assert "MANUEL" in new_content and changes[1]["original_text"] in new_content
    assert applied["document"]["version_count"] == 2

    # Original stays recoverable.
    versions = applied["document"]["versions"]
    v1 = client.get(f"/api/documents/{doc['id']}/versions/{versions[0]['id']}").json()
    assert v1["content"] == original_content and v1["source"] == "original"
    restored = client.post(f"/api/documents/{doc['id']}/restore/{versions[0]['id']}").json()
    assert restored["content"] == original_content and restored["version_count"] == 3

    for fmt, magic in (("pdf", b"%PDF"), ("docx", b"PK"), ("md", b"#"), ("txt", b"")):
        res = client.get(f"/api/documents/{doc['id']}/export?format={fmt}")
        assert res.status_code == 200 and res.content.startswith(magic)


# ---------------------------------------------------------------- chat answers, claim checks, period rewriting
def test_kb_question_is_answered_directly_with_only_the_used_sources(client):
    run, msg = _ask(client, "Qui a gagné la Coupe du monde 2018 ?", [])
    assert run["intent"] == "kb_research"
    text = _block(msg, "text")["text"]
    assert "France" in text and "[K:EVT-2018-4059]" in text
    assert "enregistrement" not in text  # answers, does not describe the base
    kb = _block(msg, "knowledge")
    assert kb["compact"] is True and [e["id"] for e in kb["events"]] == ["EVT-2018-4059"]
    assert _block(msg, "action") is None


def test_unknown_question_proposes_to_add_a_document(client):
    run, msg = _ask(client, "Qui a remporté la CAN 2019 ?", [])
    assert run["status"] == "completed"
    assert _block(msg, "knowledge") is None
    action = _block(msg, "action")
    assert action and action["action"] == "upload" and action["question"] == "Qui a remporté la CAN 2019 ?"


def test_future_event_is_not_answered_as_a_fact(client):
    _, msg = _ask(client, "Qui a gagné la Coupe du monde 2026 ?", [])
    text = _block(msg, "text")["text"]
    assert "pas encore un fait" in text and "EVT-2026-5001" in text


def test_wrong_statement_in_the_message_is_corrected(client):
    run, msg = _ask(client, "La pandémie de COVID-19 a été déclarée par l'OMS le 11 mars 2019.", [])
    steps = [s["agent"] + "." + s["task"] for s in run["steps"]]
    assert "consistency.claims" in steps
    issues = _block(msg, "issues")
    assert issues["claims"] is True
    wrong = [i for i in issues["items"] if i["status"] == "contradicted_kb"]
    assert wrong and "2020" in wrong[0]["suggestion"] and wrong[0]["evidence"][0]["id"] == "EVT-2020-4010"
    assert "correction" in _block(msg, "text")["text"].lower()


def test_each_claim_of_a_sentence_is_checked(client):
    run, msg = _ask(client, "La France a gagné la Coupe du monde 2022 et les JO de Los Angeles 2028 ont été un succès.", [])
    by_status = {i["status"]: i for i in _block(msg, "issues")["items"]}
    # Demo mode cannot judge who won; it must not "correct" 2022 into 2018 (another World Cup edition).
    assert "contradicted_kb" not in by_status or by_status["contradicted_kb"]["evidence"][0]["id"] != "EVT-2018-4059"
    assert by_status["unsupported"]["evidence"][0]["id"] == "EVT-2028-5021"  # a scheduled event told as done


def test_period_rewrite_past_and_imagined(client):
    run, msg = _ask(client, "Réécris ce texte comme en 2008 : J'ai posté un selfie sur les réseaux sociaux depuis mon smartphone.", [])
    assert run["intent"] == "period_rewrite"
    block = _block(msg, "period_rewrite")
    assert block["year"] == 2008 and block["era"] == "past"
    assert "smartphone" not in block["rewritten"] and "selfie" not in block["rewritten"]
    assert block["vocabulary"] and block["diff"]

    _, msg = _ask(client, "Écris comme on parlera en 2040 : je prends ma voiture électrique.", [])
    block = _block(msg, "period_rewrite")
    assert block["era"] == "imagined" and "autonome" in block["rewritten"]
    assert "imaginée" in _block(msg, "text")["text"]


def test_period_rewrite_without_text_asks_for_it(client):
    run, msg = _ask(client, "Reformule comme en 2010", [])
    assert run["intent"] == "period_rewrite"
    assert _block(msg, "period_rewrite") is None and "2010" in _block(msg, "text")["text"]


def test_question_is_reformulated_in_the_style_of_its_year(client):
    past = client.post("/api/prompt/check", json={"text": "Qui a gagné la Coupe du monde 2018 ?"}).json()
    assert past["year"] == 2018 and past["style"]["key"] == "formal" and "je vous prie" in past["suggestion"]
    future = client.post("/api/prompt/check", json={"text": "Est-ce que la mission Artemis III aura lieu en 2028 ?"}).json()
    assert future["era"] == "imagined" and future["style"]["key"] == "light" and "🚀" in future["suggestion"]
    # A "rewrite as in YEAR" command is not restyled itself.
    cmd = client.post("/api/prompt/check", json={"text": "Réécris comme en 2008 : je poste un selfie."}).json()
    assert cmd["needs_correction"] is False
