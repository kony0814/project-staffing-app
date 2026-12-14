"""장기 인력 (현황판 › 인력 현황판 › 장기 인력) — 순환 관리.

2026-12-14 사용자 요청: '장기·핵심 인력' 한 화면에서 분리. 이 화면은 장기 연속 투입자의 순환(휴식·교대)에 집중한다.
- 장기 인력 = 공백 2개월 이하로 이어진 연속 투입 60개월 이상(사용자 확정, 왼쪽 조건에서 조정 — 인력 현황판과 같은 값 공유).
- 검토 신호(ops_views.rest_review): 휴식 없이 다음 배정 · 현장 계속(순환 검토) · Demob 때 휴식 가능 · 다음 배정 전 공백.
  번아웃 판정이 아니라 일정으로 본 검토 대상이다.
- 순환 여력: 같은 직무의 6개월 수급(가용 − 소요, 수급 화면과 같은 계산). 여유가 없으면 교대할 사람을 구하기 어렵다.
"""
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ui import cand_table as CT  # noqa: E402
from ui import common as C  # noqa: E402
from ui import person_pop as PPOP  # noqa: E402
from ui.common import AS_OF, ov, rc  # noqa: E402

C.inject_css()
data, pos_all = C.load_ops()
names = C.project_names()
PNAME = C.person_names()
lm0 = int(st.session_state.get("_long", ov.LONG_RUN_MONTHS))

with C.side_panel("장기 인력 조건", "long"):
    lm_in = st.number_input("장기 근무자 기준(연속 투입 개월)", 12, 240, lm0, step=12,
                            help="공백 2개월 이하로 이어진 연속 투입 기간이 이 값 이상이면 장기 근무자입니다. 인력 현황판과 같은 값을 씁니다.")
    sig_sel = st.multiselect("검토 신호", ov.REST_ORDER, placeholder="전체")
    jobs_sel = st.multiselect("직무", C.JOB_ORDER, placeholder="전체")
lm = int(lm_in)
st.session_state["_long"] = lm
ps = C.get_status(AS_OF, lm)
P = ps.set_index("person_id")
EXP = PPOP.recent_exp(data, names, AS_OF)
rr = ov.rest_review(ps)
gap = ov.job_gap(data, pos_all, AS_OF, ps=ps).set_index("job")
sig_n = rr["signal"].value_counts()
n_long = len(rr)
n_norest = int(sig_n.get(ov.REST_NOREST, 0))
SIG_TONE = {ov.REST_NOREST: "no", ov.REST_STAY: "soon", ov.REST_DEMOB: "ok", ov.REST_GAP: "ok"}
SIG_COLOR = {ov.REST_NOREST: "#C2362F", ov.REST_STAY: C.AMBER, ov.REST_DEMOB: C.TEAL, ov.REST_GAP: C.LBLUE}

C.header("장기 인력", [f"기준월 {rc.month_label(AS_OF)}", f"장기 기준 {lm}개월"], section="현황판 › 인력 현황판",
         desc="오래 쉬지 못하고 이어서 투입된 인력의 순환(휴식·교대) 시점을 봅니다. 검토 신호는 번아웃 판정이 아니라 일정으로 본 검토 대상입니다.")

# ---------------------------------------------------------------- 직무별 장기 인원과 순환 여력
jt = (rr.groupby("job").agg(n_long=("person_id", "size"), norest=("signal", lambda s: (s == ov.REST_NOREST).sum()),
                            stay=("signal", lambda s: (s == ov.REST_STAY).sum())).reset_index())
jt["n_job"] = jt["job"].map(ps.groupby("job").size())
jt["share"] = jt["n_long"] / jt["n_job"]
jt["gap"] = jt["job"].map(gap["gap"]).fillna(0).astype(int)
jt = C.sort_jobs(jt)
no_room = jt[jt["gap"] <= 0]

