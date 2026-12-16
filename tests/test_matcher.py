import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from evaluate import evaluate  # noqa: E402
from matcher import expand_keywords, load_factories, parse_qty, rank  # noqa: E402

# 공장 엑셀은 외부 게시 금지라 저장소에 없다. 로컬에서 경로를 주면 데이터가 필요한 테스트도 돈다:
#   V1_FACTORY_XLSX=<공장엑셀.xlsx> python -m pytest -q tests
XLSX = os.environ.get("V1_FACTORY_XLSX")
FACT = load_factories(XLSX) if XLSX else None
needs_xlsx = pytest.mark.skipif(not XLSX, reason="V1_FACTORY_XLSX(과제 공장 엑셀 경로)가 없어서 건너뜀")
BRANDS = json.loads((ROOT / "tests/fixtures/brands.json").read_text(encoding="utf-8"))["brands"]


def test_parse_qty():
    assert parse_qty("3000개") == (3000, "개")
    assert parse_qty("500kg") == (500, "kg")
    assert parse_qty("문의") == (None, None)


def test_one_char_keywords_dropped_and_synonym_one_way():
    kws = {k.text for k in expand_keywords({"product_keywords": ["빵", "병입"]})}
    assert "빵" not in kws and "빵류" in kws
    assert "음료" not in kws  # 병입 → 음료로 거꾸로 확장하지 않음


@needs_xlsx
def test_unit_mismatch_is_undecidable_not_penalized():
    ex = {"industry_keywords": ["미용기기"], "product_keywords": ["레이저"], "quantity": 50, "unit": "개"}
    r = rank(FACT, ex)[0]
    assert r.moq == "판정 불가" and r.conditions_met


@needs_xlsx
def test_metrics_v3():
    m, _ = evaluate(FACT, BRANDS, "v3")
    assert m["top3"] >= 8
    assert m["order"] == m["n_all"]


@needs_xlsx
def test_local_extract_korean_and_material():
    from local_extract import extract_local
    ex = extract_local("소스랑 드레싱을 병에 담아 주세요", "모름 / 해당 없음", FACT)
    assert rank(FACT, ex)[0].factory.factory_id == "F-15"
