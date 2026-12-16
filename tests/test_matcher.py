import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from evaluate import evaluate  # noqa: E402
from matcher import expand_keywords, load_factories, parse_qty, rank  # noqa: E402

FACT = load_factories(ROOT / "data" / "mock_factories.csv")
BRANDS = json.loads((ROOT / "tests/fixtures/brands.json").read_text(encoding="utf-8"))["brands"]


def test_parse_qty():
    assert parse_qty("3000개") == (3000, "개")
    assert parse_qty("500kg") == (500, "kg")
    assert parse_qty("문의") == (None, None)


def test_one_char_keywords_dropped_and_synonym_one_way():
    kws = {k.text for k in expand_keywords({"product_keywords": ["빵", "병입"]})}
    assert "빵" not in kws and "빵류" in kws
    assert "음료" not in kws  # 병입 → 음료로 거꾸로 확장하지 않음


def test_unit_mismatch_is_undecidable_not_penalized():
    ex = {"industry_keywords": ["미용기기"], "product_keywords": ["레이저"], "quantity": 50, "unit": "개"}
    r = rank(FACT, ex)[0]
    assert r.moq == "판정 불가" and r.conditions_met


def test_metrics_v2():
    m, _ = evaluate(FACT, BRANDS, "v2")
    assert m["top3"] >= 8
    assert m["order"] == m["n_all"]
    assert m["none_ok"] == m["n_neg"]


def test_local_extract_korean_and_material():
    from local_extract import extract_local
    ex = extract_local("소스랑 드레싱을 병에 담아 주세요", "모름 / 해당 없음", FACT)
    assert rank(FACT, ex)[0].factory.factory_id == "F-15"
    ex = extract_local("티셔츠 봉제", "섬유·원단", FACT)
    assert rank(FACT, ex) == []
