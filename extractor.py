"""AI 사용처: 브랜드 글(영어/한국어) → 한국어 표준 키워드 JSON.

점수는 매기지 않는다. 점수는 matcher.py의 규칙으로만 계산한다.
"""
from __future__ import annotations

import json
import os
import re

# Google Gemini API 무료 등급에서 쓸 수 있는 Flash-Lite 모델 (ai.google.dev/gemini-api/docs/models 기준)
MODEL = "gemini-3.5-flash-lite"

SYSTEM = """너는 해외 브랜드의 제조 의뢰 글을 한국 제조공장 목록과 비교할 수 있게 정리하는 도우미다.
점수나 추천은 하지 말고, 아래 JSON 하나만 출력한다. 설명 문장은 쓰지 않는다.

{
  "industry_keywords": [업종 한국어 표준어, 최대 3개],
  "product_keywords": [제품 한국어 표준어 + 대표 동의어(최대 2개)],
  "process_keywords": [필요한 공정 한국어 표준어 + 대표 동의어(최대 2개)],
  "quantity": 숫자 또는 null,
  "unit": "개" | "병" | "장" | "대" | "팩" | "kg" | "m" | null,
  "needs_prototype": true | false,
  "needs_export": true | false
}

규칙
- 키워드는 한국 공장 목록에 쓰일 법한 짧은 명사(예: 빵류, 사출, 회로기판)로 쓴다. "제조", "공장", "생산" 같은 일반어는 넣지 않는다.
- "material:" 뒤의 소재(예: 유리병, 스테인리스, 면)는 한국어 소재명으로 product_keywords에 넣는다.
- 단위: pcs/pieces/units → 개, bottles → 병, boards/sheets → 장, machines/devices로 명시 → 대, packs → 팩. 수량이 없으면 null.
- 시제품(prototype, sample, small batch)이 필요하다고 하면 needs_prototype=true. "No prototype needed"면 false.
- 해외 수출·거래 경험을 요구하면 needs_export=true. 언급이 없으면 false.

예시 1 (테스트 브랜드와 겹치지 않는 형식 예시)
입력: Looking for a factory to injection-mold plastic phone stands. 3,000 pcs, we need a sample first.
출력: {"industry_keywords":["플라스틱"],"product_keywords":["휴대폰거치대","거치대"],"process_keywords":["사출","사출성형"],"quantity":3000,"unit":"개","needs_prototype":true,"needs_export":false}

예시 2
입력: 냉동 만두를 5,000팩 생산해 줄 식품 공장을 찾습니다. 미국 수출 경험이 있어야 해요.
출력: {"industry_keywords":["식품","냉동식품"],"product_keywords":["만두","냉동만두"],"process_keywords":["성형","냉동","포장"],"quantity":5000,"unit":"팩","needs_prototype":false,"needs_export":true}

예시 3
입력: We sell a vegan skincare toner and need filling into glass bottles, around 2,000 bottles. No prototype needed.
출력: {"industry_keywords":["화장품"],"product_keywords":["토너","스킨케어"],"process_keywords":["충전","병입"],"quantity":2000,"unit":"병","needs_prototype":false,"needs_export":false}
"""

EMPTY = {"industry_keywords": [], "product_keywords": [], "process_keywords": [],
         "quantity": None, "unit": None, "needs_prototype": False, "needs_export": False}


def get_api_key() -> str | None:
    key = os.environ.get("GEMINI_API_KEY")
    if key:
        return key
    try:  # Streamlit Community Cloud의 Secrets
        import streamlit as st
        return st.secrets.get("GEMINI_API_KEY")
    except Exception:
        return None


def parse_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("AI 응답에서 JSON을 찾지 못했어요: " + text[:200])
    data = json.loads(m.group(0))
    out = dict(EMPTY)
    out.update({k: data.get(k, v) for k, v in EMPTY.items()})
    for k in ("industry_keywords", "product_keywords", "process_keywords"):
        out[k] = [str(x) for x in (out[k] or [])]
    return out


def extract(brand_text: str, api_key: str | None = None) -> dict:
    from google import genai
    from google.genai import types
    client = genai.Client(api_key=api_key or get_api_key())
    resp = client.models.generate_content(
        model=MODEL,
        contents=f"입력: {brand_text}\n출력:",
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM,
            response_mime_type="application/json",
            max_output_tokens=600,
            temperature=0,
        ),
    )
    return parse_json(resp.text or "")
