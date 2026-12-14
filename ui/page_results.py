"""분석 결과 (분석 › 분석 결과) — 실무질문에 대한 답.

2026-12-14 사용자 요청: "웹앱을 결과로 제출하고 설명·내용은 보고서로" → 결과를 웹앱에서 직접 볼 수 있게 1부 가설 검증·검출력
시뮬레이션·2부 추천 백테스트를 한 화면에. 숫자는 분석 스크립트가 만든 output/*.md·csv를 그대로 읽는다(src/results_view.py).
"""
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import results_view as R  # noqa: E402
from ui import common as C  # noqa: E402
from ui import result_charts as RC  # noqa: E402
from ui.common import rc  # noqa: E402

C.inject_css()


@st.cache_data(show_spinner=False)
def load():
    return R.load_part1(), R.load_sim(), R.load_backtest(), R.scatter_data(), R.load_power()


P1, SIM, BT, SC, PW = load()
names = C.project_names()
x_row = P1.reg[P1.reg["변수"] == "투입률(z)"].iloc[0]
lo_pct, hi_pct = R.pct_from_log(x_row["하한"]), R.pct_from_log(x_row["상한"])
sim = SIM.table
big_main = float(sim[(sim["시나리오"] == "큰 효과") & sim["모형"].str.startswith("주모형")]["유의 판정(%)"].iloc[0])
zero_main = float(sim[(sim["시나리오"] == "효과 0") & sim["모형"].str.startswith("주모형")]["유의 판정(%)"].iloc[0])
zero_raw = float(sim[(sim["시나리오"] == "효과 0") & (sim["모형"] == "통제 없음")]["유의 판정(%)"].iloc[0])
pw = PW.table.set_index("표본")
raw_ratio = float(P1.models.iloc[-1]["계수"]) / float(x_row["계수"])     # 통제 없는 모형 계수 ÷ 주모형 계수
w0 = BT.weights.iloc[0]
n_proj = len(BT.projects)
n_up = int((BT.projects["delta"] > 0).sum())

C.header("분석 결과", ["1부 가설 검증 · 2부 추천 백테스트", "가상데이터"], section="분석",
         desc="실무질문 — 비슷한 프로젝트 경험이 있는 인력을 더 많이 투입하면 원가 성과(CPI)가 좋아지는가, "
              "그리고 추천 시스템이 그런 배치를 늘릴 수 있는가 — 에 대한 분석 결과입니다.")

# ---------------------------------------------------------------- 개요 줄
C.overview(
    C.hero("유사경험 투입률 1표준편차(+%.1f%%p)당 CPI" % P1.sd_pp, f"{P1.cpi_per_sd:+.2f}", "%",
           sub=f"주모형 계수 {x_row['계수']:.4f} · HC3 표준오차 {x_row['SE']:.4f} · t {x_row['t']:.2f} (n={P1.n})",
           flag="5% 수준 비유의"),
    [C.kpi("95% 신뢰구간(CPI 변화)", f"{lo_pct:+.1f} ~ {hi_pct:+.1f}", "%", sub=f"0을 포함 · p = {x_row['p']:.3f}"),
     C.kpi("설명력 R²", f"{P1.r2:.3f}", sub=f"통제: 과거평가·경력·착수연도·군집 · VIF 최대 {P1.vif['VIF'].map(R.num).max():.1f}"),
     C.kpi("검출률(큰 효과일 때)", f"{big_main:.1f}", "%", sub=f"{PW.n80}건이면 80% 이상 검출"),
     C.kpi("거짓 양성(효과 0일 때)", f"{zero_main:.1f}", "%", sub=f"통제 없는 모형은 {zero_raw:.1f}%"),
     C.kpi("백테스트 유사경험 투입률", f"{R.num(w0['실제']):.1f} → {R.num(w0['추천']):.1f}", "%",
           sub=f"실제 팀 → 추천 팀 · 무작위 가용 {R.num(w0['무작위 가용']):.1f}% · {n_up}/{n_proj}건 개선"),
     C.kpi("환산 CPI 변화(참고치)", f"{BT.cpi_pct:+.2f}", "%", sub=f"계수 95% 구간 {BT.cpi_lo:+.2f} ~ {BT.cpi_hi:+.2f}% · 0 포함")],
    "결론 요약",
    ["가설과 같은 방향 · 모든 분석에서 양(+)이고 규모·지역·과거평가를 통제해도 남지만, 5% 수준에서 유의하지 않아 크기는 확정하지 않음",
     f"통제가 결과를 바꿈 · 통제를 빼면 효과가 {raw_ratio:.1f}배로 부풀고, 효과가 없어도 유의로 판정(표본을 늘리면 더 늘어남)",
     f"80건으로는 참 효과도 절반만 검출 · 약 {PW.n80}건이면 80%, 190건이면 {pw.loc[190, '큰 효과 검출률(%)']:.1f}% 검출(아래 표본 크기별 모의 실험)",
     "추천 로직은 의도대로 동작 · 같은 시점에 비어 있던 사람을 무작위로 고를 때보다 유사경험 투입이 크게 늘어남",
     "연관이지 인과가 아님 · 모든 수치는 가상데이터(봉인 시나리오)에서 나온 값"])


