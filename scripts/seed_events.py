"""Amorçage des événements du 6 déc. 2026, rédigés à la main en attendant le premier run.

Ils passent par les MÊMES contrôles par code que la sortie des agents :
calculs via safe_eval, chiffres ancrés, références existantes. Le script échoue sinon.
Le premier run du pipeline remplace ce fichier.
    python -m scripts.seed_events
"""
from __future__ import annotations

import json
from pathlib import Path

from pipeline.checks import extract_numbers, numbers_grounded, unknown_refs
from pipeline.data_layer import safe_eval

ROOT = Path(__file__).resolve().parents[1]
DATA = json.loads((ROOT / "site/data/copper.json").read_text(encoding="utf-8"))
DP = {d["id"]: d for d in DATA["datapoints"]}


def ev(url, domain, origin, quote):
    return {"url": url, "domain": domain, "origin": origin, "quote": quote, "match_score": 100.0}


EVENTS = [
 {
  "event": {"id": "E-reko-diq", "commodity": "copper", "title": "Attaque et prise d'otages sur le camp de Reko Diq (Pakistan)",
            "date": "2026-12-04", "site_id": "reko-diq", "country_iso": "586", "lat": 29.08, "lon": 62.05, "status": "confirme"},
  "facts": [
   {"id": "F1", "status": "confirme",
    "claim": "Des militants ont attaqué un camp du projet Reko Diq de Barrick et pris plusieurs personnes en otage, dont des étrangers.",
    "evidence": [
     ev("https://www.ctvnews.ca/business/article/militants-take-hostages-at-canadian-miner-barricks-project-in-pakistan/", "ctvnews.ca", "reuters",
        "took several people hostage, including foreign nationals"),
     ev("https://www.devdiscourse.com/article/international/4016881-militants-take-hostages-at-barrick-mining-project-in-pakistan", "devdiscourse.com", "reuters",
        "Barrick Mining confirmed an attack at its Reko Diq project in Pakistan"),
     ev("https://www.trtworld.com/article/24d30bab2c94", "trtworld.com", "trtworld.com",
        "attacked a camp at Barrick Mining's Reko Diq copper-gold project")]},
   {"id": "F2", "status": "confirme",
    "claim": "Le projet n'est pas encore en production : le premier cuivre était attendu en 2028.",
    "evidence": [
     ev("https://www.arabnews.pk/node/2638618", "arabnews.pk", "arabnews.pk", "expected to begin production in 2028"),
     ev("https://profit.pakistantoday.com.pk/2026/02/18/pakistan-reassures-barrick-gold-on-reko-diq-project-security-amid-recent-attacks-in-balochistan",
        "profit.pakistantoday.com.pk", "profit.pakistantoday.com.pk", "is expected to begin production in 2028")]},
   {"id": "F3", "status": "source_unique",
    "claim": "Barrick avait déjà ralenti le développement et repoussé les travaux clés vers mi-2027 en raison de la sécurité.",
    "evidence": [ev("https://www.mining.com/pakistan-separatists-unravel-barricks-reko-diq-plans/", "mining.com", "mining.com",
                    "pushing key work towards mid-2027 as security conditions deteriorate")]},
   {"id": "F4", "status": "source_unique",
    "claim": "Le plan minier prévoit environ 37 ans de production et environ 13,1 Mt de cuivre sur la durée de vie.",
    "evidence": [ev("https://en.dailypakistan.com.pk/?p=343209", "dailypakistan.com.pk", "dailypakistan.com.pk",
                    "around 37 years of production, with previous estimates pointing to approximately 13.1 million tonnes")]},
  ],
  "calculations": [
   {"id": "C1", "label": "Production moyenne annuelle de Reko Diq sur la durée de vie", "formula": "13.1 * 1000 / 37", "unit": "kt/an"},
   {"id": "C2", "label": "Part dans la production minière mondiale 2025e", "formula": "C1 / 23000 * 100", "unit": "%"},
  ],
  "summary": {"title": "Attaque et prise d'otages sur le camp de Reko Diq (Pakistan)", "bullets": [
   "Des militants ont attaqué un camp du projet cuivre-or Reko Diq de Barrick au Balouchistan et pris plusieurs personnes en otage, dont des ressortissants étrangers. [F1]",
   "Reko Diq n'est pas une mine en activité : le premier cuivre était prévu pour 2028. [F2]",
   "Barrick avait déjà ralenti le chantier et repoussé les travaux clés vers mi-2027 pour raisons de sécurité, selon MINING.COM. [F3]"]},
  "analysis": {"impact_direction": "haussier", "horizon": "long terme", "confidence": 0.6, "sections": [
   {"key": "quoi", "title": "Que s'est-il passé ?",
    "text": "Un incident de sécurité sur un projet en développement, pas sur une mine en production [F1] [F2]. Le maillon touché est le pipeline de nouvelle offre, pas l'offre actuelle. Plusieurs sites ont présenté l'événement comme un arrêt de mine : c'est inexact."},
   {"key": "ampleur", "title": "Quelle ampleur ?",
    "text": "Offre retirée à court terme : nulle [F2]. À plein régime, le projet représenterait en moyenne {C1} kt par an [C1] [F4], soit environ {C2} % de la production minière mondiale 2025e [C2] [D1]."},
   {"key": "duree", "title": "Combien de temps ?",
    "text": "Le calendrier était déjà glissant [F3]. Hypothèse : l'attaque rend plus probable un report du premier cuivre au-delà de 2028, ce qui décale cette offre à la fin de la décennie."},
   {"key": "substitution", "title": "Substitution ?",
    "text": "Aucun besoin de substitution immédiat. Le vrai sujet est le stock de projets : chaque projet retardé réduit la marge de sécurité de l'offre future. Hypothèse : d'autres projets en zone à risque subiront une hausse de leur coût de capital."},
   {"key": "prix_risque", "title": "Prix et risque",
    "text": "Effet sur le prix spot probablement négligeable, faute d'offre retirée [F2]. L'effet joue sur la partie longue de la courbe : un pipeline plus incertain soutient les contrats lointains. À surveiller : les annonces de Barrick sur la revue de sécurité [F3] et la prime de risque pays sur le financement du projet."}]},
 },
 {
  "event": {"id": "E-los-chancas", "commodity": "copper", "title": "Los Chancas (Pérou) bloqué par des mineurs illégaux",
            "date": "2026-12-03", "site_id": "los-chancas", "country_iso": "604", "lat": -14.15, "lon": -73.13, "status": "confirme"},
  "facts": [
   {"id": "F1", "status": "confirme",
    "claim": "Environ 250 mineurs illégaux occupent la concession de Los Chancas, ce qui empêche le lancement de la construction.",
    "evidence": [
     ev("https://www.kitco.com/news/off-the-wire/2026-12-03/southern-copper-says-perus-los-chancas-start-hinges-removal-illegal", "kitco.com", "reuters",
        "about 250 illegal miners are operating inside the Los Chancas concession"),
     ev("https://news.metal.com/newscontent/77WJAN6N7IGYLK52UM22WGZNSOR4QGUGZLOKHWA-southern-copper-los-chancas-blocked-by-illegal-miners", "news.metal.com", "news.metal.com",
        "approximately 250 illegal miners occupy the Los Chancas concession")]},
   {"id": "F2", "status": "confirme",
    "claim": "Le projet est conçu pour produire environ 130 000 t de cuivre par an.",
    "evidence": [
     ev("https://mining.com/?p=1123460", "mining.com", "mining.com", "Los Chancas would produce some 130,000 tons of copper a year"),
     ev("https://gestion.pe/economia/en-las-montanas-de-peru-el-auge-de-la-mineria-artesanal-frustra-plan-de-gigante-del-cobre-noticia/", "gestion.pe", "gestion.pe",
        "producir en Los Chancas unas 130,000 toneladas anuales de cobre")]},
   {"id": "F3", "status": "source_unique",
    "claim": "Le blocage pourrait repousser la construction à fin 2028 ou 2029.",
    "evidence": [ev("https://finimize.com/content/illegal-miners-put-southern-coppers-peru-project-on-pause", "finimize.com", "reuters",
                    "could delay construction to late 2028 or 2029")]},
  ],
  "calculations": [
   {"id": "C1", "label": "Capacité de Los Chancas / production minière mondiale 2025e", "formula": "130000 / 1000 / 23000 * 100", "unit": "%"},
   {"id": "C2", "label": "Capacité de Los Chancas / production minière du Pérou 2025e", "formula": "130000 / 1000 / 2700 * 100", "unit": "%"},
  ],
  "summary": {"title": "Los Chancas (Pérou) bloqué par des mineurs illégaux", "bullets": [
   "Environ 250 mineurs illégaux occupent la concession de Los Chancas (Southern Copper, région d'Apurímac), qui ne peut pas entrer en construction. [F1]",
   "Le projet est dimensionné pour environ 130 000 t de cuivre par an. [F2]",
   "Selon Finimize, qui reprend Reuters, la construction pourrait glisser à fin 2028 ou 2029. [F3]"]},
  "analysis": {"impact_direction": "haussier", "horizon": "long terme", "confidence": 0.55, "sections": [
   {"key": "quoi", "title": "Que s'est-il passé ?",
    "text": "Un conflit foncier avec l'exploitation minière artisanale bloque un projet avant construction [F1]. Maillon touché : nouvelle offre minière, pas l'offre actuelle."},
   {"key": "ampleur", "title": "Quelle ampleur ?",
    "text": "La capacité prévue [F2] équivaut à {C1} % de la production minière mondiale 2025e [C1] [D1] et à {C2} % de celle du Pérou [C2] [D37]."},
   {"key": "duree", "title": "Combien de temps ?",
    "text": "Long terme : la construction pourrait glisser à fin 2028 ou 2029 [F3], information en source unique. Hypothèse : pas de production avant la fin de la décennie."},
   {"key": "substitution", "title": "Substitution ?",
    "text": "Pas d'effet sur l'offre actuelle. Le signal plus large concerne le Pérou, 11,74 % de l'offre minière mondiale [D38] : l'essor de la mine artisanale y freine les nouveaux projets."},
   {"key": "prix_risque", "title": "Prix et risque",
    "text": "Pas d'effet sur le prix spot. Comme pour Reko Diq, l'effet porte sur l'offre future et la partie longue de la courbe. À surveiller : l'évacuation effective du site et la reprise des études environnementales."}]},
 },
]


