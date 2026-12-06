from pipeline.checks import numbers_grounded, origin_of, quote_found, unknown_refs
from pipeline.data_layer import safe_eval
import pytest

TEXT = "The mine produced about 120,000 tonnes of copper last year, according to the operator."

def test_quote_exact_and_typographic():
    assert quote_found("produced about 120,000 tonnes", TEXT)[0]
    assert quote_found("according to the operator", TEXT.replace("operator", "operator"))[0]
    assert quote_found("the operator’s", "the operator's view")[0]

def test_quote_invented_is_rejected():
    ok, score = quote_found("the mine will be shut for 45 days", TEXT)
    assert not ok

def test_numbers_grounded():
    allowed = {120000.0, 23000.0, 0.52, 2025.0}
    assert numbers_grounded("environ 120 000 t [F2], soit 0,52 % [C1] en 2025", allowed) == []
    assert numbers_grounded("soit 0.5 % du marché", allowed) == []        # arrondi affiché toléré
    assert numbers_grounded("une perte de 300 000 t", allowed) == [300000.0]
    assert numbers_grounded("5 questions [F12]", allowed) == []          # petits entiers et refs ignorés

def test_syndication_counts_as_one_origin():
    g = {"reuters": ["reuters.com", "ctvnews.ca"]}
    assert origin_of("https://www.ctvnews.ca/x", g) == origin_of("https://www.reuters.com/y", g) == "reuters"
    assert origin_of("https://www.trtworld.com/z", g) == "trtworld.com"

def test_unknown_refs():
    assert unknown_refs("ok [F1] [D2] [F9]", {"F1", "D2"}) == ["F9"]

def test_safe_eval_only_sourced_operands():
    assert round(safe_eval("120000 / 1000 / 23000 * 100", {120000.0, 23000.0}), 2) == 0.52
    with pytest.raises(ValueError):
        safe_eval("130 / 23000 * 100", {23000.0})        # 130 non sourcé
    with pytest.raises(ValueError):
        safe_eval("__import__('os')", set())