def weight_label(s: str) -> str:
    """'기본 (상품40·발주처35·지역25)' → '기본 40·35·25', '동일 (각 1/3)' → '동일 1/3씩'(표 첫 칸이 여러 줄로 접히지 않게)."""
    import re
    name = s.split("(")[0].strip()
    nums = re.findall(r"\d+", s.split("(", 1)[1]) if "(" in s else []
    if "1/3" in s:
        return f"{name} 1/3씩"
    return f"{name} {'·'.join(nums)}" if nums else s


def cl_legend() -> str:
    """군집 범례: 색과 모양을 함께(색만으로 구분하지 않음)."""
    shp = {"circle": '<circle cx="6" cy="6" r="5"/>', "square": '<rect x="1.5" y="1.5" width="9" height="9"/>',
           "triangle-up": '<polygon points="6,1 11,11 1,11"/>'}
    items = "".join(f'<span><svg width="12" height="12" viewBox="0 0 12 12" fill="{c}" aria-hidden="true">{shp[s]}</svg>{C.esc(n)}</span>'
                    for (n, c), s in zip(RC.CL_COLORS.items(), RC.CL_SHAPES))
    return (f'<div class="lgd" style="display:flex;flex-wrap:wrap;gap:4px 14px;align-items:center;font-size:.78rem;color:{C.INK2}">'
            + items.replace("<span>", '<span style="display:inline-flex;align-items:center;gap:5px">')
            + f'<span style="color:{C.MUTED}">선 = 군집 안 단순 추세 · 세로축 = 준공 CPI</span></div>')


# ---------------------------------------------------------------- 1줄: 가설·모형 | 산점도
a1, a2 = st.columns([1, 1.6])
with a1.container(key="panel_rhyp", border=True):
    C.panel_title("가설과 분석 모형", right="1부 · 프로젝트 단위")
    st.markdown(
        '<div class="rnote" style="display:block"><b>H1</b> 유사경험 인력 투입률이 높은 프로젝트일수록 준공 원가 성과(CPI)가 높다</div>'
        + C.mini_table(["구분", "변수"], [
            ["결과(Y)", "log(준공 CPI) · CPI = 실적 원가 대비 기성(1 이상 = 예산 절감)"],
            ["설명(X)", "유사경험 투입률(표준화) = 유사경험자 M/M ÷ 전체 M/M. 유사경험자 = 상품·발주처·지역 중 2개 이상 같은 프로젝트 경험"],
            ["통제", "팀 평균 과거평가 · 팀 평균 경력연수 · 착수연도 · 프로젝트 군집(규모·지역·발주처 유형)"],
            ["추정", "OLS, HC3 강건 표준오차 · 군집은 Gower 거리 + 계층적 군집(실루엣으로 3개)"],
            ["보조", "공기지연율(%) 같은 모형 · 투입률 구간·핵심직책 유사경험(탐색)"],
            ["데이터", f"가상 프로젝트 {P1.n}건(1부 분석 표본). 효과 시나리오는 분석 뒤에 공개하도록 봉인"]],
            left=(1,), strong=(0,), nowrap=(0,)),
        unsafe_allow_html=True)
    st.caption("군집을 통제하는 이유: 해외 대형 프로젝트는 유사경험자가 적고 CPI도 낮아, 통제하지 않으면 규모·지역 차이가 투입률 효과처럼 보입니다.")

