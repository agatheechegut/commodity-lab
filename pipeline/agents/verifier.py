"""Agent 3 - Vérificateur. Deux étages :

1. Code (non contournable) : la citation existe-t-elle dans la page ? Les chiffres de
   l'affirmation sont-ils tous dans la citation ?
2. LLM avec un prompt séparé de l'extracteur, et un autre modèle (voir pipeline/llm.py) :
   pour chaque article d'une AUTRE origine, un seul appel examine tous les faits qui
   pourraient y être confirmés. Chaque citation qu'il renvoie est à son tour vérifiée par code.

Statut : confirmé (>= 2 origines), source unique (1), rejeté.
"""
from __future__ import annotations

from pydantic import BaseModel

from ..checks import extract_numbers, numbers_grounded, quote_found
from ..llm import LLM, ask
from ..models import Article, Evidence, Fact, Status

SYSTEM = """Tu es l'agent VÉRIFICATEUR. Tu ne fais confiance à personne.
On te donne un article et une liste d'affirmations venant d'AUTRES sources.
Pour chaque affirmation, dis si cet article la soutient (même événement, mêmes faits essentiels).
Si oui, `quote` = extrait COPIÉ MOT POUR MOT de cet article qui le prouve (5 à 25 mots).
Si l'article ne fait que l'évoquer vaguement, supports=false. S'il la contredit, contradicts=true.
Format : {"results": [{"fact_id": str, "supports": bool, "quote": str|null, "contradicts": bool}]}"""

BATCH = 8   # affirmations examinées par appel


class _One(BaseModel):
    fact_id: str
    supports: bool
    quote: str | None = None
    contradicts: bool = False


class _Batch(BaseModel):
    results: list[_One]


def _shares_entity(fact: Fact, art: Article) -> bool:
    t = art.text.lower()
    return any(e.lower() in t for e in fact.entities if len(e) > 3)


def _code_checks(f: Fact, src: Article) -> bool:
    ok, score = quote_found(f.quote, src.text)
    if not ok:
        f.status, f.reject_reason = Status.REJECTED, f"citation introuvable dans la source (score {score:.0f})"
        return False
    bad = numbers_grounded(f.claim, set(extract_numbers(f.quote)), ignore_small=0)
    if bad:
        f.status, f.reject_reason = Status.REJECTED, f"chiffres absents de la citation : {bad}"
        return False
    f.evidence = [Evidence(article_id=src.id, url=src.url, domain=src.domain, origin=src.origin,
                           quote=f.quote[:200], match_score=score)]
    return True


def verify(llm: LLM, facts: list[Fact], articles: dict[str, Article]) -> list[Fact]:
    # 1. contrôles par code
    alive = [f for f in facts if _code_checks(f, articles[f.article_id])]
    by_id = {f.id: f for f in alive}

    # 2. corroboration : un appel par article candidat (et par lot de BATCH faits)
    for cand in articles.values():
        todo = [f for f in alive
                if articles[f.article_id].origin != cand.origin
                and all(ev.origin != cand.origin for ev in f.evidence)
                and _shares_entity(f, cand)]
        for i in range(0, len(todo), BATCH):
            chunk = todo[i:i + BATCH]
            lines = "\n".join(f"[{f.id}] {f.claim}" for f in chunk)
            user = (f"KEY: VERIF__{cand.id}__{i // BATCH}\nAffirmations :\n{lines}\n\n"
                    f"Article ({cand.url}) :\n{cand.text[:6000]}")
            res = ask(llm, "verifier", SYSTEM, user, _Batch)
            if not res:
                continue
            for r in res.results:
                f = by_id.get(r.fact_id)
                if f is None or f not in chunk:
                    continue   # le modèle a cité un fait qu'on ne lui avait pas soumis : ignoré
                if r.contradicts:
                    f.reject_reason = f"contredit par {cand.domain} - à arbitrer"
                if r.supports and r.quote:
                    ok, s = quote_found(r.quote, cand.text)
                    if ok:   # le vérificateur lui-même est vérifié par code
                        f.evidence.append(Evidence(article_id=cand.id, url=cand.url, domain=cand.domain,
                                                   origin=cand.origin, quote=r.quote[:200], match_score=s))

    for f in alive:
        f.status = Status.CONFIRMED if len({ev.origin for ev in f.evidence}) >= 2 else Status.SINGLE
    return facts
