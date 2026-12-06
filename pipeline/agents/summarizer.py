"""Agent 4 - Résumeur. Produit le résumé factuel affiché AVANT l'analyse.
Il ne voit que les faits vérifiés : il ne peut rien citer d'autre."""
from __future__ import annotations

from ..llm import LLM, ask
from ..models import Event, Fact, Summary

SYSTEM = """Tu es l'agent RÉSUMEUR. Tu écris le résumé factuel d'un événement,
lu AVANT toute analyse. 3 à 5 puces en français, neutres, sans opinion ni prévision.
Chaque puce se termine par les références des faits utilisés, ex. [F3] [F7].
Utilise UNIQUEMENT les faits fournis. Aucun chiffre qui n'y figure pas.
Si un fait est en « source_unique », écris-le au conditionnel ou précise « selon <média> ».
Donne aussi un titre factuel de 4 à 10 mots en français.
Format : {"event_id": str, "title": str, "bullets": [str]}"""


def summarize(llm: LLM, event: Event, facts: list[Fact], feedback: str = "") -> Summary | None:
    lines = [f"[{f.id}] ({f.status.value}, {f.evidence[0].domain}) {f.claim}" for f in facts]
    user = f"KEY: {event.id}\nÉvénement : {event.title}\nFaits vérifiés :\n" + "\n".join(lines)
    if feedback:
        user += f"\n\nCorrige ces problèmes relevés par le contrôleur :\n{feedback}"
    return ask(llm, "summarizer", SYSTEM, user, Summary)