with a2.container(key="panel_rsc", border=True):
    C.panel_title(f"유사경험 투입률과 준공 CPI ({len(SC)}건)", right="점에 마우스를 올리면 프로젝트")
    sc = SC.assign(name=SC["project_id"].map(names).fillna(SC["project_id"]))
    st.markdown(cl_legend(), unsafe_allow_html=True)
    st.altair_chart(RC.scatter(sc), width="stretch",
                    alt="가상 프로젝트 80건의 유사경험 투입률과 준공 CPI 산점도. 군집마다 투입률이 높을수록 CPI가 조금 높은 경향")
    st.markdown(C.mini_table(["군집", "프로젝트", "해외 비율", "평균 계약금액(억)", "평균 투입률", "평균 CPI"],
                             [[R.CLUSTER_NAMES[int(r["군집"])], r["프로젝트 수"], r["해외 비율"], f"{R.num(r['평균 계약금액(억)']):,.0f}",
                               f"{R.num(r['평균 투입률']):.0%}", r["평균 CPI"]] for _, r in P1.clusters.iterrows()],
                             num=(1, 2, 3, 4, 5), nowrap=(0,)), unsafe_allow_html=True)

# ---------------------------------------------------------------- 2줄: 회귀 표 | 강건성
b1, b2 = st.columns([1.4, 1])          # 회귀 표가 1366px에서도 이름 한 줄로 들어가게(1.15:1이면 42px 넘침)
with b1.container(key="panel_rreg", border=True):
    C.panel_title("주모형 회귀 결과", right=f"log(CPI) · OLS · HC3 · n={P1.n} · R² {P1.r2:.3f}")
    vif = dict(zip(P1.vif["변수"], P1.vif["VIF"]))
    rows = []
    for _, r in P1.reg.iterrows():
        nm = C.RawHTML(f"<b>{C.esc(r['변수'])}</b>") if r["변수"] == "투입률(z)" else r["변수"]
        k = 2 if r["변수"] == "절편" else 4          # 절편은 값이 커서 소수 두 자리(변수 이름 칸이 좁아져 여러 줄로 접히지 않게)
        rows.append([nm, f"{r['계수']:+.{k}f}", f"{r['SE']:.{k}f}", f"{r['t']:.2f}", f"{r['p']:.3f}",
                     f"[{r['하한']:+.{k}f}, {r['상한']:+.{k}f}]", vif.get(r["변수"], "")])
    st.markdown(C.mini_table(["변수", "계수", "표준오차", "t", "p", "95% 구간", "VIF"], rows,
                             num=(1, 2, 3, 4, 6), nowrap=(0, 1, 2, 3, 4, 5, 6), big=True), unsafe_allow_html=True)
    d0 = P1.delay.iloc[0]
    st.caption(f"투입률은 표준화(1 = {P1.sd_pp}%p). 계수 {x_row['계수']:.4f} → CPI 약 {P1.cpi_per_sd:+.2f}%. "
               f"p는 t분포(자유도 {P1.df_resid}), 95% 구간은 계수 ± 1.96 × HC3 표준오차. VIF가 모두 5 미만이라 다중공선성 문제는 작습니다. "
               f"보조 결과: 공기지연율 모형의 투입률 계수 {d0['계수']}(t {d0['t']}) — 일정 성과와는 관계가 보이지 않습니다.")

with b2.container(key="panel_rrob", border=True):
    C.panel_title("강건성 — 통제 방식에 따른 투입률 효과", right="CPI 변화(%) · 1표준편차당 · 95% 구간")
    m = P1.models.assign(est=P1.models["계수"].map(R.pct_from_log), lo=P1.models["하한"].map(R.pct_from_log),
                         hi=P1.models["상한"].map(R.pct_from_log))
    st.altair_chart(RC.ci_rows(m, "모형", "est", "lo", "hi", emph="주모형(군집 통제)", fmt="+.1f", unit="%", zero=0.0, height=200),
                    width="stretch", alt="모형 4개의 투입률 효과와 95% 구간: 통제를 줄일수록 효과가 커지고, 주모형만 구간이 0을 포함")
    st.markdown(C.mini_table(["모형", "계수", "표준오차", "R²"],
                             [[r["모형"], f"{r['계수']:.4f}", f"{r['SE']:.4f}", f"{r['R²']:.3f}"] for _, r in P1.models.iterrows()],
                             num=(1, 2, 3)), unsafe_allow_html=True)
    st.caption("통제를 덜 할수록 계수가 커집니다(규모·지역 차이가 섞임). 방향은 네 모형 모두 같고, 주모형에서만 구간이 0을 포함합니다.")