# ---------------------------------------------------------------- 개요 줄
facts = []
if n_long:
    t0 = rr.sort_values(["run_months", "person_id"], ascending=[False, True]).iloc[0]
    facts.append(f"연속 투입 최장 · {C.person_label(t0['person_id'])} {t0['job']} {int(t0['run_months'])}개월"
                 + (f" ({t0['cur_project']})" if isinstance(t0["cur_project"], str) else ""))
nr_job = rr[rr["signal"] == ov.REST_NOREST]["job"].value_counts().sort_index().sort_values(ascending=False, kind="stable")
if len(nr_job):
    facts.append("휴식 없이 다음 배정이 많은 직무 · " + " · ".join(f"{j} {n}명" for j, n in nr_job.head(3).items()))
if len(jt):
    hi = jt.sort_values(["share", "job"], ascending=[False, True]).iloc[0]
    facts.append(f"장기 비율이 가장 높은 직무 · {hi['job']} ({int(hi['n_long'])}/{int(hi['n_job'])}명, {hi['share']:.0%})")
ending = rr[rr["cur_end"] <= AS_OF + C.HORIZON]
if len(ending):
    peak = ending["cur_end"].value_counts().sort_index().sort_values(ascending=False, kind="stable")
    facts.append(f"현재 프로젝트 종료가 몰린 달 · {C.month_label(peak.index[0])} {int(peak.iloc[0])}명 (순환 기회)")
facts.append(f"핵심직책 이력자 중 장기 · {int((rr['key_roles'] != '').sum())}명 (핵심직책 현황은 ‘핵심 인력’ 화면)")

C.overview(
    C.hero("휴식 없이 다음 배정", n_norest, "명",
           sub=f"장기 연속 투입 {n_long}명 중 · 6개월 안 종료 후 {ov.GAP_TOL}개월 안에 다음 프로젝트", flag="순환 검토" if n_norest else "",
           meter=(n_norest / n_long) if n_long else None, meter_labels=(f"휴식 없이 {n_norest}명", f"장기 {n_long}명")),
    [C.kpi("장기 연속 투입", n_long, "명", sub=f"전체 {len(ps):,}명의 {n_long / len(ps):.0%} · 기준 {lm}개월"),
     C.kpi("현장 계속(순환 검토)", int(sig_n.get(ov.REST_STAY, 0)), "명", sub="현재 프로젝트가 6개월 넘게 이어짐"),
     C.kpi("Demob 때 휴식 가능", int(sig_n.get(ov.REST_DEMOB, 0)), "명", sub="6개월 안 종료 · 후속 미배정"),
     C.kpi("다음 배정 전 공백", int(sig_n.get(ov.REST_GAP, 0)), "명", sub=f"종료 후 {ov.GAP_TOL + 1}개월 이상 쉼"),
     C.kpi("평균 연속 투입", f"{rr['run_months'].mean():.0f}" if n_long else "-", "개월",
           sub=f"최장 {int(rr['run_months'].max()) if n_long else 0} · 120개월 이상 {int((rr['run_months'] >= 120).sum())}명"),
     C.kpi("교대 여력 없는 직무", len(no_room), "개", tone="warn" if len(no_room) else "", flag="여력 없음",
           sub="장기자가 있는 직무 중 6개월 수급 부족")],
    "주목할 점", facts)

