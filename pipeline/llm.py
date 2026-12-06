"""Accès aux modèles de langage. Chaque agent a son propre prompt système.

Fournisseurs (choisis par LLM_PROVIDERS, dans l'ordre, défaut "github,groq") :
- github    : GitHub Models, gratuit avec quota. En GitHub Actions, le GITHUB_TOKEN
              du workflow suffit (permission `models: read`). En local : un jeton
              personnel avec la permission Models → Read.
- groq      : Groq, gratuit avec quota, clé GROQ_API_KEY (sans carte bancaire).
- gemini    : Google AI Studio, gratuit avec quota, clé GEMINI_API_KEY + GEMINI_MODEL.
- anthropic : Claude, payant à l'usage, clé ANTHROPIC_API_KEY.
Quand un fournisseur atteint son quota, la requête passe au suivant ; s'ils sont tous
épuisés, l'élément est abandonné proprement (jamais publié « au mieux »).

Toutes les réponses sont du JSON validé par pydantic ; une réponse invalide est
redemandée une fois, puis l'élément est abandonné.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Protocol, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


class LLMUnavailable(Exception):
    """Plus aucun fournisseur ne peut répondre (quota atteint, panne, clé absente)."""


class LLM(Protocol):
    def complete_json(self, agent: str, system: str, user: str) -> str: ...


def _extract_json(raw: str) -> str:
    m = re.search(r"```(?:json)?\s*(.*?)```", raw, re.S)
    return (m.group(1) if m else raw).strip()


def ask(llm: LLM, agent: str, system: str, user: str, schema: type[T], retries: int = 1) -> T | None:
    last_err = ""
    for _ in range(retries + 1):
        prompt = user if not last_err else f"{user}\n\nTa réponse précédente était invalide : {last_err}\nRéponds uniquement en JSON valide."
        try:
            raw = llm.complete_json(agent, system, prompt)
        except LLMUnavailable as e:
            print(f"[llm] {agent} : aucun fournisseur disponible ({e})")
            return None
        try:
            return schema.model_validate_json(_extract_json(raw))
        except ValidationError as e:
            last_err = str(e)[:500]
    return None


# --- Fournisseurs compatibles OpenAI (GitHub Models, Groq, Gemini) -------------------------

PRESETS = {
    "github": {
        "url": "https://models.github.ai/inference/chat/completions",
        "key_env": "GITHUB_TOKEN",
        # Modèles « bas » (quota plus large) pour les tâches nombreuses,
        # modèle « haut » pour l'analyse et le contrôle, peu d'appels.
        "models": {"default": "openai/gpt-4o-mini", "analyst": "openai/gpt-4o", "controller": "openai/gpt-4o"},
        "min_interval": 4.5,   # secondes entre deux appels
    },
    "groq": {
        "url": "https://api.groq.com/openai/v1/chat/completions",
        "key_env": "GROQ_API_KEY",
        "models": {"default": "llama-3.3-70b-versatile"},
        "min_interval": 2.5,
    },
    "gemini": {
        "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        "key_env": "GEMINI_API_KEY",
        "models": {"default": os.environ.get("GEMINI_MODEL", "")},
        "min_interval": 6.0,
    },
}


class OpenAICompatLLM:
    def __init__(self, name: str, url: str, api_key: str, models: dict[str, str],
                 min_interval: float = 3.0, max_calls: int | None = None, client=None):
        import httpx
        self.name, self.url, self.models = name, url, models
        self.min_interval, self.max_calls = min_interval, max_calls
        self.client = client or httpx.Client(timeout=90, headers={"Authorization": f"Bearer {api_key}"})
        self.calls, self._last, self.exhausted = 0, 0.0, False

    def model_for(self, agent: str) -> str:
        override = os.environ.get(f"{self.name.upper()}_MODEL_{agent.upper()}")
        return override or self.models.get(agent) or self.models["default"]

    def complete_json(self, agent: str, system: str, user: str) -> str:
        if self.exhausted or (self.max_calls and self.calls >= self.max_calls):
            self.exhausted = True
            raise LLMUnavailable(f"{self.name} : quota du run atteint")
        body = {
            "model": self.model_for(agent), "temperature": 0, "max_tokens": 4000,
            "messages": [{"role": "system", "content": system + "\nRéponds uniquement avec un objet JSON, sans texte autour."},
                         {"role": "user", "content": user}],
            "response_format": {"type": "json_object"},
        }
        for attempt in range(3):
            wait = self.min_interval - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            r = self.client.post(self.url, json=body)
            self.calls += 1
            if r.status_code == 429:
                retry = float(r.headers.get("retry-after", "0") or 0)
                if retry > 90 or attempt == 2:      # quota journalier : on passe au suivant
                    self.exhausted = True
                    raise LLMUnavailable(f"{self.name} : quota atteint (429)")
                time.sleep(max(retry, 10 * (attempt + 1)))
                continue
            if r.status_code == 400 and "response_format" in r.text and "response_format" in body:
                body.pop("response_format")        # modèle sans mode JSON : la consigne suffit
                continue
            if r.status_code >= 500:
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code >= 400:
                raise LLMUnavailable(f"{self.name} : erreur {r.status_code} {r.text[:200]}")
            return r.json()["choices"][0]["message"]["content"] or ""
        raise LLMUnavailable(f"{self.name} : pas de réponse après 3 essais")


class AnthropicLLM:
    """Option payante. Un modèle par rôle possible (ANTHROPIC_MODEL_VERIFIER, etc.)."""
    name = "anthropic"

    def __init__(self):
        import anthropic
        self.client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
        self.default = os.environ.get("LLM_MODEL", "claude-sonnet-5-5")
        self.exhausted = False

    def complete_json(self, agent: str, system: str, user: str) -> str:
        import anthropic
        model = os.environ.get(f"ANTHROPIC_MODEL_{agent.upper()}", self.default)
        try:
            msg = self.client.messages.create(
                model=model, max_tokens=4000, temperature=0,
                system=system + "\nRéponds uniquement avec un objet JSON, sans texte autour.",
                messages=[{"role": "user", "content": user}])
        except anthropic.APIError as e:
            raise LLMUnavailable(f"anthropic : {e}") from e
        return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")


class FallbackLLM:
    """Essaie les fournisseurs dans l'ordre ; un fournisseur épuisé est sauté pour le reste du run."""

    def __init__(self, providers: list):
        if not providers:
            raise LLMUnavailable("aucun fournisseur configuré : définis GITHUB_TOKEN, GROQ_API_KEY ou ANTHROPIC_API_KEY")
        self.providers = providers
        self.used: dict[str, int] = {}

    def complete_json(self, agent: str, system: str, user: str) -> str:
        errors = []
        for p in self.providers:
            if getattr(p, "exhausted", False):
                continue
            try:
                out = p.complete_json(agent, system, user)
                self.used[p.name] = self.used.get(p.name, 0) + 1
                return out
            except LLMUnavailable as e:
                errors.append(str(e))
        raise LLMUnavailable(" ; ".join(errors) or "tous les fournisseurs sont épuisés")


