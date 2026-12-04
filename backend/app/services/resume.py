"""Resume test: rewrite a CV in the format a given year (2006–2046) expected, grounded in that year's knowledge base.

* The CV conventions of each period come from a small table (ERAS); years after 2026 are imagined projections.
* Anachronisms (tools and terms that did not exist yet in that year) are flagged with a period equivalent.
* With an LLM the CV is rewritten in full; without one the sections are reordered and renamed with the era's
  template, anachronisms are replaced, and recommendations come from the table and the year's records.
Nothing is stored: the CV text only lives for the duration of the request.
"""
from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel, Field

from app.agents.period_style import era, rule_rewrite, style_for
from app.core.text import detect_language, strip_accents
from app.knowledge.store import get_kb
from app.llm.base import LLMError, LLMProvider
from app.llm.prompts import system_prompt, wrap_document

# ----------------------------------------------------------------------------------------------- period conventions
ERAS: list[dict[str, Any]] = [
    {
        "until": 2012, "fr": {
            "name": "CV classique (2006–2012)",
            "conventions": ["Chronologique, sur 1 à 2 pages", "Photo d'identité et état civil (âge, nationalité) courants",
                            "Rubrique « Objectif professionnel » en tête", "Compétences bureautiques détaillées (Word, Excel, PowerPoint)",
                            "Adresse e-mail et téléphone fixe, références « disponibles sur demande »"],
            "sections": ["État civil", "Objectif professionnel", "Expérience professionnelle", "Formation", "Langues",
                         "Informatique", "Centres d'intérêt"],
            "advice": ["Envoyer le CV en PDF ou Word, accompagné d'une lettre de motivation manuscrite ou formelle",
                       "Mettre en avant la stabilité : des postes longs et une progression régulière",
                       "Préciser le niveau en langues (scolaire, courant, bilingue)"],
        }, "en": {
            "name": "Classic CV (2006–2012)",
            "conventions": ["Reverse-chronological, 1–2 pages", "Career objective at the top",
                            "Detailed office skills (Word, Excel, PowerPoint)", "Email and landline, 'references available on request'"],
            "sections": ["Personal details", "Career objective", "Work experience", "Education", "Languages", "IT skills",
                         "Interests"],
            "advice": ["Send it as PDF or Word with a formal cover letter", "Show stability: long positions and steady progression",
                       "State language levels (basic, fluent, native)"],
        },
    },
    {
        "until": 2019, "fr": {
            "name": "CV « réseaux sociaux » (2013–2019)",
            "conventions": ["Une page, avec un court « Profil » en accroche", "Lien vers le profil LinkedIn",
                            "Mots-clés du poste repris pour les premiers logiciels de tri (ATS)", "Compétences en rubrique dédiée, photo facultative"],
            "sections": ["Profil", "Compétences clés", "Expérience professionnelle", "Formation", "Langues", "Centres d'intérêt"],
            "advice": ["Aligner le CV sur le profil LinkedIn", "Reprendre les mots-clés de l'offre", "Chiffrer quelques résultats"],
        }, "en": {
            "name": "Social-media era CV (2013–2019)",
            "conventions": ["One page with a short 'Profile' summary", "Link to the LinkedIn profile",
                            "Job keywords for early applicant tracking systems (ATS)", "Dedicated skills section"],
            "sections": ["Profile", "Key skills", "Work experience", "Education", "Languages", "Interests"],
            "advice": ["Keep the CV and the LinkedIn profile consistent", "Reuse the keywords of the job ad", "Quantify a few results"],
        },
    },
    {
        "until": 2026, "fr": {
            "name": "CV compatible ATS (2020–2026)",
            "conventions": ["Une page, mise en page simple lisible par les ATS (pas de colonnes ni d'images)",
                            "Réalisations chiffrées plutôt que tâches", "Liens GitHub / portfolio, travail à distance mentionné",
                            "Compétences numériques et outils d'IA, soft skills, pas de photo ni d'âge"],
            "sections": ["Profil", "Compétences", "Expériences et réalisations", "Projets", "Formation et certifications", "Langues"],
            "advice": ["Commencer chaque ligne d'expérience par un verbe d'action et un résultat chiffré",
                       "Adapter le CV à chaque offre", "Ajouter certifications en ligne et projets personnels"],
        }, "en": {
            "name": "ATS-friendly CV (2020–2026)",
            "conventions": ["One page, simple layout readable by ATS (no columns or images)", "Quantified achievements, not duties",
                            "GitHub / portfolio links, remote work", "Digital and AI tool skills, soft skills, no photo or age"],
            "sections": ["Profile", "Skills", "Experience and achievements", "Projects", "Education and certifications", "Languages"],
            "advice": ["Start each experience line with an action verb and a measurable result", "Tailor the CV to each offer",
                       "Add online certifications and side projects"],
        },
    },
    {
        "until": 2046, "fr": {
            "name": "CV de compétences (projection 2027–2046)",
            "conventions": ["Organisé par compétences vérifiables plutôt que par postes (projection)",
                            "Badges et certifications numériques, portfolio de réalisations en lien",
                            "Collaboration avec l'IA et adaptabilité mises en avant", "Impact (dont environnemental) en une ligne"],
            "sections": ["En bref", "Compétences vérifiées", "Réalisations et impact", "Parcours", "Apprentissage continu",
                         "Langues et collaboration"],
            "advice": ["Prouver chaque compétence par un lien, un badge ou un projet",
                       "Montrer l'apprentissage continu (formations courtes, reconversions)",
                       "Décrire comment vous travaillez avec des outils d'IA"],
        }, "en": {
            "name": "Skills-based CV (2027–2046 projection)",
            "conventions": ["Organised by verifiable skills rather than jobs (projection)", "Digital badges and a linked portfolio",
                            "Human–AI collaboration and adaptability", "One-line impact statement, including sustainability"],
            "sections": ["At a glance", "Verified skills", "Achievements and impact", "Path", "Continuous learning",
                         "Languages and collaboration"],
            "advice": ["Back every skill with a link, badge or project", "Show continuous learning (short courses, reskilling)",
                       "Describe how you work with AI tools"],
        },
    },
]

