"""Contrôles déterministes. Aucun LLM ici : ce sont les garde-fous qui ne peuvent pas halluciner."""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlparse

from rapidfuzz import fuzz

QUOTE_MIN_SCORE = 95.0   # tolère apostrophes typographiques, espaces, tirets
_NUM_RE = re.compile(r"(?<![\w.])(\d{1,3}(?:[ , ]\d{3})+|\d+)(?:[.,](\d+))?")
_REF_RE = re.compile(r"\[([FD]\d+)\]")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = re.sub(r"[‐-―]", "-", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def quote_score(quote: str, text: str) -> float:
    """Score 0-100 : la citation apparaît-elle dans le texte source ?"""
    q, t = normalize(quote), normalize(text)
    if not q or not t:
        return 0.0
    if q in t:
        return 100.0
    return float(fuzz.partial_ratio(q, t))


def quote_found(quote: str, text: str, min_score: float = QUOTE_MIN_SCORE) -> tuple[bool, float]:
    s = quote_score(quote, text)
    return s >= min_score, s


def domain_of(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def origin_of(url: str, syndication_groups: dict[str, list[str]]) -> str:
    """Deux reprises de la même dépêche Reuters ne font pas deux sources."""
    d = domain_of(url)
    full = d + urlparse(url).path
    for group, members in syndication_groups.items():
        for m in members:
            if d == m or d.endswith("." + m) or full.startswith(m):
                return group
    return d


def to_number(raw: str) -> float:
    s = raw.replace(" ", "").replace(" ", "")
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", s):
        s = s.replace(",", "")
    else:
        s = s.replace(",", ".")
    return float(s)


def extract_numbers(text: str) -> list[float]:
    """Chiffres significatifs d'un texte (ignore les références [F1], les années seules restent)."""
    clean = _REF_RE.sub(" ", text)
    out = []
    for m in _NUM_RE.finditer(clean):
        raw = m.group(0)
        try:
            out.append(to_number(raw))
        except ValueError:
            continue
    return out


def numbers_grounded(text: str, allowed: set[float], rel_tol: float = 0.005,
                     ignore_small: int = 10) -> list[float]:
    """Retourne les chiffres du texte qui n'existent dans AUCUNE source autorisée.

    `allowed` contient les chiffres des faits vérifiés et de la couche données
    (y compris les résultats calculés par code). Les entiers < ignore_small
    (énumérations, "5 questions") sont tolérés.
    """
    bad = []
    clean = _REF_RE.sub(" ", text)
    for m in _NUM_RE.finditer(clean):
        try:
            n = to_number(m.group(0))
        except ValueError:
            continue
        if n < ignore_small and float(n).is_integer():
            continue
        decimals = len(m.group(2)) if m.group(2) and not re.fullmatch(r"\d{1,3}(,\d{3})+", m.group(0)) else 0
        round_tol = 0.5 * 10 ** (-decimals)  # "1,5 %" accepte 1,54 ; "23 %" accepte 23,04
        if any(abs(n - a) <= max(rel_tol * abs(a), round_tol if abs(a) < 1000 else 0, 1e-9) for a in allowed):
            continue
        bad.append(n)
    return bad


def refs_in(text: str) -> set[str]:
    return set(_REF_RE.findall(text))


def unknown_refs(text: str, known: set[str]) -> list[str]:
    return sorted(refs_in(text) - known)