def sig_bar(v: float) -> "C.RawHTML":       # 막대 + 소수 한 자리(mini_table bars는 정수로 반올림해 4.4%가 4%로 보였다)
    return C.RawHTML(f'<span class="mb"><i style="width:{v:.0f}%"></i></span><span class="mp">{v:.1f}%</span>')


# ---------------------------------------------------------------- 3줄: 탐색 분석 | 검출력 모의 실험
c1, c2 = st.columns([0.92, 1.08])      # 모의 실험 표가 1366px에서 넘치지 않게(1:1이면 4px 넘침)
with c1.container(key="panel_rexp", border=True):
    C.panel_title("탐색 분석 — 구간·핵심직책·군집 안 비교", right="가설 검정이 아닌 참고")
    t = P1.tertile.assign(est=P1.tertile["평균 CPI"].map(R.num), lo=P1.tertile["95% CI 하한"].map(R.num),
                          hi=P1.tertile["95% CI 상한"].map(R.num))
    t["label"] = [f"{g} ({rg})" for g, rg in zip(t["구간"], t["투입률 범위"])]
    st.markdown(f'<div class="sub">투입률 삼분위별 평균 CPI와 95% 구간 (기준선 CPI 1.0)</div>', unsafe_allow_html=True)
    st.altair_chart(RC.ci_rows(t, "label", "est", "lo", "hi", emph=t["label"].iloc[-1], fmt=".3f", unit="", zero=1.0, height=150),
                    width="stretch", alt="투입률 하위·중위 1/3은 평균 CPI 0.95, 상위 1/3은 1.01")
    w = P1.within
    st.markdown(C.titled("군집 안 비교(투입률 상위 절반 − 하위 절반)",
                         C.mini_table(["군집", "상위·하위 n", "CPI 차이", "Cohen d", "p(Welch)"],
                                      [[R.CLUSTER_NAMES[int(r["군집"])], f"{r['상위 n']} · {r['하위 n']}", f"{R.num(r['차이']):+.3f}",
                                        r["Cohen d"], r["p값(Welch)"]] for _, r in w.iterrows()], num=(2, 3, 4), nowrap=(1,))),
                unsafe_allow_html=True)
    st.caption(P1.within_note.replace("군집 크기로 가중한", "군집 크기로 가중하면") + ". 상위 1/3 구간과 핵심직책 유사경험 3~4명 팀"
               f"(평균 CPI {P1.keyrole.iloc[-1]['평균CPI']}, {P1.keyrole.iloc[-1]['n']}건)의 CPI가 높지만, 탐색 결과라 가설 검정으로 쓰지 않습니다.")

with c2.container(key="panel_rsim", border=True):
    C.panel_title("검출력 모의 실험 — 이 분석이 효과를 잡아낼 수 있나", right="시나리오 3개 × 1,000회")
    rows = [[r["시나리오"], "주모형(통제)" if r["모형"].startswith("주모형") else "통제 없음", r["참 효과"], r["추정 평균"],
             r["95% CI 포함률"], sig_bar(r["유의 판정(%)"])] for _, r in sim.iterrows()]
    st.markdown(C.mini_table(["시나리오", "모형", "참 효과", "추정 평균", "95% 구간 포함률", "유의 판정 비율"], rows,
                             num=(2, 3, 4), nowrap=(0, 1, 2, 3, 4, 5), big=True), unsafe_allow_html=True)
    st.caption(f"같은 표본 구조(80건)에 참 효과를 바꿔 넣고 1,000번 다시 분석했습니다. 효과 0일 때 유의 판정 비율 = 거짓 양성, "
               f"효과가 있을 때 = 검출률. 주모형은 거짓 양성이 {zero_main:.1f}%로 5% 수준을 지키지만, 큰 효과도 {big_main:.0f}%만 잡아냅니다. "
               f"통제 없는 모형은 검출률이 높아 보여도 효과 0에서 {zero_raw:.1f}%를 잘못 유의로 판정하고 추정이 위로 치우칩니다. "
               f"본 분석 데이터에 넣은 시나리오는 ‘{SIM.sealed}’(분석 뒤 공개) — 주모형 추정 {x_row['계수']:.4f}은 참 효과 근처입니다.")