# Tools and terms with the year they became available (or common): before it, they are anachronisms in a CV.
TOOLS: list[tuple[str, int, str]] = [
    (r"chatgpt|gpt-?4|\bllm\b|ia g[ée]n[ée]rative|generative ai|prompt engineering", 2022, "IA générative (ChatGPT, nov. 2022)"),
    (r"copilot", 2021, "GitHub Copilot (2021)"), (r"midjourney|stable diffusion|dall-?e", 2021, "génération d'images (2021–2022)"),
    (r"microsoft teams|\bteams\b", 2017, "Microsoft Teams (2017)"), (r"\bzoom\b", 2013, "Zoom (2013)"),
    (r"\bslack\b", 2013, "Slack (2013)"), (r"\bdocker\b", 2013, "Docker (2013)"), (r"kubernetes|\bk8s\b", 2014, "Kubernetes (2014)"),
    (r"\breact\b|react\.?js", 2013, "React (2013)"), (r"\bvue\.?js\b|\bvue\b", 2014, "Vue.js (2014)"),
    (r"typescript", 2012, "TypeScript (2012)"), (r"\bswift\b", 2014, "Swift (2014)"), (r"flutter", 2017, "Flutter (2017)"),
    (r"\brust\b", 2015, "Rust 1.0 (2015)"), (r"kotlin", 2016, "Kotlin 1.0 (2016)"), (r"node\.?js", 2009, "Node.js (2009)"),
    (r"\bgolang\b|\bgo\b(?= ?(lang|developer|développeur))", 2009, "Go (2009)"), (r"tensorflow", 2015, "TensorFlow (2015)"),
    (r"pytorch", 2016, "PyTorch (2016)"), (r"figma", 2016, "Figma (2016)"), (r"tailwind", 2017, "Tailwind CSS (2017)"),
    (r"tiktok", 2017, "TikTok (2017)"), (r"instagram", 2010, "Instagram (2010)"), (r"snapchat", 2011, "Snapchat (2011)"),
    (r"whatsapp", 2009, "WhatsApp (2009)"), (r"\bgithub\b", 2008, "GitHub (2008)"), (r"android", 2008, "Android (2008)"),
    (r"iphone|\bios\b", 2007, "iPhone (2007)"), (r"bitcoin|blockchain|crypto", 2009, "Bitcoin (2009)"),
    (r"\bcloud\b|aws|azure|google cloud", 2008, "cloud computing (2006–2010)"), (r"data scien", 2012, "« data scientist » (vers 2012)"),
    (r"t[ée]l[ée]travail|remote|full[- ]remote", 2020, "télétravail généralisé (2020)"), (r"rgpd|gdpr", 2018, "RGPD (2018)"),
    (r"scrum master|\bagile\b", 2010, "méthodes agiles répandues (vers 2010)"), (r"devops", 2010, "DevOps (2009–2010)"),
]


def era_template(year: int, lang: str) -> dict[str, Any]:
    entry = next(e for e in ERAS if year <= e["until"])
    return entry["fr" if lang == "fr" else "en"]


