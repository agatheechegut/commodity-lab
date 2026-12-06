import json
from pipeline.run import run
from pipeline.data_layer import ROOT
OUT = ROOT / '.cache' / 'offline'
from pipeline.agents.controller import control
from pipeline.llm import ReplayLLM
from pipeline.models import Analysis, AnalysisSection, Fact, Status, Summary
from pathlib import Path

def test_end_to_end_offline():
    log = run("copper", offline=True, days=3)
    ev = json.loads((OUT / "copper-events.json").read_text(encoding="utf-8"))["events"]
    assert len(ev) == 1
    e = ev[0]
    # la fonderie Omega (citation inventée) est rejetée et listée
    assert any("Omega" in r["claim"] for r in log["rejected"])
    statuses = {f["id"]: f["status"] for f in e["facts"]}
    assert statuses["F1"] == "confirme" and statuses["F3"] == "confirme"
    assert statuses["F2"] == "source_unique"
    assert e["control"]["passed"], e["control"]
    assert e["computed"][0]["value"] == 0.52
    assert "0,52 %" in e["analysis"]["sections"][1]["text"]
    assert e["summary"]["bullets"]  # résumé présent avant l'analyse

def test_controller_blocks_invented_number():
    f = Fact(id="F1", claim="x", quote="output of 120,000 tonnes", article_id="A1", status=Status.CONFIRMED)
    ana = Analysis(event_id="E", impact_direction="haussier", horizon="court terme", confidence=0.5,
                   sections=[AnalysisSection(key="ampleur", title="t", text="Perte de 350 000 t [F1] [F7]")])
    llm = ReplayLLM(Path("/nonexistent"))
    rep = control(llm, "E", Summary(event_id="E", bullets=["a [F1]"]), ana, [f], {120000.0}, {"F1"})
    assert not rep.passed
    assert "350000" in rep.ungrounded_numbers and "F7" in rep.unknown_refs


def test_empty_run_keeps_previous_events(monkeypatch):
    """Un run qui ne trouve rien ne doit pas effacer les événements publiés."""
    run("copper", offline=True, days=3)
    before = (OUT / "copper-events.json").read_text(encoding="utf-8")
    import pipeline.agents.collector as C
    monkeypatch.setattr(C, "load_fixture_articles", lambda path, groups: [])
    log = run("copper", offline=True, days=3)
    assert (OUT / "copper-events.json").read_text(encoding="utf-8") == before
    assert any(t.get("agent") == "publication" for t in log["trace"])
