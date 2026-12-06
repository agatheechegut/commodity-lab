"""Schémas partagés par tous les agents. Tout ce qui sort d'un LLM est validé ici."""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class Status(str, Enum):
    CONFIRMED = "confirme"          # >= 2 origines indépendantes
    SINGLE = "source_unique"        # 1 origine, citation vérifiée
    REJECTED = "rejete"             # citation introuvable / chiffre non sourcé


class Article(BaseModel):
    id: str
    url: str
    domain: str
    origin: str                     # groupe de syndication (ex. "reuters") ou domaine
    title: str
    published: Optional[datetime] = None
    feed: str = ""
    text: str = ""                  # texte intégral extrait (jamais publié tel quel)


class Evidence(BaseModel):
    article_id: str
    url: str
    domain: str
    origin: str
    quote: str = Field(..., max_length=200)   # citation courte, vérifiée par code
    match_score: float = 0.0


class Fact(BaseModel):
    id: str
    claim: str                      # affirmation reformulée, en français
    quote: str                      # citation exacte (langue d'origine)
    article_id: str
    entities: list[str] = []
    site_id: Optional[str] = None   # rattachement à un site connu
    country_iso: Optional[str] = None
    numbers: list[str] = []         # chiffres présents dans la citation
    evidence: list[Evidence] = []
    status: Status = Status.SINGLE
    reject_reason: Optional[str] = None


class DataPoint(BaseModel):
    """Chiffre issu de la couche déterministe (USGS, Comtrade...) ou calculé par code."""
    id: str
    label: str
    value: float
    unit: str
    source_url: str
    source_label: str
    formula: Optional[str] = None   # si calculé : formule lisible


class Event(BaseModel):
    id: str
    commodity: str
    title: str
    date: Optional[str] = None
    site_id: Optional[str] = None
    country_iso: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    fact_ids: list[str] = []
    status: Status = Status.SINGLE


class Summary(BaseModel):
    event_id: str
    title: str = ""                 # titre court en français
    bullets: list[str]              # chaque puce se termine par des refs [F1] [D2]


class AnalysisSection(BaseModel):
    key: str                        # quoi / ampleur / duree / substitution / prix_risque
    title: str
    text: str                       # doit citer [Fx] / [Dx]


class Analysis(BaseModel):
    event_id: str
    sections: list[AnalysisSection]
    impact_direction: str           # haussier / baissier / neutre
    horizon: str                    # court / moyen / long terme
    confidence: float = Field(ge=0, le=1)


class ControlReport(BaseModel):
    event_id: str
    passed: bool
    issues: list[str] = []
    ungrounded_numbers: list[str] = []
    unknown_refs: list[str] = []
    needs_human_review: bool = True
    checked_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
