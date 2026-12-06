"""Orchestrateur. Enchaîne les 6 agents pour une matière première et écrit site/data/.

    python -m pipeline.run --commodity copper            # production (RSS + Claude)
    python -m pipeline.run --commodity copper --offline  # fixtures, sans réseau ni clé
"""
from __future__ import annotations

import argparse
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


def _cluster(facts, sites_by_id) -> list[Event]:
    """Regroupe les faits en événements : par site connu, sinon par pays + entité principale."""
    groups = defaultdict(list)
    for f in facts:
        if f.status == Status.REJECTED:
            continue
        key = f.site_id or f"{f.country_iso or 'xx'}:{(f.entities or ['divers'])[0].lower()}"
        groups[key].append(f)
    events = []
    for key, fs in groups.items():
        site = sites_by_id.get(key)
        status = Status.CONFIRMED if any(f.status == Status.CONFIRMED for f in fs) else Status.SINGLE
        events.append(Event(id="E-" + key.replace(":", "-").replace(" ", "-"), commodity="", title=key,
                            site_id=site["id"] if site else None,
                            country_iso=site["iso_num"] if site else fs[0].country_iso,
                            lat=site["lat"] if site else None, lon=site["lon"] if site else None,
                            fact_ids=[f.id for f in fs], status=status))
    return events


def run(commodity: str, offline: bool, days: int = 4, data_only: bool = False,
        max_articles: int = 12, max_calls: int | None = None) -> dict:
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
        # Gratuit par défaut : GitHub Models puis Groq (voir pipeline/llm.py).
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
    events = _cluster(facts, sites_by_id)
    published = []
    for ev in events:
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

        # 4. Résumeur  →  5. Analyste  →  6. Contrôleur (1 révision max)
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
        if summ is None:
            continue  # pas de résumé valide = pas de publication
        if summ.title:
            ev.title = summ.title
        published.append({
            "event": ev.model_dump(),
            "summary": summ.model_dump(),
            "analysis": ana.model_dump() if (ana and rep.passed) else None,
            "analysis_withheld_reason": None if (ana and rep.passed) else controller.feedback_text(rep),
            "computed": [c.model_dump() for c in computed],
            "facts": [f.model_dump(mode="json") for f in efacts],
            "control": rep.model_dump(mode="json"),
        })
    trace.append({"agent": "resumeur+analyste", "evenements": len(published)})
    trace.append({"agent": "controleur", "valides": sum(1 for p in published if p["control"]["passed"])})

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
    a = p.parse_args()
    log = run(a.commodity, a.offline, a.days, a.data_only, a.max_articles, a.max_calls)
    print("[llm] appels par fournisseur :", log.get("llm_calls"))
    print(json.dumps(log["trace"], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