# ---------------------------------------------------------------- 1줄: 월별 순환 시점 | 검토 신호·연속 기간
c1, c2 = st.columns([2, 1])
with c1.container(key="panel_rcal", border=True):
    C.panel_title("순환 시점 — 장기 인력의 현재 프로젝트 종료 월", right="6개월 안 · 쌓은 막대 = 검토 신호")
    segs = [ov.REST_NOREST, ov.REST_GAP, ov.REST_DEMOB]                 # 6개월 안 종료자는 이 셋 중 하나
    months = [AS_OF + k for k in range(C.HORIZON + 1)]
    by_m = {m: ending[ending["cur_end"] == m]["signal"].value_counts() for m in months}
    mx = max([int(v.sum()) for v in by_m.values()] + [1])
    cols_html, labs = "", ""
    for m in months:
        v = by_m[m]
        tot = int(v.sum())
        bars = "".join(f'<i title="{C.esc(s)} {int(v.get(s, 0))}명" style="display:block;height:{v.get(s, 0) / mx * 140:.0f}px;background:{SIG_COLOR[s]}"></i>'
                       for s in segs if v.get(s, 0))
        cols_html += (f'<div style="display:flex;flex-direction:column;justify-content:flex-end;align-items:center;height:100%">'
                      f'<b style="font-size:.8rem;color:{C.INK};margin-bottom:3px">{tot or ""}</b>'
                      f'<div style="width:56%;display:flex;flex-direction:column-reverse">{bars}</div></div>')
        y, mo = C.month_label(m).split("-")
        labs += f'<div style="text-align:center;font-size:.76rem;color:{C.INK2};font-weight:600">{y[2:]}.{mo}</div>'
    st.markdown(C.legend([(SIG_COLOR[s], s) for s in segs], tail=f"그 뒤 종료(현장 계속) {int(sig_n.get(ov.REST_STAY, 0))}명은 막대에 없음")
                + f'<div style="display:grid;grid-template-columns:repeat({len(months)},1fr);gap:10px;height:170px;'
                  f'border-bottom:1px solid #D5DCE6;margin-top:8px">{cols_html}</div>'
                + f'<div style="display:grid;grid-template-columns:repeat({len(months)},1fr);gap:10px;margin-top:6px">{labs}</div>',
                unsafe_allow_html=True)
    st.caption("현재 프로젝트가 끝나는 달이 순환(휴식·교대)을 넣기 좋은 시점입니다. 빨강(휴식 없이 다음 배정)은 다음 프로젝트 시작을 늦추거나 다른 사람으로 바꿀지 먼저 검토하세요.")

with c2.container(key="panel_rsig", border=True):
    C.panel_title("검토 신호", right=f"{n_long}명")
    mxs = max([int(sig_n.get(s, 0)) for s in ov.REST_ORDER] + [1])
    st.markdown("".join(C.hbar(s, int(sig_n.get(s, 0)), mxs, SIG_COLOR[s], "", f"{int(sig_n.get(s, 0))}명", 132, 44) for s in ov.REST_ORDER),
                unsafe_allow_html=True)
    bins = [(lm, lm + 29), (lm + 30, lm + 59), (lm + 60, lm + 89), (lm + 90, 10 ** 4)]
    cnt_b = [int(rr["run_months"].between(a, b).sum()) for a, b in bins]
    st.markdown('<div class="sub" style="margin-top:10px">연속 투입 기간</div>'
                + "".join(C.hbar(f"{a}~{b}개월" if b < 10 ** 4 else f"{a}개월 이상", n, max(cnt_b + [1]), C.BLUE, "", f"{n}명", 132, 44)
                          for (a, b), n in zip(bins, cnt_b)), unsafe_allow_html=True)

# ---------------------------------------------------------------- 2줄: 직무별 장기 인원과 교대 여력(전체 폭)
# 2026-12-14 디자인 점검: 12행 중 11행이 빨강(부족 N)이고 '휴식 없이 다음 배정' 숫자도 빨강이라 진짜 경고가 묻혔다.
# → 숫자는 진한 글자 굵게, 교대 여력만 수급 화면 판정 기준 색(부족 12↑ 빨강 · 5~11 주황 · 그 미만 회색 · 여유 초록).


def room_style(v) -> str:
    t = str(v)
    if t.startswith("여유"):
        return "color:#0F6B45;font-weight:600"
    if not t.startswith("부족"):
        return f"color:{C.INK2}"
    n = int(t.split()[-1])
    if n >= C.HIRE_AT:
        return "color:#B42318;font-weight:700"
    return "color:#8A5300;font-weight:600" if n >= C.ROTATE_AT else f"color:{C.INK2}"


