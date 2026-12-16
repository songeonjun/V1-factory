"""규칙 기반 공장 매칭 점수 (AI 호출 없음).

AI는 extractor.py에서 브랜드 글을 키워드 JSON으로 정리하는 데만 쓰고,
점수는 이 파일의 파이썬 문자열 규칙으로만 계산한다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

# ── 점수 (1순위 > 2순위 > 3순위 > 4순위가 역전되지 않도록 자릿수를 나눔) ──
SCORE_INDUSTRY = 100   # 업종 칸 일치, 키워드당
SCORE_PRODUCT = 30     # 주요 제품·가능 공정 칸 일치, 키워드당
SCORE_PROTOTYPE = 10   # 시제품 필요 & 공장 가능
SCORE_EXPORT = 5       # 해외 거래 필요 & 공장 있음
SCORE_MOQ = 2          # 단위 같고 수량 충족

MIN_KEYWORD_LEN = 2

# 모든 업종에 붙는 말이라 변별력이 없어 비교에서 뺀다.
STOPWORDS = {"제조", "공장", "생산", "제품", "부품", "가공", "업체", "제작", "제조업"}

# 고정 동의어 사전 (한 방향: 키 → 값). 양방향으로 하면 "병입"이 "음료"를 끌어와
# 소스 브랜드에 음료 공장 업종이 +100으로 걸리기 때문에 한 방향만 쓴다.
SYNONYM_MAP = {
    "빵": ["빵류"],
    "음료": ["비알콜성음료", "병입"],
    "플라스틱": ["사출", "진공성형"],
    "이유식": ["영유아식"],
    "정수기": ["필터", "카본블록"],
    "금속": ["절삭", "열처리", "기계부품"],
    "미용기기": ["레이저", "rf"],
    "pcb": ["회로기판", "smt", "실장"],
    "소스": ["드레싱", "조합"],
    "렌즈": ["광학", "연마", "코팅"],
}

# 공정어: 여러 업종이 함께 쓰는 동작 단어. 공정어만 일치한 공장은 후보에서 뺀다(v2 규칙).
PROCESS_VOCAB = {
    "사출", "진공성형", "성형", "병입", "충전", "조합", "절삭", "열처리", "실장", "smt",
    "연마", "코팅", "반죽", "냉동", "튀김", "조립", "검사", "포장", "인쇄", "라미네이팅",
    "조리", "방사", "연사", "통조림", "소성", "봉제", "재단",
}

# 넓은 범주어: 업종 칸에서만 비교한다. 제품 칸의 "식품용기", "화장품·식품 포장용 필름"처럼
# 다른 업종 제품의 수식어로 나올 때 오탐이 나기 때문(막힘 6).
CATEGORY_ONLY = {"식품", "화장품"}

RULE_VERSIONS = ("v0", "v1", "v2", "v3")
DEFAULT_RULE = "v3"


def norm(s: str) -> str:
    return re.sub(r"\s+", "", str(s or "")).lower()


def parse_qty(s) -> tuple[float | None, str | None]:
    """'3000개' → (3000, '개'). 숫자나 단위를 못 읽으면 None."""
    if s is None:
        return None, None
    m = re.match(r"^\s*([\d,\.]+)\s*([^\d\s]+)?\s*$", str(s))
    if not m:
        return None, None
    try:
        n = float(m.group(1).replace(",", ""))
    except ValueError:
        return None, None
    return n, (norm(m.group(2)) if m.group(2) else None)


@dataclass
class Factory:
    factory_id: str
    name: str
    industry: str
    products_processes: str
    moq: str
    prototype: str
    export: str


EXPECTED_HEADER = ["공장ID", "지역", "업종", "주요 제품·가능 공정", "최소 주문 수량", "소량 시제품", "해외 거래 경험"]


def load_factories(src) -> list[Factory]:
    """과제에서 받은 공장 엑셀(.xlsx)을 읽는다. 경로나 업로드된 파일 객체 모두 가능.

    엑셀은 외부 게시 금지라 저장소에 없다. 앱에서는 사용자가 직접 올린다.
    칸 순서: 공장ID, 지역, 업종, 주요 제품·가능 공정, 최소 주문 수량, 소량 시제품, 해외 거래 경험
    """
    import openpyxl
    if isinstance(src, (str, Path)):
        src = Path(src)
        if src.suffix.lower() not in (".xlsx", ".xlsm"):
            raise ValueError("과제에서 받은 공장 엑셀(.xlsx)만 읽을 수 있어요.")
    ws = openpyxl.load_workbook(src, read_only=True, data_only=True).active
    rows = [r for r in ws.iter_rows(values_only=True) if r and any(c is not None for c in r)]
    if not rows:
        raise ValueError("엑셀이 비어 있어요.")
    header = [str(c or "") for c in rows[0]]
    for i, want in enumerate(EXPECTED_HEADER):
        if i >= len(header) or not header[i].replace(" ", "").startswith(want.replace(" ", "")):
            raise ValueError(f"엑셀 칸 구성이 달라요. {i + 1}번째 칸이 '{want}'로 시작해야 해요.")
    out = []
    for r in rows[1:]:
        if not r[0]:
            continue
        r = [("" if c is None else str(c)) for c in r]
        out.append(Factory(r[0], r[0], r[2], r[3], r[4], r[5], r[6]))
    return out


@dataclass
class Keyword:
    text: str          # 정규화된 키워드
    kind: str          # "product"(업종·제품 명사) 또는 "process"(공정어)
    from_synonym: bool


def expand_keywords(extraction: dict) -> list[Keyword]:
    """AI 추출 JSON → 비교용 키워드 목록(정규화, 2글자 이상, 불용어 제외, 동의어 확장)."""
    raw: list[tuple[str, str]] = []
    for k in extraction.get("industry_keywords", []) + extraction.get("product_keywords", []):
        raw.append((k, "product"))
    for k in extraction.get("process_keywords", []):
        raw.append((k, "process"))

    seen: dict[str, Keyword] = {}

    def add(text: str, kind: str, syn: bool):
        t = norm(text)
        if t in PROCESS_VOCAB:
            kind = "process"
        if len(t) < MIN_KEYWORD_LEN or t in STOPWORDS:
            return
        if t in seen:
            # 같은 단어가 제품·공정 양쪽에 나오면 제품 명사로 본다
            if seen[t].kind == "process" and kind == "product":
                seen[t].kind = "product"
            return
        seen[t] = Keyword(t, kind, syn)

    for text, kind in raw:
        add(text, kind, False)
    for text, kind in raw:
        for syn in SYNONYM_MAP.get(norm(text), []):
            add(syn, kind, True)
    return list(seen.values())


@dataclass
class Result:
    factory: Factory
    score: int
    industry_hits: list[str]
    product_hits: list[str]
    prototype: str           # "가산" / "필요 없음" / "불가"
    export: str
    moq: str                 # "충족" / "미달" / "판정 불가"
    moq_detail: str
    qualified: bool
    reject_reason: str = ""
    conditions_met: bool = False   # 필요한 시제품·해외·수량 조건을 모두 만족(판정 불가는 실패로 보지 않음)
    breakdown: list[tuple[str, int, str]] = field(default_factory=list)


def _qualifies(ind: list[str], prod: list[str], kinds: dict[str, str], rule: str) -> tuple[bool, str]:
    if not ind and not prod:
        return False, "텍스트 일치 0개"
    if rule == "v0":
        return True, ""
    # v1: 업종 일치 1개 이상, 또는 제품·공정 일치 2개 이상
    if not (ind or len(prod) >= 2):
        return False, "업종 일치 0개이고 제품·공정 일치 1개뿐"
    if rule == "v1":
        return True, ""
    # v2: 제품·공정 칸이 최소 1개는 맞아야 하고(업종 단어만 걸린 공장 제외),
    #     공정어만 걸린 공장은 제외
    if not prod:
        return False, "업종 단어만 일치하고 제품·공정 일치 없음"
    if all(kinds[h] == "process" for h in set(ind) | set(prod)):
        return False, "공정어(조합·충전 등)만 일치"
    return True, ""


def score_factory(f: Factory, kws: list[Keyword], extraction: dict, rule: str = DEFAULT_RULE) -> Result:
    ind_text, prod_text = norm(f.industry), norm(f.products_processes)
    ind = [k.text for k in kws if k.text in ind_text]
    prod = [k.text for k in kws if k.text in prod_text
            and not (rule == "v3" and k.text in CATEGORY_ONLY)]
    kinds = {k.text: k.kind for k in kws}

    score = SCORE_INDUSTRY * len(ind) + SCORE_PRODUCT * len(prod)
    breakdown = [
        ("업종 일치", SCORE_INDUSTRY * len(ind), ", ".join(ind) or "없음"),
        ("제품·공정 일치", SCORE_PRODUCT * len(prod), ", ".join(prod) or "없음"),
    ]
    ok = True

    need_proto = bool(extraction.get("needs_prototype"))
    if not need_proto:
        proto = "필요 없음"
    elif f.prototype.strip() == "가능":
        proto, score = "가산", score + SCORE_PROTOTYPE
    else:
        proto, ok = "불가", False
    breakdown.append(("소량 시제품", SCORE_PROTOTYPE if proto == "가산" else 0,
                      {"가산": "필요 → 공장 가능", "필요 없음": "브랜드가 필요 없음", "불가": "필요하지만 공장 불가"}[proto]))

    need_exp = bool(extraction.get("needs_export"))
    if not need_exp:
        exp = "필요 없음"
    elif f.export.strip() == "있음":
        exp, score = "가산", score + SCORE_EXPORT
    else:
        exp, ok = "없음", False
    breakdown.append(("해외 거래 경험", SCORE_EXPORT if exp == "가산" else 0,
                      {"가산": "필요 → 공장 경험 있음", "필요 없음": "브랜드가 필요 없음", "없음": "필요하지만 공장 경험 없음"}[exp]))

    fq, fu = parse_qty(f.moq)
    bq = extraction.get("quantity")
    bu = norm(extraction.get("unit")) if extraction.get("unit") else None
    if bq is None or bu is None or fq is None or fu is None:
        moq, detail = "판정 불가", f"수량 미상 (공장 최소 {f.moq})"
    elif bu != fu:
        moq, detail = "판정 불가", f"단위 다름: 브랜드 {bq:g}{bu} / 공장 최소 {f.moq}"
    elif float(bq) >= fq:
        moq, detail = "충족", f"{bq:g}{bu} ≥ 최소 {f.moq}"
        score += SCORE_MOQ
    else:
        moq, detail, ok = "미달", f"미달: 최소 {f.moq} (브랜드 {bq:g}{bu})", False
    breakdown.append(("최소 주문 수량", SCORE_MOQ if moq == "충족" else 0, detail))

    qualified, reason = _qualifies(ind, prod, kinds, rule)
    return Result(f, score, ind, prod, proto, exp, moq, detail, qualified, reason,
                  conditions_met=qualified and ok, breakdown=breakdown)


def rank(factories: list[Factory], extraction: dict, rule: str = DEFAULT_RULE) -> list[Result]:
    """후보로 인정된 공장 전체를 점수 내림차순으로. 동점은 공장ID 순."""
    kws = expand_keywords(extraction)
    results = [score_factory(f, kws, extraction, rule) for f in factories]
    cands = [r for r in results if r.qualified]
    cands.sort(key=lambda r: (-r.score, r.factory.factory_id))
    return cands


def top3_message(n: int) -> str:
    if n == 0:
        return "맞는 공장 없음"
    if n < 3:
        return f"조건에 맞는 공장 {n}곳뿐"
    return ""
