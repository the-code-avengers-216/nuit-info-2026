"""Period rewriting: say a text the way it would have been written in a given year (2006–2046).

* `parse_period_request` splits "Réécris comme en 2008 : <texte>" into the year and the text.
* With an LLM, the Writing agent rewrites the whole text (vocabulary, technologies, expressions, tone).
* Without one, `rule_rewrite` replaces anachronistic terms from a small dated lexicon and explains each change.
Years after 2026 are imagined projections and are always labelled as such.
"""
from __future__ import annotations

import re
from typing import Any

from app.core.text import strip_accents

PRESENT_YEAR = 2026
YEAR_RE = re.compile(r"\b((?:19|20)\d{2})\b")

# "Réécris ce texte en 2008", or a writing verb + a style marker: "écris comme on parlait en 2010".
_STRONG_VERB = re.compile(r"\b(reformul\w*|reecri\w*|rewrit\w*|rephras\w*|reword\w*|traduis\w*|translat\w*|transpos\w*)\b")
_WEAK_VERB = re.compile(r"\b(ecri\w*|redige\w*|adapte\w*|transforme\w*|raconte\w*|dis|parle\w*|write|adapt|turn|tell|say|speak)\b")
_MARKER = re.compile(
    r"\b(comme (en|si|on|dans|a l)|style|langage|langue|vocabulaire|epoque|a la (maniere|facon)|annees|argot|jargon|"
    r"as if|as in|like in|like it|the way|in the style|language|vocabulary|era|speech|slang)\b")


def split_instruction(request: str) -> tuple[str, str | None]:
    """('instruction', 'text to rewrite' | None)."""
    m = re.search(r"[«“\"]([^»”\"]{12,})[»”\"]", request)
    if m:
        return (request[: m.start()] + request[m.end():]).strip(), m.group(1).strip()
    if ":" in request:
        head, tail = request.split(":", 1)
        if tail.strip() and len(head) <= 200:
            return head.strip(), tail.strip()
    lines = request.strip().split("\n", 1)
    if len(lines) == 2 and lines[1].strip():
        return lines[0].strip(), lines[1].strip()
    return request.strip(), None


def parse_period_request(request: str) -> tuple[int | None, str | None]:
    """Year asked in the instruction (not in the text to rewrite) and the text itself, if any."""
    instruction, text = split_instruction(request)
    years = [int(y) for y in YEAR_RE.findall(instruction)]
    return (years[0] if years else None), text


def is_period_request(request: str) -> bool:
    instruction, _ = split_instruction(request)
    low = strip_accents(instruction.lower())
    m = YEAR_RE.search(low)
    if not m or re.search(r"\b(rapport|report|synthese|resum\w*|summar\w*)\b", low):
        return False
    year = m.group(1)
    if _STRONG_VERB.search(low) and (_MARKER.search(low) or re.search(rf"\b(en|in|de|of|from|d'|annee|year)\s*{year}\b", low)):
        return True
    return bool(_WEAK_VERB.search(low) and _MARKER.search(low))


def era(year: int) -> str:
    return "past" if year < PRESENT_YEAR else "present" if year == PRESENT_YEAR else "imagined"


# ----------------------------------------------------------------------------------------------- lexicon
# Each entry: regex (optional plural group `s`, optional verb ending `end`) and dated replacements
# (year from which the modern wording applies, replacement or None = keep, why). Replacements keep the gender of
# the replaced word so French articles stay correct. Anything after 2026 is an imagined projection.
Entry = tuple[str, list[tuple[int, str | None, str]]]
KEEP = 9999