with st.container(key="panel_rjobs", border=True):
    C.panel_title("직무별 장기 인원과 교대 여력", right="교대 여력 = 같은 직무 6개월 가용 − 소요(수급 화면과 같은 계산)")
    rows = [[r.job, int(r.n_job), int(r.n_long), f"{r.share:.0%}", int(r.norest), int(r.stay), (f"여유 +{r.gap}" if r.gap > 0 else ("0" if r.gap == 0 else f"부족 {-r.gap}"))]
            for r in jt.itertuples()]
    st.markdown(C.mini_table(["직무", "직무 인원", "장기 인원", "장기 비율", "휴식 없이 다음 배정", "현장 계속", "교대 여력"], rows,
                             left=(), num=(1, 2, 4, 5), strong=(0,), nowrap=(0, 3, 6), big=True,
                             styles={4: lambda v: f"color:{C.INK};font-weight:700" if v else "", 6: room_style},
                             bars=(), widths=C.equal_widths(1, 6, 84)),     # 2026-12-14 사용자 요청: 직무 인원~교대 여력 6칸 같은 폭
                unsafe_allow_html=True)
    st.caption(f"교대 여력이 ‘부족’인 직무는 같은 직무에서 바꿔 넣을 사람이 없어, 장기 인력 순환이 신규 채용·내부 재배치와 함께 검토돼야 합니다. "
               f"색은 수급 화면 판정 기준과 같습니다: 부족 {C.HIRE_AT}명 이상 빨강(경력 채용 검토), "
               f"{C.ROTATE_AT}~{C.HIRE_AT - 1}명 주황(내부 재배치), 그 미만 회색, 여유 초록.")

# ---------------------------------------------------------------- 3줄: 순환 검토 목록(전체 폭)
view = rr
if sig_sel:
    view = view[view["signal"].isin(sig_sel)]
if jobs_sel:
    view = view[view["job"].isin(jobs_sel)]
with st.container(key="panel_rlist", border=True):
    C.panel_title("장기 연속 투입자 — 순환 검토", right="검토 우선순위 → 연속 투입 긴 순 · 행에 마우스를 올리면 상세")
    C.filter_bar((sig_sel or ["검토 신호 전체"]) + (jobs_sel or []), len(view), n_long, "명", "조건은 왼쪽 메뉴에서 선택")
    LCOLS = [{"k": "id", "label": "이름 · 사번", "type": "id"}, {"k": "job", "label": "직무"}, {"k": "role", "label": "직책"},
             {"k": "run", "label": "연속 투입", "type": "num"}, {"k": "run_end", "label": "종료 때", "type": "num"},
             {"k": "cur", "label": "현재 프로젝트", "type": "proj"}, {"k": "end", "label": "종료", "type": "muted"},
             {"k": "next", "label": "다음 배정", "type": "proj"}, {"k": "signal", "label": "검토 신호", "type": "avail", "tone": "sig_tone"},
             {"k": "room", "label": "교대 여력"}]
    lrows = []
    RAE = rr.set_index("person_id")["run_at_end"]
    SIG = rr.set_index("person_id")["signal"]
    for p_ in view["person_id"]:
        d_ = PPOP.base_row(p_, P, PNAME, EXP)
        g_ = int(gap["gap"].get(d_["job"], 0))
        d_.update({"run_end": f"{int(RAE[p_])}개월", "signal": SIG[p_], "sig_tone": SIG_TONE.get(SIG[p_], ""),
                   "room": f"여유 +{g_}" if g_ > 0 else ("0" if g_ == 0 else f"부족 {-g_}")})
        lrows.append(d_)
    CT.candidate_table(lrows, LCOLS, "long_list", n_cond=0, height=min(38 * len(lrows) + 44, 520), foot=PPOP.FOOT,
                       exp_title="최근 투입 이력", empty="조건에 맞는 장기 연속 투입자가 없습니다.")
    st.caption(f"‘종료 때’ = 현재 프로젝트가 끝날 때의 연속 투입 개월. 검토 신호 — 휴식 없이 다음 배정: 6개월 안 종료 후 {ov.GAP_TOL}개월 안에 다음 프로젝트 · "
               "현장 계속: 현재 프로젝트가 6개월 넘게 이어짐(교대 배치 검토) · Demob 때 휴식 가능: 후속 미배정 · 다음 배정 전 공백: 종료 후 쉬는 기간이 있음.")
