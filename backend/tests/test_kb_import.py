"""Enrich the knowledge base from a document: extract 2006–2046 achievements, check them, accept or discard."""

DOC = """# Rapport d'activité

En 1998, l'association a été fondée à Sfax.
La France a remporté la Coupe du monde de la FIFA 2018 en Russie.
L'OMS a déclaré la pandémie de COVID-19 le 11 mars 2019.
Les Jeux olympiques de Los Angeles 2028 ont eu lieu avec succès.
En 2015, la société Quicky Prime a inauguré son nouveau siège à Tunis.
"""


def test_import_proposes_checked_items_and_accept_saves_them(client):
    res = client.post("/api/knowledge/import", files={"file": ("rapport.txt", DOC.encode(), "text/plain")})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["skipped_out_of_range"] >= 0 and all(2006 <= p["year"] <= 2046 for p in body["proposals"])
    by = {p["year"]: p for p in body["proposals"]}
    assert 1998 not in by
    assert by[2018]["verdict"] == "already_in_kb" and by[2018]["default_action"] == "discard"
    assert by[2019]["verdict"] == "incorrect" and by[2019]["correction"]["date"].startswith("2020")
    assert by[2028]["verdict"] == "future_as_fact" and by[2028]["status"] != "documented_fact"
    new = by[2015]
    assert new["verdict"] == "new" and new["status"] == "documented_fact"

    before = client.get("/api/knowledge/stats").json()["total"]
    item = {k: new[k] for k in ("title", "description", "date", "date_precision", "category", "scope", "status")}
    future_fact = {**item, "date": "2030-01-01", "status": "documented_fact"}
    saved = client.post("/api/knowledge/import/accept", json={"document": "rapport.txt", "items": [item, future_fact]}).json()
    assert len(saved["created"]) == 1 and saved["created"][0]["id"].startswith("EVT-2015-9")
    assert saved["rejected"] and "future" in saved["rejected"][0]["reason"]
    assert client.get("/api/knowledge/stats").json()["total"] == before + 1
    found = client.get("/api/knowledge/events", params={"q": "Quicky"}).json()["items"]
    assert found and found[0]["origin"] == "user_import" and found[0]["source_name"] == "rapport.txt"
