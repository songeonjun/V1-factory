"""API 키 없이 쓰는 규칙 기반 키워드 추출 (면접 시연·오프라인용).

- 한국어 입력: 2글자 이상 낱말을 그대로 키워드로 쓰고, 공장 데이터에 나오는 어휘가 글 안에 있으면 추가
- 영어 입력: 공장 데이터 어휘를 영어로 옮긴 고정 사전(EN2KO)으로 한국어 키워드로 바꿈
  (사전은 공장 16곳의 업종·제품·공정 낱말에서 만들었고, 테스트 브랜드 문장에서 뽑지 않았다)
- 소재: 사용자가 정확한 소재명을 모를 수 있어 넓은 범주에서 고르게 하고, 범주를 키워드로 바꿈
"""
from __future__ import annotations

import re

from matcher import SYNONYM_MAP, Factory, norm

# 공장 데이터 어휘 → 영어 표현 (영어 표현이 입력에 있으면 한국어 키워드 추가)
EN2KO = {
    "빵류": ["bread", "bun", "bakery", "bagel", "baked"],
    "핫도그": ["hot dog", "hotdog", "corn dog"],
    "반죽": ["dough"],
    "성형": ["shaping", "molding", "moulding"],
    "튀김": ["frying", "fried"],
    "냉동": ["frozen", "freezing", "freeze"],
    "음료": ["beverage", "drink", "soda", "juice", "tonic"],
    "조합": ["blending", "blend", "mixing", "formulat"],
    "충전": ["filling", "fill "],
    "병입": ["bottling", "bottled"],
    "플라스틱": ["plastic"],
    "식품용기": ["food container", "meal prep container", "lunch box"],
    "사출": ["injection"],
    "진공성형": ["vacuum form", "thermoform"],
    "영유아식": ["infant", "baby food", "toddler"],
    "이유식": ["baby food", "weaning", "puree"],
    "과자": ["snack", "cracker", "puff", "cookie", "biscuit", "wafer"],
    "곡류과자": ["grain snack", "rice cracker", "cereal snack"],
    "소스": ["sauce", "chili crisp", "condiment", "ketchup"],
    "드레싱": ["dressing"],
    "조리": ["cooking", "cooked"],
    "포장": ["packaging", "packing"],
    "필터": ["filter", "cartridge"],
    "정수기": ["water filter", "water purifier", "pitcher"],
    "카본블록": ["carbon block", "activated carbon", "charcoal"],
    "섬유": ["textile", "fiber", "fibre", "yarn", "fabric"],
    "금속": ["metal", "steel", "titanium", "aluminum", "aluminium", "brass"],
    "금속가공": ["machining", "cnc"],
    "절삭": ["cnc", "machining", "milling", "turning"],
    "열처리": ["heat treat", "heat-treat", "hardening"],
    "볼트": ["bolt", "screw"],
    "기계부품": ["mechanical part", "machine part"],
    "미용기기": ["beauty device", "skincare device", "facial device", "led mask", "microcurrent"],
    "레이저": ["laser"],
    "rf": [" rf ", "radio frequency", "rf-"],
    "조립": ["assembly", "assemble"],
    "검사": ["inspection", "testing", "qc"],
    "수산": ["seafood", "fish"],
    "통조림": ["canned", "canning", "tin can"],
    "어묵": ["fish cake"],
    "회로기판": ["pcb", "circuit board", "board assembly"],
    "smt": ["smt", "surface mount"],
    "실장": ["smt", "surface mount"],
    "전자부품": ["electronic", "electronics"],
    "향료": ["fragrance", "flavor", "flavour", "aroma"],
    "캡슐": ["capsule"],
    "필름": ["film"],
    "포장재": ["packaging film", "pouch", "laminate"],
    "인쇄": ["printing", "printed"],
    "라미네이팅": ["laminating", "lamination"],
    "화장품": ["cosmetic", "skincare", "beauty"],
    "광학부품": ["optical", "optics"],
    "광학": ["optical", "optics"],
    "렌즈": ["lens"],
    "프리즘": ["prism"],
    "연마": ["polish", "grinding"],
    "코팅": ["coating", "coated"],
}

# 소재 범주 (정확한 소재명을 몰라도 고를 수 있게 넓게). 선택 시 키워드로 추가.
MATERIALS = {
    "모름 / 해당 없음": [],
    "식품 원료 (곡물·채소·고기 등)": ["식품"],
    "음료·액상": ["음료"],
    "플라스틱": ["플라스틱"],
    "금속 (철·스테인리스·알루미늄)": ["금속"],
    "유리·광학": ["광학"],
    "전자부품·회로": ["전자부품"],
    "섬유·원단": ["섬유"],
    "필름·종이 포장재": ["포장재", "필름"],
    "향·화학 원료": ["향료"],
}

QTY_UNITS = ["개", "병", "장", "대", "팩", "kg", "m"]


def factory_vocab(factories: list[Factory]) -> set[str]:
    vocab = set()
    for f in factories:
        for col in (f.industry, f.products_processes):
            for tok in re.split(r"[,\s·()/]+", col):
                t = norm(tok)
                if len(t) >= 2:
                    vocab.add(t)
    return vocab | set(SYNONYM_MAP)


def extract_local(product_text: str, material: str, factories: list[Factory]) -> dict:
    text_ko = norm(product_text)
    text_en = " " + re.sub(r"\s+", " ", product_text.lower()) + " "
    kws: list[str] = []

    # 한국어 낱말 그대로
    for tok in re.split(r"[^0-9a-zA-Z가-힣]+", product_text):
        if re.search(r"[가-힣]", tok) and len(tok) >= 2:
            kws.append(tok)
    # 공장 어휘가 입력에 들어 있으면 (예: "냉동빵" 안의 "냉동")
    kws += [v for v in factory_vocab(factories) if v in text_ko]
    # 영어 → 한국어
    for ko, ens in EN2KO.items():
        if any(e in text_en for e in ens):
            kws.append(ko)
    kws += MATERIALS.get(material, [])

    seen = list(dict.fromkeys(norm(k) for k in kws))
    return {
        "industry_keywords": [],
        "product_keywords": seen,
        "process_keywords": [],   # 공정어 구분은 matcher의 PROCESS_VOCAB이 함
        "quantity": None, "unit": None,
        "needs_prototype": False, "needs_export": False,
    }
