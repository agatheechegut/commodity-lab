"""Bascule entre fournisseurs gratuits, sans réseau (transport httpx simulé)."""
import json

import httpx
import pytest

import pipeline.llm as L
from pipeline.llm import FallbackLLM, LLMUnavailable, OpenAICompatLLM, ask
from pydantic import BaseModel


class Out(BaseModel):
    ok: bool


def provider(name, handler, **kw):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return OpenAICompatLLM(name, f"https://{name}.test/v1/chat/completions", "k",
                           {"default": "m-small", "analyst": "m-big"}, min_interval=0, client=client, **kw)


def answer(content):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def test_quota_exhausted_falls_back(monkeypatch):
    monkeypatch.setattr(L.time, "sleep", lambda s: None)
    gh = provider("groq", lambda r: httpx.Response(429, headers={"retry-after": "86400"}))
    groq = provider("gemini", lambda r: answer('{"ok": true}'))
    llm = FallbackLLM([gh, groq])
    assert ask(llm, "extractor", "s", "u", Out).ok
    assert gh.exhausted and llm.used == {"gemini": 1}
    ask(llm, "extractor", "s", "u", Out)          # github n'est plus retenté
    assert llm.used == {"gemini": 2}


def test_model_per_agent():
    seen = []
    def h(r):
        seen.append(json.loads(r.content)["model"])
        return answer('{"ok": true}')
    p = provider("github", h)
    p.complete_json("extractor", "s", "u"); p.complete_json("analyst", "s", "u")
    assert seen == ["m-small", "m-big"]


def test_retry_without_json_mode():
    calls = []
    def h(r):
        body = json.loads(r.content); calls.append("response_format" in body)
        if "response_format" in body:
            return httpx.Response(400, text="response_format not supported")
        return answer('{"ok": true}')
    assert provider("groq", h).complete_json("x", "s", "u") == '{"ok": true}'
    assert calls == [True, False]


def test_run_budget_and_all_exhausted_returns_none():
    p = provider("github", lambda r: answer('{"ok": true}'), max_calls=1)
    llm = FallbackLLM([p])
    assert ask(llm, "a", "s", "u", Out).ok
    assert ask(llm, "a", "s", "u", Out) is None    # budget épuisé : abandon propre, pas de crash


def test_no_provider_configured(monkeypatch):
    for k in ("GROQ_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "LLM_PROVIDERS"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(LLMUnavailable):
        L.make_llm()


def test_empty_or_html_response_does_not_crash():
    """Réponse 200 vide ou page HTML : l'élément est abandonné, le run continue."""
    p = provider("github", lambda r: httpx.Response(200, text="", headers={"content-type": "text/html"}))
    llm = FallbackLLM([p])
    for _ in range(3):
        assert ask(llm, "extractor", "s", "u", Out) is None
    assert p.exhausted                       # après 3 échecs, on arrête d'insister


def test_network_error_does_not_crash(monkeypatch):
    monkeypatch.setattr(L.time, "sleep", lambda s: None)
    def boom(r):
        raise httpx.ConnectTimeout("timeout")
    assert ask(FallbackLLM([provider("github", boom)]), "a", "s", "u", Out) is None


def test_presets_are_live_providers():
    assert "github" not in L.PRESETS            # GitHub Models fermé le 30/07/2026
    assert L.PRESETS["groq"]["models"]["verifier"] != L.PRESETS["groq"]["models"]["default"]


def test_retired_provider_is_skipped(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDERS", "github,groq")
    monkeypatch.setenv("GROQ_API_KEY", "k")
    assert [p.name for p in L.make_llm().providers] == ["groq"]