# ---------------------------------------------------------------- 3-2줄: 표본 크기별 검출률(전체 폭)
with st.container(key="panel_rpow", border=True):
    C.panel_title("표본 크기별 검출률 — 몇 건이 쌓이면 판정할 수 있나", right="보충 모의 실험 · 표본 크기 4개 × 시나리오 3개 × 1,000회")
    pt = PW.table
    st.markdown(C.mini_table(
        ["준공 프로젝트(건)", "큰 효과 검출률", "작은 효과 검출률", "효과 0 거짓 판정 · 주모형", "효과 0 거짓 판정 · 통제 없음",
         "추가로 필요한 건수", "쌓이는 기간(연 8건 / 연 11건)"],
        [[C.RawHTML(f"<b>{r['표본']}</b>") if r["표본"] == PW.n80 else r["표본"], sig_bar(r["큰 효과 검출률(%)"]), sig_bar(r["작은 효과 검출률(%)"]),
          sig_bar(r["효과 0 거짓 판정 · 주모형(%)"]), sig_bar(r["효과 0 거짓 판정 · 통제 없음(%)"]), r["추가 필요(건)"],
          r["쌓이는 기간(연 8건 / 연 11건)"]] for _, r in pt.iterrows()],
        num=(0, 5), nowrap=(0, 1, 2, 3, 4, 5, 6), big=True), unsafe_allow_html=True)
    st.caption(f"본 분석(80건)은 바꾸지 않고, 80건의 프로젝트 특성을 n건만큼 복원추출해 같은 모형으로 1,000번 다시 분석했습니다. "
               f"비율은 ‘양(+) 방향으로 유의’한 비율 — 효과가 있으면 검출률, 효과 0이면 ‘효과가 있다’는 거짓 판정률입니다. "
               f"봉인 시나리오(큰 효과)는 약 {PW.n80}건이면 80% 이상 잡히지만, 기록이 완비된 준공 프로젝트가 연 8건 정도 쌓이는 속도로는 수년이 걸립니다. "
               f"통제 없는 모형은 표본이 늘수록 거짓 판정이 늘어(300건 {pw.loc[300, '효과 0 거짓 판정 · 통제 없음(%)']:.0f}%) 데이터를 더 모아도 혼동은 사라지지 않습니다. "
               "주모형의 효과 0 거짓 판정이 1% 미만인 것은 추정이 0보다 약간 낮게 치우치기(보수적) 때문입니다. "
               f"80건 행은 복원추출 결과라 위 모의 실험의 {big_main:.1f}%와 조금 다릅니다.")