LEXICON: dict[str, list[Entry]] = {
    "fr": [
        (r"\bsmartphone(?P<s>s)?\b", [
            (2007, "téléphone{s} portable{s}", "Avant l'iPhone (2007), on parlait de téléphone portable."),
            (2011, "téléphone{s} tactile{s}", "Les premiers smartphones étaient présentés comme « tactiles »."),
            (2033, None, ""), (KEEP, "assistant{s} connecté{s}", "Projection imaginée : l'écran de poche laisse place à des assistants portés.")]),
        (r"\b(?:les )?r[ée]seaux sociaux\b", [
            (2008, "les blogs et les forums", "Avant l'essor de Facebook en France (2008), on échangeait sur les blogs et les forums."),
            (2010, "MySpace et Facebook", "Les deux grands réseaux de la fin des années 2000."),
            (2014, "Facebook et Twitter", "Les deux grands réseaux du début des années 2010."),
            (2036, None, ""), (KEEP, "les espaces sociaux immersifs", "Projection imaginée.")]),
        (r"\bvisio(?:conf[ée]rence)?(?P<s>s)?\b|\bappel(?P<s2>s)? vid[ée]o\b", [
            (2010, "conversation{s} MSN avec webcam", "MSN Messenger et la webcam servaient d'appel vidéo."),
            (2020, "conversation{s} Skype", "Skype était la référence avant la généralisation de la visio en 2020."),
            (2035, None, ""), (KEEP, "réunion{s} en hologramme", "Projection imaginée.")]),
        (r"\b(?:zoom|teams|google meet)\b", [
            (2010, "MSN", "On se voyait par webcam sur MSN Messenger."),
            (2020, "Skype", "Zoom et Teams se généralisent en 2020."), (KEEP, None, "")]),
        (r"\bt[ée]l[ée]travail\b", [(2020, "travail à domicile", "Le mot « télétravail » s'impose avec les confinements de 2020."), (KEEP, None, "")]),
        (r"\bt[ée]l[ée]travaill(?P<end>e|es|ent|er|ons|ez|é|ais|ait|aient)\b", [
            (2020, "travaill{end} à domicile", "Le mot « télétravail » s'impose avec les confinements de 2020."), (KEEP, None, "")]),
        (r"\bchatgpt\b", [
            (2016, "Google", "Avant les assistants IA, on cherchait sur Google."),
            (2022, "Siri", "Les assistants vocaux précèdent ChatGPT (novembre 2022)."),
            (2030, None, ""), (KEEP, "mon agent IA", "Projection imaginée : des agents qui agissent pour nous.")]),
        (r"\b(?:l['’])?ia g[ée]n[ée]rative\b", [
            (2016, "les moteurs de recherche", "Avant l'IA générative, on cherchait l'information soi-même."),
            (2022, "les assistants vocaux", "Siri, Alexa et Google Assistant précèdent l'IA générative grand public."),
            (2030, None, ""), (KEEP, "les agents IA personnels", "Projection imaginée.")]),
        (r"\bchatbot(?P<s>s)?\b|\bassistant(?P<s2>s)? IA\b", [
            (2016, "moteur{s} de recherche", "Avant les assistants IA, on cherchait sur un moteur de recherche."),
            (2022, "assistant{s} vocal{s}", "Siri, Alexa et Google Assistant précèdent ChatGPT (2022)."),
            (2030, None, ""), (KEEP, "agent{s} IA personnel{s}", "Projection imaginée.")]),
        (r"\ben streaming\b", [(2010, "en téléchargement", "Avant le streaming, on téléchargeait films et musique."), (KEEP, None, "")]),
        (r"\bnetflix\b", [(2014, "un DVD", "Netflix n'arrive en France qu'en 2014."), (KEEP, None, "")]),
        (r"\bdans le cloud\b", [(2010, "sur une clé USB", "Avant le « cloud », on transportait ses fichiers sur clé USB."), (KEEP, None, "")]),
        (r"\bsur whatsapp\b", [(2012, "par SMS", "On s'envoyait des SMS (« textos »)."), (KEEP, None, "")]),
        (r"\bwhatsapp\b", [(2012, "SMS", "On s'envoyait des SMS (« textos »)."), (KEEP, None, "")]),
        (r"\binfluenceur(?P<s>s)?\b", [(2014, "blogueur{s}", "On parlait de blogueurs avant les influenceurs."), (KEEP, None, "")]),
        (r"\binfluenceuse(?P<s>s)?\b", [(2014, "blogueuse{s}", "On parlait de blogueuses avant les influenceuses."), (KEEP, None, "")]),
        (r"\bselfie(?P<s>s)?\b", [(2013, "autoportrait{s} pris à bout de bras", "« Selfie » n'entre dans l'usage que vers 2013."), (KEEP, None, "")]),
        (r"\btrottinette(?P<s>s)? [ée]lectrique(?P<s2>s)?\b", [
            (2017, "trottinette{s}", "Les trottinettes électriques en libre-service n'arrivent qu'en 2017-2018."), (KEEP, None, "")]),
        (r"\bvoiture(?P<s>s)? [ée]lectrique(?P<s2>s)?\b", [
            (2010, "voiture{s} hybride{s}", "La Prius hybride était le symbole de la voiture « verte »."),
            (2036, None, ""), (KEEP, "voiture{s} autonome{s}", "Projection imaginée.")]),
        (r"\btablette(?P<s>s)?(?: tactile(?P<s2>s)?)?\b", [(2010, "liseuse{s}", "L'iPad ne sort qu'en 2010 ; la liseuse Kindle date de 2007."), (KEEP, None, "")]),
        (r"\b5G\b", [(2012, "3G", "La 4G n'arrive en France que fin 2012."), (2020, "4G", "La 5G est lancée en France fin 2020."),
                    (2032, None, ""), (KEEP, "6G", "Projection imaginée.")]),
        (r"\bfake news\b", [(2016, "rumeurs", "L'expression « fake news » se répand en 2016."), (KEEP, None, "")]),
        (r"\b(?:le )?m[ée]tavers\b", [(2021, "Second Life", "Le monde virtuel à la mode avant le « métavers » (2021)."), (KEEP, None, "")]),
        (r"\btiktok\b", [(2018, "YouTube", "TikTok ne se diffuse hors de Chine qu'à partir de 2018."), (KEEP, None, "")]),
        (r"\binstagram\b", [(2010, "Facebook", "Instagram est lancé en 2010."), (KEEP, None, "")]),
    ],
    "en": [
        (r"\bsmartphone(?P<s>s)?\b", [
            (2007, "cell phone{s}", "Before the iPhone (2007) people said cell phone."),
            (2011, "touchscreen phone{s}", "Early smartphones were sold as touchscreen phones."),
            (2033, None, ""), (KEEP, "wearable assistant{s}", "Imagined projection: pocket screens give way to worn assistants.")]),
        (r"\bsocial media\b", [
            (2008, "blogs and forums", "Before Facebook went mainstream, people used blogs and forums."),
            (2010, "MySpace and Facebook", "The two big networks of the late 2000s."),
            (2014, "Facebook and Twitter", "The two big networks of the early 2010s."),
            (2036, None, ""), (KEEP, "immersive social spaces", "Imagined projection.")]),
        (r"\bvideo ?call(?P<s>s)?\b", [
            (2010, "webcam chat{s} on MSN", "MSN Messenger with a webcam served as a video call."),
            (2020, "Skype call{s}", "Skype was the reference before video calls went mainstream in 2020."),
            (2035, None, ""), (KEEP, "hologram meeting{s}", "Imagined projection.")]),
        (r"\b(?:zoom|teams|google meet)\b", [(2010, "MSN", "People video-chatted on MSN Messenger."),
                                            (2020, "Skype", "Zoom and Teams went mainstream in 2020."), (KEEP, None, "")]),
        (r"\bremote work\b", [(2020, "working from home", "'Remote work' became the norm with the 2020 lockdowns."), (KEEP, None, "")]),
        (r"\bchatgpt\b", [(2016, "Google", "Before AI assistants, people searched on Google."),
                          (2022, "Siri", "Voice assistants came before ChatGPT (November 2022)."),
                          (2030, None, ""), (KEEP, "my AI agent", "Imagined projection: agents acting on our behalf.")]),
        (r"\bgenerative ai\b", [(2016, "search engines", "Before generative AI, people looked things up themselves."),
                                (2022, "voice assistants", "Siri, Alexa and Google Assistant came first."),
                                (2030, None, ""), (KEEP, "personal AI agents", "Imagined projection.")]),
        (r"\bchatbot(?P<s>s)?\b|\bai assistant(?P<s2>s)?\b", [
            (2016, "search engine{s}", "Before AI assistants, people used a search engine."),
            (2022, "voice assistant{s}", "Siri, Alexa and Google Assistant came before ChatGPT (2022)."),
            (2030, None, ""), (KEEP, "personal AI agent{s}", "Imagined projection.")]),
        (r"\bstreaming\b", [(2010, "downloading", "Before streaming, films and music were downloaded."), (KEEP, None, "")]),
        (r"\bnetflix\b", [(2010, "a DVD", "Netflix streaming only spread in the early 2010s."), (KEEP, None, "")]),
        (r"\bin the cloud\b", [(2010, "on a USB stick", "Before the cloud, files travelled on USB sticks."), (KEEP, None, "")]),
        (r"\bon whatsapp\b", [(2012, "by text", "People sent SMS text messages."), (KEEP, None, "")]),
        (r"\bwhatsapp\b", [(2012, "SMS", "People sent SMS text messages."), (KEEP, None, "")]),
        (r"\binfluencer(?P<s>s)?\b", [(2014, "blogger{s}", "Bloggers came before influencers."), (KEEP, None, "")]),
        (r"\bselfie(?P<s>s)?\b", [(2013, "arm's-length photo{s}", "'Selfie' only became common around 2013."), (KEEP, None, "")]),
        (r"\be-?scooter(?P<s>s)?\b|\belectric scooter(?P<s2>s)?\b", [(2017, "bike{s}", "Shared e-scooters only spread from 2017."), (KEEP, None, "")]),
        (r"\belectric car(?P<s>s)?\b", [(2010, "hybrid car{s}", "The hybrid Prius was the symbol of the 'green' car."),
                                        (2036, None, ""), (KEEP, "self-driving car{s}", "Imagined projection.")]),
        (r"\btablet(?P<s>s)?\b", [(2010, "laptop{s}", "The iPad only came out in 2010."), (KEEP, None, "")]),
        (r"\bapp(?P<s>s)?\b", [(2008, "program{s}", "'Apps' arrived with the App Store (2008)."), (KEEP, None, "")]),
        (r"\b5G\b", [(2012, "3G", "4G only spread from 2012."), (2020, "4G", "5G launched widely around 2020."),
                    (2032, None, ""), (KEEP, "6G", "Imagined projection.")]),
        (r"\bfake news\b", [(2016, "rumors", "'Fake news' only spread as an expression in 2016."), (KEEP, None, "")]),
        (r"\b(?:the )?metaverse\b", [(2021, "Second Life", "The fashionable virtual world before the 'metaverse' (2021)."), (KEEP, None, "")]),
        (r"\btiktok\b", [(2018, "YouTube", "TikTok only spread outside China from 2018."), (KEEP, None, "")]),
        (r"\binstagram\b", [(2010, "Facebook", "Instagram launched in 2010."), (KEEP, None, "")]),
    ],
}