def build():
    out = []
    for e in EVENTS:
        allowed = {d["value"] for d in DP.values()}
        for d in DP.values():
            allowed |= set(extract_numbers(d["label"]))
        for f in e["facts"]:
            for x in f["evidence"]:
                allowed |= set(extract_numbers(x["quote"]))
        computed, env = [], {}
        for c in e["calculations"]:
            formula = c["formula"]
            for k, v in env.items():
                formula = formula.replace(k, repr(v))
            val = round(safe_eval(formula, allowed), 2)
            env[c["id"]] = val
            allowed.add(val)
            computed.append({**c, "value": val, "source_label": "Calcul (code)", "source_url": ""})
        known = {f["id"] for f in e["facts"]} | set(DP) | {c["id"] for c in e["calculations"]}
        texts = e["summary"]["bullets"] + [s["text"] for s in e["analysis"]["sections"]]
        for s in e["analysis"]["sections"]:
            for k, v in env.items():
                s["text"] = s["text"].replace("{" + k + "}", f"{v:g}".replace(".", ","))
        texts = e["summary"]["bullets"] + [s["text"] for s in e["analysis"]["sections"]]
        bad = [n for t in texts for n in numbers_grounded(t, allowed)]
        refs = [r for t in texts for r in unknown_refs(t, known)]
        assert not bad and not refs, (e["event"]["id"], bad, refs)
        out.append({"event": e["event"], "summary": {"event_id": e["event"]["id"], **e["summary"]},
                    "analysis": {"event_id": e["event"]["id"], **e["analysis"]}, "computed": computed,
                    "facts": e["facts"], "analysis_withheld_reason": None,
                    "control": {"passed": True, "issues": [], "ungrounded_numbers": [], "unknown_refs": [],
                                "needs_human_review": True, "checked_at": "2026-12-06T17:00:00+00:00"},
                    "seed": True})
    (ROOT / "site/data/copper-events.json").write_text(json.dumps(
        {"updated": "2026-12-06T17:00:00+00:00", "seed": True, "events": out,
         "market": {"label": "Plus haut 2026 du cuivre LME (cash)", "value": 14850, "unit": "$/t", "date": "2026-08-17",
                    "url": "https://www.spglobal.com/energy/en/news-research/latest-news/metals/102026-lme-week-copper-supply-struggles-to-keep-pace-with-electrification-demand",
                    "source": "S&P Global Energy, 20 oct. 2026"}},
        ensure_ascii=False, indent=1), encoding="utf-8")
    (ROOT / "site/data/copper-run.json").write_text(json.dumps({
        "updated": "2026-12-06T17:00:00+00:00", "offline": False, "seed": True,
        "trace": [{"agent": "amorcage_manuel", "note": "Événements rédigés à la main le 6 déc. 2026 et passés par les contrôles par code ; remplacés au premier run du pipeline."}],
        "rejected": []},
        ensure_ascii=False, indent=1), encoding="utf-8")
    print("ok", [(e["event"]["id"], [c["value"] for c in e["computed"]]) for e in out])


if __name__ == "__main__":
    build()