def make_llm(max_calls: int | None = None) -> FallbackLLM:
    order = [x.strip() for x in os.environ.get("LLM_PROVIDERS", "github,groq").split(",") if x.strip()]
    providers = []
    for name in order:
        if name == "anthropic":
            if os.environ.get("ANTHROPIC_API_KEY"):
                providers.append(AnthropicLLM())
            continue
        cfg = PRESETS.get(name)
        if not cfg:
            raise ValueError(f"fournisseur inconnu : {name}")
        key = os.environ.get(cfg["key_env"])
        if not key or not cfg["models"]["default"]:
            print(f"[llm] {name} ignoré : {cfg['key_env']} absent" + (" ou GEMINI_MODEL absent" if name == "gemini" else ""))
            continue
        providers.append(OpenAICompatLLM(name, cfg["url"], key, cfg["models"], cfg["min_interval"], max_calls))
    print("[llm] fournisseurs actifs :", [p.name for p in providers])
    return FallbackLLM(providers)


class ReplayLLM:
    """Réponses préenregistrées : fixtures/llm/<agent>/<clé>.json, la clé étant
    la première ligne `KEY: ...` du message utilisateur."""
    name = "replay"

    def __init__(self, root: Path):
        self.root = Path(root)

    def complete_json(self, agent: str, system: str, user: str) -> str:
        m = re.search(r"^KEY: (\S+)", user, re.M)
        key = m.group(1) if m else "default"
        path = self.root / agent / f"{key}.json"
        if not path.exists():
            return json.dumps({"error": f"no fixture {path}"})
        return path.read_text(encoding="utf-8")