def _fill(template: str, m: re.Match) -> str:
    groups = m.groupdict()
    out = template.replace("{s}", "s" if (groups.get("s") or groups.get("s2")) else "")
    out = out.replace("{end}", groups.get("end") or "")
    at_sentence_start = re.search(r"(^|[.!?…]\s+)$", m.string[: m.start()]) is not None
    if at_sentence_start and out[:1].islower():
        out = out[0].upper() + out[1:]
    return out


def rule_rewrite(text: str, year: int, lang: str) -> tuple[str, list[dict[str, str]]]:
    """Replace terms that did not exist (or were said differently) in `year`. Returns the text and the changes."""
    vocabulary: list[dict[str, str]] = []
    out = text
    for pattern, periods in LEXICON["fr" if lang == "fr" else "en"]:
        repl, why = next(((c, r) for until, c, r in periods if year < until), (None, ""))
        if not repl:
            continue
        regex = re.compile(pattern, re.IGNORECASE)
        found = regex.search(out)
        if not found:
            continue
        vocabulary.append({"original": found.group(0), "period": _fill(repl, found), "why": why})
        out = regex.sub(lambda m, r=repl: _fill(r, m), out)
    return out, vocabulary


def year_context(kb, year: int, k: int = 5) -> list[dict[str, Any]]:  # noqa: ANN001
    """A few knowledge-base records of that year, to anchor the rewrite in its time (facts first)."""
    events = [e for e in kb.events if e.start_date.year == year]
    events.sort(key=lambda e: (not e.is_fact, e.start_date))
    return [{**e.citation(), "title_fr": e.title_fr} for e in events[:k]]
