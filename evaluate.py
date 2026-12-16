"""테스트 지표 계산 (AI 호출 없음, fixture의 추출 결과로 규칙 점수만 검증).

지표
 1) 정답 공장 상위 3곳 포함률 (정답이 있는 브랜드 10개 기준, 목표 8/10)
 2) 조건 순서 지켜짐: 조건을 모두 만족한 후보(텍스트 후보 인정 + 필요한 시제품·해외 경험 + 수량 미달 아님)가
    만족 못 한 후보보다 항상 위에 오는가 (브랜드 13개 기준)
 참고) 정답 1위율, 맞는 공장 없는 브랜드 3개에서 "맞는 공장 없음"이 나오는 비율

사용법
  python evaluate.py                       # 가공 데이터, 규칙 v0·v1·v2 비교
  python evaluate.py --data <원본.xlsx>     # 로컬 원본으로 확인 (원본·결과 파일은 올리지 않음)
  python evaluate.py --detail              # 브랜드별 순위 출력
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from matcher import RULE_VERSIONS, load_factories, rank, top3_message

ROOT = Path(__file__).parent
FIXTURE = ROOT / "tests" / "fixtures" / "brands.json"


def order_ok(cands) -> bool:
    seen_unmet = False
    for r in cands:
        if not r.conditions_met:
            seen_unmet = True
        elif seen_unmet:
            return False
    return True


def evaluate(factories, brands, rule, extractor="fixture"):
    rows = []
    for b in brands:
        ex = b["extraction"]
        if extractor == "local":
            from local_extract import extract_local
            ex = {**extract_local(b["input"], "모름 / 해당 없음", factories),
                  **{k: b["extraction"][k] for k in ("quantity", "unit", "needs_prototype", "needs_export")}}
        cands = rank(factories, ex, rule)
        top3 = [r.factory.factory_id for r in cands[:3]]
        rows.append({
            "id": b["id"], "answer": b["answer"], "top3": top3,
            "scores": [r.score for r in cands[:3]],
            "n": len(cands), "order_ok": order_ok(cands),
            "msg": top3_message(len(cands)),
        })
    pos = [r for r in rows if r["answer"]]
    neg = [r for r in rows if not r["answer"]]
    n_neg = len(neg)
    m = {
        "top3": sum(any(a in r["top3"] for a in r["answer"]) for r in pos),
        "top1": sum(bool(r["top3"]) and r["top3"][0] in r["answer"] for r in pos),
        "n_pos": len(pos),
        "order": sum(r["order_ok"] for r in rows),
        "n_all": len(rows),
        "none_ok": sum(r["n"] == 0 for r in neg),
        "n_neg": len(neg),
    }
    return m, rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data" / "mock_factories.csv"))
    ap.add_argument("--rule", choices=RULE_VERSIONS)
    ap.add_argument("--detail", action="store_true")
    ap.add_argument("--extractor", choices=["fixture", "local"], default="fixture",
                    help="fixture=저장된 예상 AI 추출, local=키 없이 쓰는 규칙 추출(입력 원문에서 직접)")
    ap.add_argument("--fixture", default=str(FIXTURE), help="tests/fixtures/brands_hard.json 등")
    a = ap.parse_args()

    factories = load_factories(a.data)
    brands = json.loads(Path(a.fixture).read_text(encoding="utf-8"))["brands"]
    print(f"추출: {a.extractor} · 데이터: {Path(a.data).name} (공장 {len(factories)}곳), 테스트 {Path(a.fixture).name} {len(brands)}개\n")
    print("규칙 | 정답 top3 | 정답 1위 | 조건 순서 지켜짐 | '맞는 공장 없음' 정확")
    for rule in ([a.rule] if a.rule else RULE_VERSIONS):
        m, rows = evaluate(factories, brands, rule, a.extractor)
        print(f"{rule}   | {m['top3']}/{m['n_pos']}      | {m['top1']}/{m['n_pos']}     | "
              f"{m['order']}/{m['n_all']}           | {m['none_ok']}/{m['n_neg']}")
        if a.detail:
            for r in rows:
                mark = "O" if (set(r["answer"]) & set(r["top3"])) or (not r["answer"] and r["n"] == 0) else "X"
                print(f"   [{mark}] {r['id']} 정답={r['answer'] or '없음'} 상위3={list(zip(r['top3'], r['scores']))}"
                      f" 후보{r['n']}곳 {r['msg']} 순서{'OK' if r['order_ok'] else '깨짐'}")
            print()


if __name__ == "__main__":
    main()
