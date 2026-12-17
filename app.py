"""V-1 해외 인디 브랜드 ↔ 한국 제조공장 매칭 (Streamlit 한 화면)."""
import json
from pathlib import Path

import streamlit as st

from extractor import MODEL, extract, get_api_key
from local_extract import MATERIALS, QTY_UNITS, extract_local
from matcher import rank, load_factories

ROOT = Path(__file__).parent
EXAMPLES = json.loads((ROOT / "tests/fixtures/brands.json").read_text(encoding="utf-8"))["brands"]

st.set_page_config(page_title="공장 매칭 V-1", page_icon="🏭", layout="wide")
st.title("해외 인디 브랜드 → 한국 제조공장 후보 3곳")
st.caption("과제에서 받은 공장 엑셀로만 동작해요 · 입력 글은 키워드로 정리만 하고, 점수는 규칙으로 계산해요. 지역은 쓰지 않아요.")

# 공장 엑셀은 외부 게시 금지라 저장소에 없다. 사용자가 직접 올린다(서버에 저장하지 않음).
upload = st.file_uploader("과제에서 받은 공장 엑셀(.xlsx)을 올려 주세요", type=["xlsx"])
if upload is None:
    st.info("공장 엑셀을 올리면 매칭을 시작해요. 엑셀은 저장하지 않고 이 화면에서만 읽어요.")
    st.stop()
try:
    FACTORIES = load_factories(upload)
except Exception as e:  # noqa: BLE001
    st.error(f"엑셀을 읽지 못했어요: {e}")
    st.stop()
st.caption(f"공장 {len(FACTORIES)}곳을 읽었어요.")

has_key = bool(get_api_key())
mode = st.radio("입력 방식", ["직접 입력", "테스트 문장 불러오기"], horizontal=True)

extraction = None
if mode.startswith("직접"):
    with st.form("brand"):
        product = st.text_area("제품·필요 공정 (한국어/영어)", height=90,
                               placeholder="예: 샐러드 드레싱과 소스, 병에 담아야 해요 / Sauce and dressing, blending and bottling")
        material = st.selectbox("주요 소재 (정확히 몰라도 가장 가까운 범주를 고르거나 '모름')", list(MATERIALS))
        c1, c2, c3, c4 = st.columns([2, 1, 1, 1])
        qty = c1.number_input("수량 (0 = 모름)", min_value=0, step=100)
        unit = c2.selectbox("단위", QTY_UNITS)
        need_proto = c3.checkbox("소량 시제품 필요")
        need_export = c4.checkbox("해외 거래 경험 필요")
        go = st.form_submit_button("공장 찾기", type="primary")
    st.caption(f"키워드 정리: {'AI(' + MODEL + ')' if has_key else '규칙 사전(API 키 없이 동작)'} · 점수는 항상 규칙으로 계산")
    if go and product.strip():
        if has_key:
            with st.spinner(f"{MODEL}로 키워드 정리 중…"):
                try:
                    mat_words = MATERIALS[material]
                    extraction = extract(product + (f" / material: {', '.join(mat_words)}" if mat_words else ""))
                except Exception as e:  # noqa: BLE001
                    st.error(f"AI 추출 실패, 규칙 사전으로 대신 정리해요: {e}")
        if extraction is None:
            extraction = extract_local(product, material, FACTORIES)
        # 수량·단위·시제품·해외 거래는 사용자가 입력한 값을 그대로 쓴다
        extraction.update(quantity=qty or None, unit=unit if qty else None,
                          needs_prototype=need_proto, needs_export=need_export)
    elif go:
        st.warning("제품·필요 공정을 적어 주세요.")
else:
    labels = [f"{b['id']} · {b['ref_brand']} (정답 {', '.join(b['answer'])})" for b in EXAMPLES]
    i = st.selectbox("테스트 문장 (받은 엑셀의 공장 16곳마다 하나씩 미리 만든 고정 문장 16개)", range(len(EXAMPLES)),
                     format_func=lambda k: labels[k])
    st.info(EXAMPLES[i]["input"])
    ids = {f.factory_id for f in FACTORIES}
    if not set(EXAMPLES[i]["answer"]) & ids:
        st.warning("올린 엑셀에 이 문장의 정답 공장이 없어요. 과제에서 받은 엑셀로 확인해 주세요.")
    extraction = EXAMPLES[i]["extraction"]

if extraction:
    with st.expander("정리된 키워드 (점수 계산의 입력)"):
        st.json(extraction)

    cands = rank(FACTORIES, extraction)
    n_met = sum(r.conditions_met for r in cands[:3])
    if not cands:
        st.error("맞는 공장 없음 — 업종·제품·공정이 일치하는 공장이 목록에 없어요.")
    elif n_met == 0:
        st.warning(f"조건(시제품·해외 거래·수량)을 모두 만족하는 공장은 없어요 · 업종·공정이 맞는 {len(cands[:3])}곳을 참고로 보여 드려요")
    elif n_met < 3:
        rest = len(cands[:3]) - n_met
        st.warning(f"조건에 맞는 공장 {n_met}곳뿐"
                   + (f" · 나머지 {rest}곳은 업종·공정은 맞지만 시제품·해외 거래·수량 조건이 안 맞아요" if rest else ""))

    def mark(v):
        return {"가산": "✅", "충족": "✅", "필요 없음": "–", "불가": "❌", "없음": "❌", "미달": "❌", "판정 불가": "⚠️"}[v]

    cols = st.columns(3)
    for col, r in zip(cols, cands[:3]):
        with col.container(border=True):
            badge = "✅ 조건 충족" if r.conditions_met else "⚠️ 조건 일부 미충족"
            st.markdown(f"#### {r.factory.factory_id} · **{r.score}점**")
            st.caption(f"{r.factory.industry} · {badge}")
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
