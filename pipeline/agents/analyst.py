"""Agent 5 - Analyste. Applique la grille en 5 questions, en s'appuyant sur les faits
vérifiés et sur la couche données. Tout calcul est demandé sous forme de formule et
exécuté par code (data_layer.safe_eval) : l'analyste ne fait jamais d'arithmétique lui-même."""
from __future__ import annotations

from pydantic import BaseModel

from ..data_layer import safe_eval
from ..llm import LLM, ask
from ..models import Analysis, DataPoint, Event, Fact

SYSTEM = """Tu es l'agent ANALYSTE (recherche matières premières + risk management).
Tu reçois des faits vérifiés [Fx] et des données sourcées [Dx]. Réponds à la grille :
1. quoi — que s'est-il passé, sur quel maillon (mine, fonderie, raffinage, logistique, demande) ?
2. ampleur — quelle part de l'offre/demande mondiale est exposée ?
3. duree — combien de temps ? court / moyen / long terme ?
4. substitution — stocks, autres sources, autres routes, capacité disponible ?
5. prix_risque — effet probable sur le prix et la structure (spread, courbe) ; qui est exposé,
   quelle couverture ou quel indicateur surveiller ?
Règles :
- Chaque phrase factuelle cite [Fx] ou [Dx]. Pas de chiffre sans référence.
- Pour un calcul, déclare-le dans `calculations` (formule avec des chiffres des faits/données)
  et cite son id [Cx] ; il sera exécuté par code, n'écris jamais le résultat toi-même :
  écris {Cx} dans le texte, il sera remplacé.
- Distingue ce qui est établi de ce qui est hypothèse (« hypothèse : »).
- Si un fait est en source unique, dis-le.
Format : {"event_id":str,"calculations":[{"id":"C1","label":str,"formula":str,"unit":str}],
"sections":[{"key":str,"title":str,"text":str}],"impact_direction":"haussier|baissier|neutre",
"horizon":"court|moyen|long terme","confidence":float}"""


class Calc(BaseModel):
    id: str
    label: str
    formula: str
    unit: str = ""


class _Out(Analysis):
    calculations: list[Calc] = []


def analyse(llm: LLM, event: Event, facts: list[Fact], data: list[DataPoint],
            allowed: set[float], feedback: str = "") -> tuple[Analysis | None, list[DataPoint], list[str]]:
    flines = [f"[{f.id}] ({f.status.value}) {f.claim} — « {f.quote} »" for f in facts]
    dlines = [f"[{d.id}] {d.label} = {d.value:g} {d.unit}" for d in data]
    user = (f"KEY: {event.id}\nÉvénement : {event.title}\n\nFaits :\n" + "\n".join(flines) +
            "\n\nDonnées :\n" + "\n".join(dlines))
    if feedback:
        user += f"\n\nCorrige ces problèmes relevés par le contrôleur :\n{feedback}"
    out = ask(llm, "analyst", SYSTEM, user, _Out)
    if not out:
        return None, [], ["réponse de l'analyste invalide"]

    errors, computed = [], []
    for c in out.calculations:
        try:
            val = safe_eval(c.formula, allowed)
        except (ValueError, ZeroDivisionError, SyntaxError) as e:
            errors.append(f"{c.id} rejeté : {e}")
            continue
        val = round(val, 2)
        computed.append(DataPoint(id=c.id, label=c.label, value=val, unit=c.unit,
                                  source_url="", source_label="Calcul (code)", formula=c.formula))
        for s in out.sections:
            s.text = s.text.replace("{" + c.id + "}", f"{val:g}".replace(".", ","))
    analysis = Analysis(**out.model_dump(exclude={"calculations"}))
    return analysis, computed, errors