def anachronisms(text: str, year: int, lang: str) -> list[dict[str, str]]:
    """Tools and terms of the CV that did not exist (or were not common) yet in `year`."""
    out, low = [], strip_accents(text.lower())
    for pattern, since, label in TOOLS:
        if year >= since:
            continue
        m = re.search(strip_accents(pattern), low)
        if m:
            original = text[m.start():m.end()] if len(text) == len(low) else m.group(0)
            out.append({"original": original, "period": "—", "why": (f"{label} : n'existait pas encore en {year}" if lang == "fr"
                                                                  else f"{label}: did not exist yet in {year}")})
    if era(year) != "past":  # the imagined future has no anachronisms, only projections
        return out
    _, words = rule_rewrite(text, year, lang)
    return out +[w for w in words if w["original"].lower() not in {o["original"].lower() for o in out}]


def year_records(year: int, k: int = 6) -> list[dict[str, Any]]:
    """Records of that year (and the two before) most useful for a CV: technology, AI, economy, education."""
    useful = {"science_technology", "artificial_intelligence", "economy", "education", "international_organizations"}
    kb = get_kb()
    events = [e for e in kb.events if year - 2 <= e.start_date.year <= year and e.category.value in useful]
    events.sort(key=lambda e: (e.start_date.year != year, not e.is_fact, -e.start_date.toordinal()))
    return [{**e.citation(), "title_fr": e.title_fr, "category": e.category.value} for e in events[:k]]


# ----------------------------------------------------------------------------------------------- deterministic
_HEADING = re.compile(r"^\s*(#{1,4}\s*)?([A-ZÀ-Ý][^\n]{1,40}|[A-ZÀ-Ý ]{3,40})\s*:?\s*$")
_SECTION_KEYS = {
    "profile": r"profil|r[ée]sum[ée]|about|summary|objectif|en bref|objective",
    "skills": r"comp[ée]tences|skills|informatique|outils|tools|technolog",
    "experience": r"exp[ée]rience|emploi|parcours|path|work|career|postes",
    "projects": r"projets?|projects?|r[ée]alisations|achievements",
    "education": r"formation|[ée]tudes|dipl[ôo]mes|education|certification|apprentissage|learning",
    "languages": r"langues?|languages?",
    "interests": r"loisirs|centres? d.int[ée]r[êe]t|interests|hobbies",
}
_TEMPLATE_KEYS = ["profile", "skills", "experience", "projects", "education", "languages", "interests"]


def split_sections(text: str) -> tuple[str, dict[str, str]]:
    """(header lines before the first section, {section key: body})."""
    head, sections, current, buf = [], {}, None, []
    for line in text.splitlines():
        m = _HEADING.match(line)
        key = None
        if m and len(line.strip()) <= 45:
            low = strip_accents(m.group(2).lower())
            key = next((k for k, pattern in _SECTION_KEYS.items() if re.search(strip_accents(pattern), low)), None)
        if key:
            if current:
                sections[current] = (sections.get(current, "") + "\n" + "\n".join(buf)).strip()
            current, buf = key, []
        elif current:
            buf.append(line)
        else:
            head.append(line)
    if current:
        sections[current] = (sections.get(current, "") + "\n" + "\n".join(buf)).strip()
    return "\n".join(head).strip(), sections


def rule_resume(text: str, year: int, lang: str) -> str:
    """Reorder and rename the CV sections with the era's template, replacing period words."""
    template = era_template(year, lang)
    rewritten, _ = rule_rewrite(text, year, lang)
    for pattern, since, _label in TOOLS:  # drop tools that did not exist yet (they are listed as anachronisms)
        if year < since:
            rewritten = re.sub(rf"(,\s*)?\b(?:{pattern})\b(\s*,)?",
                               lambda m: ", " if m.group(1) and m.group(2) else "", rewritten, flags=re.IGNORECASE)
    head, sections = split_sections(rewritten)
    lines = [ln.strip() for ln in head.splitlines() if ln.strip()]
    head = "\n\n".join([f"# {lines[0]}", *lines[1:]]) if lines else ""
    if not sections:
        return rewritten
    names = dict(zip(_TEMPLATE_KEYS, _section_names(template["sections"])))
    order = (["profile", "experience", "education", "languages", "skills", "interests", "projects"] if year <= 2012 else
             ["profile", "skills", "experience", "projects", "education", "languages", "interests"])
    parts = [head] if head else []
    for key in order:
        if sections.get(key):
            parts.append(f"## {names.get(key, key.title())}\n{sections[key]}")
    return "\n\n".join(parts)


