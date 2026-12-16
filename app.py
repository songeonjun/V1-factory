"""V-1 해외 인디 브랜드 ↔ 한국 제조공장 매칭 (Streamlit 한 화면)."""
import json
from pathlib import Path

import streamlit as st

from extractor import MODEL, extract, get_api_key
from matcher import rank, load_factories

ROOT = Path(__file__).parent
FACTORIES = load_factories(ROOT / "data" / "mock_factories.csv")
EXAMPLES = json.loads((ROOT / "tests/fixtures/brands.json").read_text(encoding="utf-8"))["brands"]

st.set_page_config(page_title="공장 매칭 V-1", page_icon="🏭", layout="wide")
st.title("해외 인디 브랜드 → 한국 제조공장 후보 3곳")
st.caption("가공(가상) 공장 데이터 16곳 기준 · AI는 입력 글을 키워드로 정리만 하고, 점수는 규칙으로 계산해요.")

has_key = bool(get_api_key())
mode = st.radio("입력 방식", ["직접 입력 (AI 추출)", "예시 브랜드 불러오기 (AI 호출 없음)"],
                index=0 if has_key else 1, horizontal=True)

extraction = None
if mode.startswith("직접"):
    with st.form("brand"):
        product = st.text_area("제품·필요 공정 (영어/한국어)", height=90,
                               placeholder="e.g. Sauce and salad dressing, blending and bottling")
        material = st.text_input("소재 (선택)", placeholder="e.g. glass bottle, stainless steel, organic cotton")
        c1, c2, c3, c4 = st.columns([2, 1, 1, 1])
        qty = c1.number_input("수량 (0 = 모름)", min_value=0, step=100)
        unit = c2.selectbox("단위", ["개", "병", "장", "대", "팩", "kg", "m"])
        need_proto = c3.checkbox("소량 시제품 필요")
        need_export = c4.checkbox("해외 거래 경험 필요")
        go = st.form_submit_button("공장 찾기", type="primary", disabled=not has_key)
    if not has_key:
        st.warning("ANTHROPIC_API_KEY가 없어 AI 추출을 쓸 수 없어요. 예시 브랜드로 확인해 주세요.")
    if go and product.strip():
        text = product + (f" / material: {material}" if material.strip() else "")
        with st.spinner(f"{MODEL}로 키워드 정리 중…"):
            try:
                extraction = extract(text)
            except Exception as e:  # noqa: BLE001
                st.error(f"AI 추출 실패: {e}")
        if extraction:
            # 수량·단위·시제품·해외 거래는 사용자가 입력한 값을 그대로 쓴다(AI 추정보다 우선)
            extraction.update(quantity=qty or None, unit=unit if qty else None,
                              needs_prototype=need_proto, needs_export=need_export)
else:
    labels = [f"{b['id']} · {b['ref_brand']}" for b in EXAMPLES]
    i = st.selectbox("예시", range(len(EXAMPLES)), format_func=lambda k: labels[k])
    st.info(EXAMPLES[i]["input"])
    extraction = EXAMPLES[i]["extraction"]

if extraction:
    with st.expander("AI가 정리한 키워드 (점수 계산의 입력)"):
        st.json(extraction)

    cands = rank(FACTORIES, extraction)
    n_met = sum(r.conditions_met for r in cands[:3])
    if not cands:
        st.error("맞는 공장 없음 — 업종·제품·공정이 일치하는 공장이 목록에 없어요.")
    elif n_met < 3:
        st.warning(f"조건에 맞는 공장 {n_met}곳뿐"
                   + (f" · 나머지 {len(cands[:3]) - n_met}곳은 텍스트는 일부 맞지만 시제품·해외 거래·수량 조건이 안 맞아요"
                      if len(cands[:3]) > n_met else ""))

    def mark(v):
        return {"가산": "✅", "충족": "✅", "필요 없음": "–", "불가": "❌", "없음": "❌", "미달": "❌", "판정 불가": "⚠️"}[v]

    cols = st.columns(3)
    for col, r in zip(cols, cands[:3]):
        with col.container(border=True):
            badge = "✅ 조건 충족" if r.conditions_met else "⚠️ 조건 일부 미충족"
            st.markdown(f"#### {r.factory.name} · **{r.score}점**")
            st.caption(f"{r.factory.factory_id} · {r.factory.industry} · {badge}")
            tags = [f"`{k}`" for k in dict.fromkeys(r.industry_hits + r.product_hits)]
            st.markdown("일치 키워드 " + " ".join(tags))
            st.markdown(f"시제품 {mark(r.prototype)} · 해외 거래 {mark(r.export)} · 수량 {mark(r.moq)}")
            with st.expander("점수 근거"):
                for label, pts, why in r.breakdown:
                    if label == "최소 주문 수량" and r.moq in ("판정 불가", "미달"):
                        st.markdown(f"**{label}** {mark(r.moq)} 0점 · {why}")
                    else:
                        st.markdown(f"**{label}** +{pts} · {why}")
                st.caption(f"주요 제품·공정: {r.factory.products_processes}")

    st.caption("점수: 업종 일치 +100/개, 제품·공정 일치 +30/개, 소량 시제품 +10, 해외 거래 +5, "
               "최소 주문 수량 충족 +2 (단위가 다르거나 수량을 모르면 판정 불가, 감점 없음). 지역은 쓰지 않아요.")
