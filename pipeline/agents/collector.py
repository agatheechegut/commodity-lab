"""Agent 1 - Collecteur (sans LLM). Lit les flux RSS, filtre, déduplique, récupère le texte intégral."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from rapidfuzz import fuzz

from ..checks import domain_of, origin_of
from ..models import Article

UA = "CommodityLab/0.1 (+https://github.com/; research bot)"


def _id(url: str) -> str:
    return "A" + hashlib.sha1(url.encode()).hexdigest()[:10]


def fetch_text(url: str, cache_dir: Path) -> str:
    """Texte principal de la page (trafilatura). Mis en cache : la vérification
    relit exactement le même texte que l'extraction."""
    import httpx
    import trafilatura

    cache_dir.mkdir(parents=True, exist_ok=True)
    cp = cache_dir / (hashlib.sha1(url.encode()).hexdigest() + ".txt")
    if cp.exists():
        return cp.read_text(encoding="utf-8")
    r = httpx.get(url, headers={"User-Agent": UA}, timeout=20, follow_redirects=True)
    r.raise_for_status()
    text = trafilatura.extract(r.text, include_comments=False, favor_precision=True) or ""
    cp.write_text(text, encoding="utf-8")
    return text


def collect(cfg: dict, cache_dir: Path, days: int = 3, limit: int = 60) -> list[Article]:
    import feedparser

    since = datetime.now(timezone.utc) - timedelta(days=days)
    kws = [k.lower() for k in cfg["keywords"]]
    excl = [k.lower() for k in cfg.get("exclude_keywords", [])]
    groups = cfg.get("syndication_groups", {})
    seen: list[Article] = []

    for feed in cfg["feeds"]:
        parsed = feedparser.parse(feed["url"], agent=UA)
        for e in parsed.entries:
            title = e.get("title", "")
            blob = (title + " " + e.get("summary", "")).lower()
            if not any(k in blob for k in kws) or any(k in blob for k in excl):
                continue
            pub = None
            if e.get("published_parsed"):
                pub = datetime(*e.published_parsed[:6], tzinfo=timezone.utc)
                if pub < since:
                    continue
            url = e.get("link", "")
            # dédoublonnage : même URL ou titre quasi identique de la même origine
            origin = origin_of(url, groups)
            if any(a.url == url or (a.origin == origin and fuzz.token_set_ratio(a.title, title) > 90) for a in seen):
                continue
            seen.append(Article(id=_id(url), url=url, domain=domain_of(url), origin=origin,
                                title=title, published=pub, feed=feed["name"]))
            if len(seen) >= limit:
                break

    for a in seen:
        try:
            a.text = fetch_text(a.url, cache_dir)
        except Exception as exc:  # page inaccessible : l'article ne pourra pas être vérifié
            a.text = ""
            print(f"[collector] texte indisponible {a.url}: {exc}")
    return [a for a in seen if len(a.text) > 300]


def load_fixture_articles(path: Path, groups: dict) -> list[Article]:
    arts = []
    for raw in json.loads(path.read_text(encoding="utf-8")):
        raw.setdefault("domain", domain_of(raw["url"]))
        raw.setdefault("origin", origin_of(raw["url"], groups))
        raw.setdefault("id", _id(raw["url"]))
        arts.append(Article(**raw))
    return arts