def _section_names(names: list[str]) -> list[str]:
    """Map the era's section titles onto the template keys (profile, skills, experience, projects, education, …)."""
    by_key: dict[str, str] = {}
    for name in names:
        low = strip_accents(name.lower())
        for key, pattern in _SECTION_KEYS.items():
            if key not in by_key and re.search(strip_accents(pattern), low):
                by_key[key] = name
                break
    by_key.setdefault("profile", names[0])
    return [by_key.get(k, k.title()) for k in _TEMPLATE_KEYS]


# ----------------------------------------------------------------------------------------------- LLM
class Rec(BaseModel):
    title: str
    detail: str
    priority: str = Field(description="high, medium or low")


class Word(BaseModel):
    original: str
    period: str
    why: str = ""


class ResumeLLM(BaseModel):
    resume: str = Field(description="the full CV rewritten in Markdown, sections as '## Title'")
    anachronisms: list[Word] = Field(default_factory=list)
    recommendations: list[Rec] = Field(default_factory=list)
    note: str = Field(default="", description="one sentence on what a CV looked like in that year")


async def adapt(filename: str, text: str, year: int, provider: LLMProvider, language: str | None = None) -> dict[str, Any]:
    lang = language or detect_language(text)
    fr = lang == "fr"
    period = era(year)
    template = era_template(year, lang)
    style = style_for(year, lang)
    records = year_records(year)
    found = anachronisms(text, year, lang)
    resume = rule_resume(text, year, lang)
    recommendations = [{"title": a, "detail": "", "priority": "medium"} for a in template["advice"]]
    for r in records[:2]:
        title = (r.get("title_fr") if fr and r.get("title_fr") else r["title"])
        recommendations.append({
            "title": (f"Valoriser ce qui compte en {year} : {title}" if fr else f"Show what matters in {year}: {title}"),
            "detail": (f"Si votre parcours s'y rattache, mentionnez-le [K:{r['id']}]." if fr
                       else f"If your background relates to it, mention it [K:{r['id']}]."), "priority": "low"})
    if found:
        recommendations.insert(0, {
            "title": "Retirer les anachronismes" if fr else "Remove anachronisms",
            "detail": ", ".join(a["original"] for a in found[:6]), "priority": "high"})
    note, mode, warnings = "", "heuristic", []
    if not provider.is_mock:
        horizon = (f"{year} is in the future: imagine plausible CV conventions, label nothing as certain." if period == "imagined"
                   else f"Respect what existed in {year}: tools, job titles and terms that appeared later are anachronisms.")
        payload = {"year": year, "format": template, "register": style["guide"] if style else "neutral, professional",
                   "detected_anachronisms": found, "records_of_the_year": [
                       {"id": f"K:{r['id']}", "date": r["date"], "title": r["title"], "status": r["status"]} for r in records]}
        try:
            result = await provider.complete(
                [{"role": "system", "content": system_prompt(
                    f"You adapt a CV to the format and vocabulary expected in {year}. {horizon} Rewrite the whole CV in "
                    "Markdown with the sections and conventions of the given format, in the CV's language. Use ONLY the "
                    "person's information: never invent jobs, dates, degrees, figures or skills; where a section has no "
                    "content, omit it. Replace anachronistic tools and terms with their period equivalent, or drop them, "
                    "and list them in `anachronisms`. `recommendations`: 3 to 6 concrete improvements for a CV sent in "
                    f"{year}, grounded in the format and the records of the year (cite ids like [K:EVT-...] when used). "
                    "Never include personal data that is not in the CV.", lang)},
                 {"role": "user", "content": f"FORMAT AND CONTEXT (JSON):\n{json.dumps(payload, ensure_ascii=False)}\n\n"
                                             + wrap_document("cv", filename, text, 16000)}],
                schema=ResumeLLM, max_tokens=6000)
            data = result.data or {}
            resume = (data.get("resume") or resume).strip()
            found = [w for w in data.get("anachronisms", []) if w.get("original")] or found
            recommendations = [r for r in data.get("recommendations", []) if r.get("title")] or recommendations
            note, mode = data.get("note", ""), "llm"
        except LLMError as exc:
            warnings.append(f"LLM unavailable ({exc.code}): {exc.user_message} The rule-based adaptation was used.")
            mode = "heuristic_fallback"
    return {
        "document": filename, "year": year, "era": period, "language": lang, "format": template,
        "style": {k: v for k, v in style.items() if k != "guide"} if style else None,
        "original": text, "resume": resume, "anachronisms": found, "recommendations": recommendations,
        "records": records, "note": note, "mode": mode, "warnings": warnings,
    }
