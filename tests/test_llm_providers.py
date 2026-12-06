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
    gh = provider("github", lambda r: httpx.Response(429, headers={"retry-after": "86400"}))
    groq = provider("groq", lambda r: answer('{"ok": true}'))
    llm = FallbackLLM([gh, groq])
    assert ask(llm, "extractor", "s", "u", Out).ok
    assert gh.exhausted and llm.used == {"groq": 1}
    ask(llm, "extractor", "s", "u", Out)          # github n'est plus retenté
    assert llm.used == {"groq": 2}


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
    for k in ("GITHUB_TOKEN", "GROQ_API_KEY", "ANTHROPIC_API_KEY", "LLM_PROVIDERS"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(LLMUnavailable):
        L.make_llm()
