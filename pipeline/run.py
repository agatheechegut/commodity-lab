"""Orchestrateur. Enchaîne les 6 agents pour une matière première et écrit site/data/.

    python -m pipeline.run --commodity copper            # production (RSS + Claude)
    python -m pipeline.run --commodity copper --offline  # fixtures, sans réseau ni clé
"""
from __future__ import annotations

import argparse
import sys
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .agents import analyst, collector, controller, extractor, summarizer, verifier
from .checks import extract_numbers
from .data_layer import ROOT, load_production, load_sites, production_datapoints
from .llm import ReplayLLM, make_llm
from .models import Event, Status

OUT = ROOT / "site" / "data"


# Entités trop générales pour relier deux faits entre eux
_GENERIC = {"copper", "cuivre", "gold", "or", "silver", "zinc", "molybdenum", "china", "chine", "chile", "chili",
            "peru", "pérou", "congo", "drc", "rdc", "zambia", "zambie", "indonesia", "indonésie", "mexico", "mexique",
            "usa", "united states", "états-unis", "canada", "australia", "australie", "russia", "russie",
            "lme", "comex", "government", "gouvernement"}


def _slug(text: str) -> str:
    import re, unicodedata
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:40] or "divers"


def _cluster(facts, sites_by_id) -> list[Event]:
    """Regroupe les faits en événements (union-find) : même article, même site connu,
    ou même entité spécifique (société, mine). Les entités générales (pays, métal) ne relient pas."""
    fs = [f for f in facts if f.status != Status.REJECTED]
    parent = list(range(len(fs)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        parent[find(i)] = find(j)

    first_by = {}
    for i, f in enumerate(fs):
        keys = [f"a:{f.article_id}"]
        if f.site_id:
            keys.append(f"s:{f.site_id}")
        keys += [f"e:{e.lower()}" for e in f.entities if len(e) > 3 and e.lower() not in _GENERIC]
        for k in keys:
            if k in first_by:
                union(i, first_by[k])
            else:
                first_by[k] = i
    groups = defaultdict(list)
    for i, f in enumerate(fs):
        groups[find(i)].append(f)

    events = []
    for g in groups.values():
        site_id = next((f.site_id for f in g if f.site_id in sites_by_id), None)
        site = sites_by_id.get(site_id) if site_id else None
        ents = [e for f in g for e in f.entities if e.lower() not in _GENERIC and len(e) > 3]
        main = max(ents, key=ents.count) if ents else "divers"
        country = site["iso_num"] if site else next((f.country_iso for f in g if f.country_iso), None)
        eid = "E-" + (site_id if site else f"{country or 'xx'}-{_slug(main)}")
        status = Status.CONFIRMED if any(f.status == Status.CONFIRMED for f in g) else Status.SINGLE
        events.append(Event(id=eid, commodity="", title=main, site_id=site_id, country_iso=country,
                            lat=site["lat"] if site else None, lon=site["lon"] if site else None,
                            fact_ids=[f.id for f in g], status=status))
    return events


def _score(ev: Event, by_id) -> float:
    """Priorité d'analyse : faits confirmés d'abord, puis nombre de faits et de sources."""
    fs = [by_id[i] for i in ev.fact_ids]
    origins = {e.origin for f in fs for e in f.evidence}
    return 3 * sum(f.status == Status.CONFIRMED for f in fs) + len(fs) + len(origins)


def _brief(ev: Event, efacts) -> dict:
    """Brève sans IA : le titre et les puces sont les faits vérifiés eux-mêmes."""
    from .models import Summary
    title = efacts[0].claim if len(efacts[0].claim) <= 90 else efacts[0].claim[:87].rsplit(" ", 1)[0] + "…"
    return Summary(event_id=ev.id, title=title, bullets=[f"{f.claim} [{f.id}]" for f in efacts[:5]])


def run(commodity: str, offline: bool, days: int = 4, data_only: bool = False,
        max_articles: int = 12, max_calls: int | None = None, max_events: int = 5) -> dict:
    out = OUT if not offline else ROOT / ".cache" / "offline"
    cfg = yaml.safe_load((ROOT / f"pipeline/config/commodities/{commodity}.yaml").read_text(encoding="utf-8"))
    groups = cfg.get("syndication_groups", {})
    prod = load_production(cfg["data"]["production_csv"])
    sites = load_sites(cfg["data"]["sites_csv"])
    sites_by_id = {s["id"]: s for s in sites}
    data = production_datapoints(prod)
    trace = []
    out.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    (out / f"{commodity}.json").write_text(json.dumps({
        "commodity": commodity, "name_fr": cfg["name_fr"], "unit": cfg["data"]["unit"], "updated": now,
        "production": prod, "datapoints": [d.model_dump() for d in data], "sites": sites,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    if data_only:
        return {"updated": now, "trace": [{"agent": "donnees", "datapoints": len(data)}]}

    # 1. Collecteur
    if offline:
        fx = ROOT / "tests" / "fixtures"
        arts = collector.load_fixture_articles(fx / "articles.json", groups)
        llm = ReplayLLM(fx / "llm")
    else:
        # Gratuit par défaut : Groq puis Gemini (voir pipeline/llm.py).
        # Peu d'articles par run pour rester dans les quotas gratuits.
        arts = collector.collect(cfg, ROOT / ".cache" / "pages", days=days, limit=max_articles)
        llm = make_llm(max_calls=max_calls)
    articles = {a.id: a for a in arts}
    trace.append({"agent": "collecteur", "out": len(arts)})

    # 2. Extracteur
    facts = []
    for a in arts:
        facts += extractor.extract(llm, a, cfg["name_fr"], sites, start_idx=len(facts) + 1)
    trace.append({"agent": "extracteur", "out": len(facts)})

    # 3. Vérificateur
    facts = verifier.verify(llm, facts, articles)
    n_conf = sum(f.status == Status.CONFIRMED for f in facts)
    n_rej = sum(f.status == Status.REJECTED for f in facts)
    trace.append({"agent": "verificateur", "confirmes": n_conf, "source_unique": len(facts) - n_conf - n_rej, "rejetes": n_rej})

    by_id = {f.id: f for f in facts}
    events = sorted(_cluster(facts, sites_by_id), key=lambda e: -_score(e, by_id))
    published = []
    n_analysed = n_briefs = 0
    for rank, ev in enumerate(events):
        ev.commodity = commodity
        efacts = [by_id[i] for i in ev.fact_ids]
        dates = [articles[f.article_id].published for f in efacts if articles[f.article_id].published]
        ev.date = max(dates).date().isoformat() if dates else None
        allowed = set(d.value for d in data)
        for d in data:  # années et repères cités dans les libellés sourcés (ex. 2025e)
            allowed |= set(extract_numbers(d.label))
        for f in efacts:
            allowed |= set(extract_numbers(f.quote))
        known = {f.id for f in efacts} | {d.id for d in data}

        # Au-delà des `max_events` plus importants : brève sans IA (économise le quota)
        if rank >= max_events:
            br = _brief(ev, efacts)
            ev.title = br.title
            n_briefs += 1
            published.append({"event": ev.model_dump(), "summary": br.model_dump(), "brief": True,
                              "analysis": None, "analysis_withheld_reason": "Brève : faits vérifiés seulement, "
                              "pas d'analyse (priorité plus faible ce jour-là).", "computed": [],
                              "facts": [f.model_dump(mode="json") for f in efacts],
                              "control": {"passed": True, "issues": [], "ungrounded_numbers": [], "unknown_refs": [],
                                          "needs_human_review": True}})
            continue

        # 4. Résumeur  →  5. Analyste  →  6. Contrôleur (1 révision max)
        n_analysed += 1
        summ = summarizer.summarize(llm, ev, efacts)
        ana, computed, calc_err = analyst.analyse(llm, ev, efacts, data, allowed)
        allowed |= {c.value for c in computed}
        known |= {c.id for c in computed}
        rep = controller.control(llm, ev.id, summ, ana, efacts, allowed, known)
        rep.issues += calc_err
        if not rep.passed:
            fb = controller.feedback_text(rep)
            summ = summarizer.summarize(llm, ev, efacts, feedback=fb) or summ
            ana, computed, calc_err = analyst.analyse(llm, ev, efacts, data, allowed, feedback=fb)
            allowed |= {c.value for c in computed}
            known |= {c.id for c in computed}
            rep = controller.control(llm, ev.id, summ, ana, efacts, allowed, known)
            rep.issues += calc_err
        brief = summ is None
        if brief:  # résumeur indisponible (quota) : on publie la brève factuelle plutôt que rien
            summ = _brief(ev, efacts)
        if summ.title:
            ev.title = summ.title
        published.append({
            "brief": brief,
            "event": ev.model_dump(),
            "summary": summ.model_dump(),
            "analysis": ana.model_dump() if (ana and rep.passed) else None,
            "analysis_withheld_reason": None if (ana and rep.passed) else (
                "Analyse indisponible : le modèle n'a pas répondu (quota atteint ou réponse invalide)."
                if ana is None else "Analyse retirée par le contrôleur : " + controller.feedback_text(rep)),
            "computed": [c.model_dump() for c in computed],
            "facts": [f.model_dump(mode="json") for f in efacts],
            "control": rep.model_dump(mode="json"),
        })
    trace.append({"agent": "resumeur+analyste", "evenements": len(published), "analyses": n_analysed, "breves": n_briefs})
    trace.append({"agent": "controleur", "analyses_validees": sum(1 for p in published if p.get("analysis"))})

    ev_path = out / f"{commodity}-events.json"
    if published or not ev_path.exists():
        ev_path.write_text(json.dumps({"updated": now, "events": published},
                                      ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    else:
        # Garde-fou : un run sans événement (flux vides, quotas épuisés) n'efface jamais
        # les événements déjà publiés. Seul le journal du run est mis à jour.
        trace.append({"agent": "publication", "note": "aucun nouvel événement : événements précédents conservés"})
        print("[run] aucun événement publié : le fichier existant est conservé")
    run_log = {"updated": now, "offline": offline, "trace": trace,
               "llm_calls": getattr(llm, "used", {}),
               "rejected": [{"id": f.id, "url": articles[f.article_id].url, "claim": f.claim, "reason": f.reject_reason}
                            for f in facts if f.status == Status.REJECTED]}
    (out / f"{commodity}-run.json").write_text(json.dumps(run_log, ensure_ascii=False, indent=1), encoding="utf-8")
    return run_log


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--commodity", default="copper")
    p.add_argument("--offline", action="store_true")
    p.add_argument("--days", type=int, default=4)
    p.add_argument("--data-only", action="store_true", help="couche données seule, sans LLM")
    p.add_argument("--max-articles", type=int, default=12, help="plafond d'articles par run (quotas gratuits)")
    p.add_argument("--max-calls", type=int, default=None, help="plafond d'appels par fournisseur et par run")
    p.add_argument("--max-events", type=int, default=5, help="événements analysés par run ; les autres deviennent des brèves")
    a = p.parse_args()
    try:  # journal visible en direct dans GitHub Actions
        sys.stdout.reconfigure(line_buffering=True)
    except Exception:
        pass
    log = run(a.commodity, a.offline, a.days, a.data_only, a.max_articles, a.max_calls, a.max_events)
    print("[llm] appels par fournisseur :", log.get("llm_calls"))
    print(json.dumps(log["trace"], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
