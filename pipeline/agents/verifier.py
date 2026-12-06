"""Agent 3 - Vérificateur. Deux étages :

1. Code (non contournable) : la citation existe-t-elle dans la page ? Les chiffres de
   l'affirmation sont-ils tous dans la citation ?
2. LLM avec un prompt séparé de l'extracteur (modèle réglable : GITHUB_MODEL_VERIFIER) : un AUTRE article,
   d'une AUTRE origine, soutient-il le fait ? Sa citation est à son tour vérifiée par code.

Statut : confirmé (>= 2 origines), source unique (1), rejeté.
"""
from __future__ import annotations

from pydantic import BaseModel

from ..checks import extract_numbers, numbers_grounded, quote_found
from ..llm import LLM, ask
from ..models import Article, Evidence, Fact, Status

SYSTEM = """Tu es l'agent VÉRIFICATEUR. Tu ne fais confiance à personne.
On te donne une affirmation et un article différent de celui d'où elle vient.
Dis si cet article soutient l'affirmation (même événement, mêmes faits essentiels).
Si oui, `quote` = extrait COPIÉ MOT POUR MOT de cet article qui le prouve (5 à 25 mots).
Si l'article ne fait que l'évoquer vaguement ou le contredit, supports=false.
Format : {"supports": bool, "quote": str|null, "contradicts": bool}"""


class _Corrob(BaseModel):
    supports: bool
    quote: str | None = None
    contradicts: bool = False


def _shares_entity(fact: Fact, art: Article) -> bool:
    t = art.text.lower()
    return any(e.lower() in t for e in fact.entities if len(e) > 3)


def verify(llm: LLM, facts: list[Fact], articles: dict[str, Article], max_candidates: int = 4) -> list[Fact]:
    for f in facts:
        src = articles[f.article_id]
        ok, score = quote_found(f.quote, src.text)
        if not ok:
            f.status, f.reject_reason = Status.REJECTED, f"citation introuvable dans la source (score {score:.0f})"
            continue
        bad = numbers_grounded(f.claim, set(extract_numbers(f.quote)), ignore_small=0)
        if bad:
            f.status, f.reject_reason = Status.REJECTED, f"chiffres absents de la citation : {bad}"
            continue
        f.evidence = [Evidence(article_id=src.id, url=src.url, domain=src.domain, origin=src.origin,
                               quote=f.quote[:200], match_score=score)]

        candidates = [a for a in articles.values()
                      if a.origin != src.origin and _shares_entity(f, a)][:max_candidates]
        for cand in candidates:
            if any(ev.origin == cand.origin for ev in f.evidence):
                continue
            user = f"KEY: {f.id}__{cand.id}\nAffirmation : {f.claim}\n\nArticle ({cand.url}) :\n{cand.text[:10000]}"
            res = ask(llm, "verifier", SYSTEM, user, _Corrob)
            if not res:
                continue
            if res.contradicts:
                f.reject_reason = f"contredit par {cand.domain} - à arbitrer"
            if res.supports and res.quote:
                ok2, s2 = quote_found(res.quote, cand.text)
                if ok2:  # le vérificateur lui-même est vérifié par code
                    f.evidence.append(Evidence(article_id=cand.id, url=cand.url, domain=cand.domain,
                                               origin=cand.origin, quote=res.quote[:200], match_score=s2))
        origins = {ev.origin for ev in f.evidence}
        f.status = Status.CONFIRMED if len(origins) >= 2 else Status.SINGLE
    return facts
