"""Agent 1 - Collecteur (sans LLM). Lit les flux RSS, filtre, déduplique, récupère le texte intégral."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from rapidfuzz import fuzz

from ..checks import domain_of, origin_of
from ..models import Article

UA = "Mozilla/5.0 (compatible; CommodityLab/0.2; +https://github.com/agatheechegut/commodity-lab)"
_robots: dict = {}


def allowed_by_robots(url: str) -> bool:
    """Respecte robots.txt : un site qui interdit les robots n'est pas lu."""
    from urllib.parse import urlparse
    from urllib.robotparser import RobotFileParser
    import httpx
    u = urlparse(url)
    base = f"{u.scheme}://{u.netloc}"
    if base not in _robots:
        rp = RobotFileParser()
        try:
            r = httpx.get(base + "/robots.txt", headers={"User-Agent": UA}, timeout=10, follow_redirects=True)
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except Exception:
            rp.parse([])
        _robots[base] = rp
    return _robots[base].can_fetch(UA, url)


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
    if not allowed_by_robots(url):
        raise PermissionError("interdit par robots.txt")
    r = httpx.get(url, headers={"User-Agent": UA}, timeout=20, follow_redirects=True)
    r.raise_for_status()
    text = trafilatura.extract(r.text, include_comments=False, favor_precision=True) or ""
    cp.write_text(text, encoding="utf-8")
    return text


def collect(cfg: dict, cache_dir: Path, days: int = 4, limit: int = 60) -> list[Article]:
    import feedparser

    since = datetime.now(timezone.utc) - timedelta(days=days)
    kws = [k.lower() for k in cfg["keywords"]]
    excl = [k.lower() for k in cfg.get("exclude_keywords", [])]
    groups = cfg.get("syndication_groups", {})
    seen: list[Article] = []

    for feed in cfg["feeds"]:
        parsed = feedparser.parse(feed["url"], agent=UA)
        n_total = len(parsed.entries)
        n_kw = n_old = n_kept = 0
        status = getattr(parsed, "status", "?")
        for e in parsed.entries:
            title = e.get("title", "")
            blob = (title + " " + e.get("summary", "")).lower()
            if not any(k in blob for k in kws) or any(k in blob for k in excl):
                continue
            n_kw += 1
            pub = None
            if e.get("published_parsed"):
                pub = datetime(*e.published_parsed[:6], tzinfo=timezone.utc)
                if pub < since:
                    n_old += 1
                    continue
            url = e.get("link", "")
            # dédoublonnage : même URL ou titre quasi identique de la même origine
            origin = origin_of(url, groups)
            if any(a.url == url or (a.origin == origin and fuzz.token_set_ratio(a.title, title) > 90) for a in seen):
                continue
            seen.append(Article(id=_id(url), url=url, domain=domain_of(url), origin=origin,
                                title=title, published=pub, feed=feed["name"]))
            n_kept += 1
            if len(seen) >= limit:
                break
        err = f" ERREUR : {parsed.bozo_exception}" if getattr(parsed, "bozo", 0) and not n_total else ""
        print(f"[collector] {feed['name']} : HTTP {status}, {n_total} articles, {n_kw} sur le sujet, "
              f"{n_old} trop anciens, {n_kept} retenus{err}")

    for a in seen:
        try:
            a.text = fetch_text(a.url, cache_dir)
        except Exception as exc:  # page inaccessible : l'article ne pourra pas être vérifié
            a.text = ""
            print(f"[collector] texte indisponible {a.url}: {exc}")
    kept = [a for a in seen if len(a.text) > 300]
    print(f"[collector] {len(seen)} articles retenus, {len(kept)} avec un texte lisible")
    return kept


def load_fixture_articles(path: Path, groups: dict) -> list[Article]:
    arts = []
    for raw in json.loads(path.read_text(encoding="utf-8")):
        raw.setdefault("domain", domain_of(raw["url"]))
        raw.setdefault("origin", origin_of(raw["url"], groups))
        raw.setdefault("id", _id(raw["url"]))
        arts.append(Article(**raw))
    return arts
