"""Resume test: a CV adapted to the format of a chosen year, without inventing anything."""

CV = """Amine Ben Salah
amine@example.com

Profil
Développeur full-stack, 5 ans d'expérience.

Compétences
React, TypeScript, Docker, ChatGPT, télétravail

Expérience
2019-2024 : Développeur chez Quicky Prime, Tunis.

Formation
2018 : Master informatique, Université de Sfax.

Langues
Français, arabe, anglais.
"""


def test_resume_adapted_to_2010_flags_anachronisms(client):
    res = client.post("/api/resume/adapt", data={"year": "2010"}, files={"file": ("cv.txt", CV.encode(), "text/plain")})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["year"] == 2010 and body["era"] == "past" and "2006" in body["format"]["name"]
    flagged = " ".join(a["original"].lower() for a in body["anachronisms"])
    assert "react" in flagged and "chatgpt" in flagged and "docker" in flagged
    assert "Quicky Prime" in body["resume"] and body["resume"].index("Expérience") < body["resume"].index("Formation")
    assert body["recommendations"][0]["priority"] == "high"


def test_resume_future_year_and_validation(client):
    res = client.post("/api/resume/adapt", data={"year": "2035"}, files={"file": ("cv.txt", CV.encode(), "text/plain")}).json()
    assert res["era"] == "imagined" and "projection" in res["format"]["name"] and res["anachronisms"] == []
    bad = client.post("/api/resume/adapt", data={"year": "1999"}, files={"file": ("cv.txt", CV.encode(), "text/plain")})
    assert bad.status_code == 422
