"""Agent 2 - Extracteur. Transforme un article en faits atomiques, chacun avec une citation exacte."""
from __future__ import annotations

from pydantic import BaseModel

from ..checks import extract_numbers
from ..llm import LLM, ask
from ..models import Article, Fact

SYSTEM = """Tu es l'agent EXTRACTEUR d'une plateforme d'analyse des matières premières.
À partir d'un article, liste les faits qui concernent l'offre, la demande, les prix,
la logistique ou la régulation de la matière première indiquée.
Règles strictes :
- 5 faits AU MAXIMUM, les plus importants pour le marché (offre, prix, risque).
- Un fait = une affirmation atomique, reformulée en français, neutre.
- `quote` = extrait COPIÉ MOT POUR MOT de l'article (langue d'origine), 5 à 25 mots,
  qui prouve le fait. Pas de paraphrase, pas de points de suspension.
- N'ajoute aucune information absente de l'article, aucun chiffre calculé.
- `site_id` uniquement si le fait concerne un des sites listés, sinon null.
- `country_iso` = code ISO numérique à 3 chiffres du pays concerné, sinon null.
- Si l'article ne concerne pas la matière première : {"facts": []}.
Format : {"facts":[{"claim":str,"quote":str,"entities":[str],"site_id":str|null,"country_iso":str|null}]}"""


class _RawFact(BaseModel):
    claim: str
    quote: str
    entities: list[str] = []
    site_id: str | None = None
    country_iso: str | None = None


class _Out(BaseModel):
    facts: list[_RawFact]


def extract(llm: LLM, article: Article, commodity: str, sites: list[dict], start_idx: int) -> list[Fact]:
    site_list = ", ".join(f"{s['id']} ({s['name']}, {s['country']})" for s in sites)
    user = (f"KEY: {article.id}\nMatière première : {commodity}\nSites connus : {site_list}\n"
            f"Titre : {article.title}\nURL : {article.url}\n\nTexte :\n{article.text[:7000]}")
    out = ask(llm, "extractor", SYSTEM, user, _Out)
    if not out:
        return []
    facts = []
    for i, rf in enumerate(out.facts[:5]):
        facts.append(Fact(id=f"F{start_idx + i}", claim=rf.claim, quote=rf.quote, article_id=article.id,
                          entities=rf.entities, site_id=rf.site_id, country_iso=rf.country_iso,
                          numbers=[f"{n:g}" for n in extract_numbers(rf.quote)]))
    return facts