# ---------------------------------------------------------------- 4줄: 추천 백테스트(전체 폭)
with st.container(key="panel_rbt", border=True):
    C.panel_title("추천 백테스트 — 착수 시점 정보만으로 다시 골랐다면", right=f"최근 착수 {n_proj}건 · 2부 추천 로직")
    wt = BT.weights
    st.markdown('<div class="subtw">' + C.mini_table(["가중치(상품·발주처·지역)", "실제 팀", "추천 팀", "무작위 가용", "추천 − 실제", "95% 구간(부트스트랩)",
                              "개선 프로젝트", "충원율", "실제 팀 재현율"],
                             [[weight_label(r["가중치"]), r["실제"], r["추천"], r["무작위 가용"], r["추천−실제(평균)"],
                               r["95% 구간(부트스트랩)"], r["개선 프로젝트"], r["충원율"], r["실제 팀 재현율"]] for _, r in wt.iterrows()],
                             num=(1, 2, 3, 4, 6, 7, 8), nowrap=(0, 1, 2, 3, 4, 5, 6, 7, 8), strong=(2,), big=True) + "</div>",
                unsafe_allow_html=True)
    d1, d2 = st.columns([1, 1.6], gap="medium")
    with d1:
        st.markdown(
            '<div class="rnote" style="margin-top:4px;display:block">'
            "<b>설계</b> 1부 표본 중 최근 착수 15건. 착수월 이전에 시작한 투입만 보고(대상·이후 프로젝트 숨김), 직무별 실제 인원 수만큼 "
            "요청 기간 내내 비어 있는 후보 중 점수 상위를 고름. 비교: 실제 팀 · 추천 팀 · 같은 가용 후보 무작위(200회 평균). "
            "후보가 모자라면 미충원으로 두고 분모에 넣음(추천에 불리한 보수적 처리).<br>"
            f"<b>CPI 환산</b> {C.esc(BT.cpi_text)} — 참고치.<br>"
            f"<b>점검</b> 1부 투입률과 {C.esc(BT.check_text.split('.')[0])}.</div>", unsafe_allow_html=True)
    with d2:
        pr = BT.projects.sort_values(["start_month", "project_id"]).copy()
        pr["name"] = pr["project_id"].map(names).fillna(pr["project_id"])
        pr["start"] = pr["start_month"].map(rc.month_label)
        st.markdown(C.legend([(c, s) for s, c in RC.BT_COLORS.items()], tail="프로젝트별 유사경험 투입률(%) · 착수 순"),
                    unsafe_allow_html=True)
        st.altair_chart(RC.dumbbell(pr[["name", "start", "team", "x_actual", "x_rec", "x_rand", "delta"]]), width="stretch",
                        alt=f"백테스트 {n_proj}건 모두 추천 팀의 유사경험 투입률이 실제 팀보다 높고, 무작위 가용 구성은 가장 낮음")
    st.caption("추천은 유사경험 점수가 높은 사람을 고르므로 투입률이 오르는 것은 설계상 당연합니다. 이 실험이 보여 주는 것은 크기가 아니라 "
               "로직이 의도대로 동작하고, 같은 시점에 비어 있던 사람을 무작위로 고를 때보다 높다는 점입니다.")

# ---------------------------------------------------------------- 5줄: 해석과 한계(전체 폭)
with st.container(key="panel_rlim", border=True):
    C.panel_title("해석과 한계", right="결과를 읽을 때")
    items = ["**가상데이터**: 모든 수치는 시드를 고정해 만든 가상 프로젝트·인력에서 나온 값입니다. 실제 조직의 성과를 보여 주지 않습니다.",
             "**연관 ≠ 인과**: 관찰 자료의 회귀라 역인과(성과가 좋을 것 같은 프로젝트에 경험자를 먼저 배치)와 누락변수(현장 난이도·발주처 관계)를 배제하지 못합니다.",
             f"**검정력**: 표본 {P1.n}건에서는 큰 효과도 {big_main:.0f}%만 검출됩니다. ‘유의하지 않음’은 ‘효과 없음’이 아닙니다. 80% 검출에는 약 {PW.n80}건이 필요합니다.",
             "**측정**: CPI는 원가 성과의 한 지표이며, 유사경험 판정(세 기준 중 2개 일치)은 경험의 질(역할·기간)을 다 담지 못합니다."]
    items += ["**백테스트**: 추천 팀의 투입률이 오른 것은 로직이 경험자를 고르기 때문입니다. 성과가 좋아진다는 근거는 1부의 비유의한 추정치뿐이라 CPI 환산값은 참고치입니다.",
              "**가용 가정**: 착수 시점에 확정된 투입만으로 가용을 봤습니다. 이후 생긴 투입은 알 수 없어, 실제로는 추천 후보가 이미 다른 곳에 배정됐을 수 있습니다.",
              "**쏠림**: 추천이 같은 소수 인력에 몰릴 수 있습니다. 유사경험이 적은 인력의 새 경험 기회는 따로 검토해야 합니다."]
    st.markdown("\n".join(f"- {s}" for s in items))
    st.caption("데이터 출처: 본 과제를 위해 만든 가상데이터(src/01_generate_data.py, 시드 고정). 분석 코드: src/02_part1_analysis.py · "
               "03_simulation.py · 05_backtest.py · 06_power_by_n.py, 결과 파일: output/part1_results.md · part1_simulation.md · part1_power_by_n.md · part2_backtest.md.")
