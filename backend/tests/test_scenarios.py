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


def test_scenario1_prompt_correction(client):
    original = "I need a report about the economic events in tunisia between 2010 and 2020 with some important informations."
    res = client.post("/api/prompt/check", json={"text": original}).json()
    assert res["needs_correction"] is True
    assert res["original"] == original  # never replaced
    assert "Tunisia" in res["suggestion"] and "informations" not in res["suggestion"]
    assert res["mode"] == "heuristic"
    assert any(op["op"] == "insert" for op in res["diff"])
    # A correct prompt is left untouched.
    ok = client.post("/api/prompt/check", json={"text": "Summarize this document."}).json()
    assert ok["needs_correction"] is False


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
