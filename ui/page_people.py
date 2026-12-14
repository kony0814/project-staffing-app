"""인력 현황판.

2026-12-09 UX 검토:
- 인력 목록 행을 클릭하면 바로 옆 '선택 인력 상세'가 바뀐다(예전: 목록과 떨어진 사번 드롭다운).
- '주요 현황'은 옆 카드 숫자를 되풀이하지 않고 어느 직무·프로젝트·직책인지 적는다.
- 핵심 직책 카드의 빨간 글자는 가용 인원이 예정 공석보다 적을 때만(예전: 늘 빨강이라 경고 의미가 없었다).
- 월별 가용 막대는 24px 이하(dataviz 막대 굵기), 6개월 내 종료 표는 핵심 열(후속 미배정)을 앞쪽에.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui import common as C  # noqa: E402
from ui.common import AS_OF, ov, rc  # noqa: E402

C.inject_css()
data, pos = C.load_ops()
names = C.project_names()
PNAME = C.person_names()          # 가상 이름(2026-12-14 사용자 요청)

lm0 = int(st.session_state.get("_long", ov.LONG_RUN_MONTHS))

# ---------------------------------------------------------------- 인력 목록 조건(왼쪽 메뉴 아래)
with C.side_panel("인력 목록 조건", "people"):
    status_pick = st.radio("상태", ["전체", "투입", "가용 인력", "Demob 예정", "후속 배정"])
    jobs_sel = st.multiselect("직무", C.JOB_ORDER, placeholder="전체")
    roles_sel = st.multiselect("직책", C.ROLE_ORDER, placeholder="전체")
    q = st.text_input("사번·이름 검색", placeholder="예: E03, 김민")
    lm_in = st.number_input("장기 근무자 기준(연속 투입 개월)", 12, 240, lm0, step=12,
                            help="공백 2개월 이하로 이어진 연속 투입 기간이 이 값 이상이면 장기 근무자로 표시합니다. 위 지표에도 적용됩니다.")
    only_long = st.checkbox("장기 근무자만")
lm = int(lm_in)
st.session_state["_long"] = lm
ps = C.get_status(AS_OF, lm)
k = ov.kpis(ps)
gap = ov.job_gap(data, pos, AS_OF, ps=ps)
series = ov.horizon_series(data, pos, AS_OF, ps=ps)
short_total = int(gap["shortage"].sum())
kr = ov.key_role_status(data, pos, AS_OF, ps=ps)

C.header("인력 현황판", [f"기준월 {rc.month_label(AS_OF)}", f"인력 {k['total']:,}명"], section="현황판",
         desc="직무별 가동률, 가용 인력, Demob 예정 인력을 봅니다. 목록에서 사람을 클릭하면 옆에 상세가 나옵니다.")

# 직무별 가동(아래 1번 패널과 주요 현황에 같이 쓴다)
g = ps.groupby("job").agg(n=("person_id", "size"),
                          idle=("status", lambda s: (s == ov.ST_IDLE).sum()),
                          ret=("status", lambda s: (s == ov.ST_RET).sum())).reset_index()
g["util"] = (g["n"] - g["idle"]) / g["n"]
# 패널은 직무 순서를 고정한다(2026-12-11 사용자 요청: 사업 → 공사 총괄 → 공사 공종 → 설계 총괄 → 설계 공종, C.JOB_ORDER).
# 예전에는 가동률 높은 순이라 직무 위치가 데이터마다 바뀌었다. '가동률 최고'(주목할 점)는 따로 가동률 순으로 고른다.
g = C.sort_jobs(g)

# 주요 현황: 카드에 없는 '어느 직무·프로젝트·직책'을 적는다(모두 데이터에서 계산)
facts = []
hot = g.sort_values(["util", "job"], ascending=[False, True]).iloc[0]
facts.append(f"가동률 최고 · {hot['job']} {hot['util'] * 100:.1f}% (가용 인력 {int(hot['idle'])}명)")
ret_p = ps[ps["status"] == ov.ST_RET].groupby("cur_project_id").agg(n=("person_id", "size"), end=("cur_end", "max"))
if len(ret_p):
    rp_id = ret_p["n"].idxmax()
    rp = ret_p.loc[rp_id]
    facts.append(f"Demob 최다 프로젝트 · {names.get(rp_id, rp_id)} {int(rp['n'])}명 ({C.month_label(rp['end'])} 종료)")
long_ret = int((ps["long_flag"] & (ps["status"] == ov.ST_RET)).sum())
facts.append(f"장기 근무자 {k['long']}명 중 6개월 내 Demob 예정 {long_ret}명")
tight = kr.assign(margin=kr["available"] - kr["vacancies"]).sort_values("margin").iloc[0]
facts.append(f"핵심직책 여유 최소 · {tight['role']} 가용 {int(tight['available'])}명 / 예정 공석 {int(tight['vacancies'])}개")

top_job = gap.iloc[0]
C.overview(
    C.hero("가동률", f"{k['utilization'] * 100:.1f}", "%", sub=f"가용 인력 {k['idle']}명 ({k['idle'] / k['total']:.1%})",
           meter=k["utilization"], meter_labels=(f"투입 {k['busy']:,}명", f"전체 {k['total']:,}명")),
    [C.kpi("전체 인력", f"{k['total']:,}", "명", sub="기준월 재직 인원"),
     C.kpi("투입 중", f"{k['busy']:,}", "명", sub=f"후속 배정 확정 {k['booked']}명"),
     C.kpi("가용 인력", k["idle"], "명", sub="현재 미배치"),
     C.kpi("6개월 내 Demob 예정", k["return"], "명", sub="후속 미배정"),
     C.kpi("장기 근무자", k["long"], "명", sub=f"연속 투입 {lm}개월 이상"),
     C.kpi("6개월 내 부족 인원", short_total, "명", sub=f"최대 {top_job['job']} {int(top_job['shortage'])}명 · 수급 화면에서 검토",
           tone="warn", flag="부족")],
    "주목할 점", facts)

# ---------------------------------------------------------------- 직무별 가동 | (월별 가용 / 6개월 내 종료)
# 2026-12-11 사용자 제안: 세 칸 나란히(월별 가용·6개월 내 종료가 좁고 아래가 비었다) → 왼쪽 직무별 가동(긴 목록),
# 오른쪽은 월별 가용과 6개월 내 종료를 위아래 두 줄의 넓은 패널로.
c1, c2 = st.columns([1.3, 2])      # 12-11 사용자 요청: 직무별 가동을 넓게(예전 1:2)
with c1.container(key="panel_job", border=True):
    C.panel_title("직무별 가동 현황", right="사업 → 공사 → 설계 순")
    st.markdown(C.legend([("#1d4f9a", "투입"), ("#d4a24a", "6개월 내 Demob 예정"), ("#6fa3e6", "가용 인력")]), unsafe_allow_html=True)
    # 직군 묶음(2026-12-11 사용자 요청: '공사-토목·공사-건축…'처럼 직군 이름이 되풀이되지 않게). 왼쪽 띠에 직군 이름을 한 번만 쓰고
    # (아래 작은 글자 = 직군 가동률), 행에는 공종 이름(총괄·토목…)만. 행 높이는 패널 높이를 고르게 나눠 아래 빈 공간이 없다(CSS .jlist).
    cells = []
    for grp, gg in g.assign(_g=g["job"].map(lambda j: C.GROUP_OF_JOB.get(j, j))).groupby("_g", sort=False):
        nt, it = int(gg["n"].sum()), int(gg["idle"].sum())
        sub = "" if len(gg) == 1 else f"<span>가동 {(nt - it) / nt * 100:.1f}%</span>"
        cells.append(f'<div class="jgn" style="grid-row:span {len(gg)}"><b>{C.esc(grp)}</b>{sub}</div>')
        for r in gg.itertuples():
            trade = "" if r.job == "사업" else ("총괄" if r.job.endswith("총괄") else r.job.split("-", 1)[1])
            busy = r.n - r.idle - r.ret
            segs = "".join(f'<i style="width:{v / r.n * 100:.1f}%;background:{c}"></i>'
                           for v, c in ((busy, "#1d4f9a"), (r.ret, "#d4a24a"), (r.idle, "#6fa3e6")))
            tip = f"{r.job} · 투입 {busy} · Demob 예정 {r.ret} · 가용 {r.idle} / 전체 {r.n}명"
            cells.append(f'<div class="jt">{C.esc(trade)}</div><div class="jb" data-job="{C.esc(r.job)}" title="{C.esc(tip)}">{segs}</div>'
                         f'<div class="jv">{r.util * 100:.1f}% · 가용 {r.idle}</div>')
    st.markdown(f'<div class="jlist">{"".join(cells)}</div>', unsafe_allow_html=True)

with c2.container(key="panel_series", border=True):
    C.panel_title("월별 가용 인력 (누적)", right="가용 인력 + 후속 미배정 Demob 예정")
    mx = max(1, series["supply"].max())
    # 막대는 칸을 다 채우지 않는다(넓은 패널이라 24 → 32px). 첫 막대(지금)만 진하게.
    cols = "".join(f'<div class="col" style="white-space:nowrap"><b style="font-size:.72rem;color:{C.INK};margin-bottom:3px">{v}</b>'
                   f'<i style="width:32px;height:{v / mx * 145:.0f}px;border-radius:4px 4px 0 0;'
                   f'background:{"#1d4f9a" if i == 0 else "#8fb3e8"};display:block"></i>'
                   f'<span style="margin-top:5px">{"지금" if i == 0 else f"+{i}개월"}</span></div>'
                   for i, v in enumerate(series["supply"]))
    # 막대 아래 설명 줄은 뺐다(2026-12-11 사용자 요청). 무엇을 세는지는 제목 줄 오른쪽(가용 인력 + 후속 미배정 Demob 예정)에 있다.
    st.markdown(f'<div class="cols scols" style="height:190px;gap:4px">{cols}</div>', unsafe_allow_html=True)

with c2.container(key="panel_end", border=True):
    C.panel_title("6개월 내 종료 프로젝트 · Demob 예정", right="후속 미배정 많은 순")
    e = ps[ps["cur_end"] <= AS_OF + C.HORIZON].copy()
    t = e.groupby("cur_project_id").agg(종료=("cur_end", "max"), 종료인원=("person_id", "size"),
                                        미배정=("status", lambda s: int((s == ov.ST_RET).sum()))).reset_index()
    t["프로젝트"] = t["cur_project_id"].map(names)
    t["종료"] = t["종료"].map(C.month_label)
    t = t.sort_values(["미배정", "cur_project_id"], ascending=[False, True])
    t["배정"] = t["종료인원"] - t["미배정"]
    top = t.head(5)
    rest = t.iloc[5:]
    # 넓은 패널(2026-12-11)이라 프로젝트명이 한 줄에 들어가고, '후속 배정' 칸을 더해 종료 인원 = 후속 배정 + 후속 미배정이 한 줄에 보인다.
    # 핵심 열(후속 미배정 = Demob 예정)은 굵게, 맨 오른쪽.
    rows = [[r.프로젝트, r.종료, int(r.종료인원), int(r.배정), int(r.미배정)] for r in top.itertuples()]
    if len(rest):
        rows.append([f"외 {len(rest)}건", "", int(rest["종료인원"].sum()), int(rest["배정"].sum()), int(rest["미배정"].sum())])
    # 2026-12-14 사용자 요청: '후속 미배정' 칸만 넓었다 → 종료~후속 미배정 4칸 같은 폭(머리글은 '(Demob 예정)' 앞에서만 접음)
    st.markdown(C.mini_table(["프로젝트", "종료", "종료 인원", "후속 배정", "후속 미배정​(Demob 예정)"], rows, num=(2, 3, 4), strong=(4,),
                             nowrap=(1,), total_last=bool(len(rest)), widths=C.equal_widths(1, 4, 60)), unsafe_allow_html=True)
    st.caption(f"합계 {len(t)}건 · 후속 미배정 {int(t['미배정'].sum())}명. 종료 인원 중 다음 프로젝트가 정해진 인원은 후속 미배정에서 제외합니다.")

# ---------------------------------------------------------------- 인력 목록(행 클릭) | 선택 인력 상세
view = ps.copy()
if status_pick == "투입":
    view = view[view["status"].isin([ov.ST_BUSY, ov.ST_BOOKED, ov.ST_RET])]
elif status_pick != "전체":
    view = view[view["status"] == status_pick]
if jobs_sel:
    view = view[view["job"].isin(jobs_sel)]
if roles_sel:
    view = view[view["role"].isin(roles_sel)]
if q:
    view = view[view["person_id"].str.contains(q.strip(), case=False, regex=False)
                | view["person_id"].map(PNAME).fillna("").str.contains(q.strip(), regex=False)]
if only_long:
    view = view[view["run_months"] >= lm]
n_view = len(view)
view = view.head(500).reset_index(drop=True)          # 표에는 앞 500명까지

l1, l2 = st.columns([1.7, 1])
with l1.container(key="panel_list", border=True):
    C.panel_title("인력 목록", right="행을 클릭하면 오른쪽에 상세 · 머리글을 누르면 정렬")
    show = pd.DataFrame({
        "사번": view["person_id"], "이름": view["person_id"].map(PNAME).fillna(""), "직무": view["job"], "직책": view["role"], "상태": view["status"],
        "가용 시점": view["available_from"].map(lambda m: "" if pd.isna(m) else C.month_label(m)),
        "연속 투입(개월)": view["run_months"], "장기": np.where(view["run_months"] >= lm, "장기", ""),
        "핵심직책 이력": view["key_roles"], "현재 프로젝트": view["cur_project"]})
    C.filter_bar([status_pick] + jobs_sel + roles_sel + ([f"사번·이름 ‘{q}’"] if q else []) + (["장기 근무자만"] if only_long else []),
                 n_view, len(ps), "명", "조건은 왼쪽 메뉴에서 선택")
    lkey = "plist|" + "|".join([status_pick, ",".join(jobs_sel), ",".join(roles_sel), q, str(only_long), str(lm)])
    # 높이(2026-12-14 사용자 요청): 예전 430px 고정이라 옆 상세가 더 길면 목록 아래가 비었다 → 표가 패널의 남는 높이를 채운다
    # (목록 패널은 CSS contain:size로 줄 높이를 정하지 않고 옆 상세 패널 높이를 따른다)
    ev = st.dataframe(show, hide_index=True, width="stretch", height="stretch", key=lkey, on_select="rerun", selection_mode="single-row",
                      alt=f"인력 목록 {len(show):,}명(조건에 맞는 {n_view:,}명 중). 행을 고르면 옆에 상세가 나옵니다",
                      selection_default={"selection": {"rows": [0]}} if len(show) else None, placeholder="—",
                      # 정렬: 현재 프로젝트(이름)만 왼쪽, 나머지 가운데(C.tcol 참고)
                      column_config={"사번": C.tcol(60), "이름": C.tcol(62), "직무": C.tcol(78), "직책": C.tcol(60), "상태": C.tcol(78),
                                     # 가용 시점 70 → C.MONTH_W(74, Pretendard 숫자 폭), 핵심직책 이력 104 → 100으로 표 전체 폭 유지
                                     "가용 시점": C.tcol(C.MONTH_W), "연속 투입(개월)": C.ncol(96),
                                     "장기": C.tcol(44), "핵심직책 이력": C.tcol(100), "현재 프로젝트": C.tcol(left=True)})
    rows_sel = list(ev.selection.rows) if ev is not None and hasattr(ev, "selection") else []
    if n_view > 500:
        st.caption(f"조건에 맞는 {n_view:,}명 중 앞 500명만 표시합니다. 왼쪽 조건으로 좁혀 주세요.")

with l2.container(key="panel_person", border=True):
    if view.empty:
        C.panel_title("선택 인력 상세")
        C.empty("조건에 맞는 인력이 없습니다.")
    else:
        pick = view.iloc[rows_sel[0]]["person_id"] if rows_sel and rows_sel[0] < len(view) else view.iloc[0]["person_id"]
        row = ps[ps["person_id"] == pick].iloc[0]
        C.panel_title("선택 인력 상세", right=pick)
        role = "" if pd.isna(row["role"]) else row["role"]
        # 사진(가상 얼굴 일러스트) + 이름·사번 / 직무·직책 (2026-12-14 사용자 요청)
        st.markdown(f'<div style="display:flex;align-items:center;gap:12px;margin:0 0 10px 0">'
                    f'<img src="{C.photo_uri(pick)}" alt="사진(가상 일러스트)" style="width:52px;height:52px;border-radius:12px;border:1px solid {C.LINE}">'
                    f'<div><div style="font-size:1rem;font-weight:700;color:{C.INK}">{C.esc(PNAME.get(pick, ""))}'
                    f' <span style="font-size:.8rem;font-weight:600;color:{C.SOFT}">{C.esc(pick)}</span></div>'
                    f'<div style="font-size:.85rem;color:{C.INK2}">{C.esc(row["job"])}{" · " + C.esc(role) if role else ""}</div></div></div>',
                    unsafe_allow_html=True)
        avail = "" if pd.isna(row["available_from"]) else C.month_label(row["available_from"])
        run_m = "-" if pd.isna(row["run_months"]) else f'{int(row["run_months"])}개월'
        st.markdown(f'<div class="kr"><div><span>상태</span><b>{C.esc(row["status"])}</b><span>{("가용 시점 " + avail) if avail else "&nbsp;"}</span></div>'
                    f'<div><span>연속 투입</span><b>{run_m}</b><span>{"장기 근무자" if row["long_flag"] else "&nbsp;"}</span></div>'
                    f'<div><span>경험 프로젝트</span><b>{int(row["n_projects"])}건</b><span>핵심직책 이력 {C.esc(row["key_roles"] or "없음")}</span></div>'
                    f'<div><span>평점</span><b>{row["rating"]:.2f}</b><span>가상 값 · 배치 추천에는 쓰지 않음</span></div></div>',
                    unsafe_allow_html=True)
        cur_p = "" if pd.isna(row["cur_project"]) else row["cur_project"]
        nxt_p = "" if pd.isna(row["next_project"]) else row["next_project"]
        st.markdown(C.kv([("현재 프로젝트", f'{cur_p} (~{C.month_label(row["cur_end"])})' if cur_p else "없음(미배치)", True),
                          ("다음 프로젝트", f'{nxt_p} ({C.month_label(row["next_start"])}~)' if nxt_p else "미정", True)]),
                    unsafe_allow_html=True)
        h = data.assignments[data.assignments["person_id"] == pick].sort_values("start_month", ascending=False).head(6)
        # 2026-12-14 사용자 요청: 제목이 위 상자에 붙어 있었다 → 위는 띄우고 아래 표와 붙인다(제목·표를 한 마크다운에)
        st.markdown(C.titled("투입 이력(최근 6건, 예정 포함)", C.mini_table(["프로젝트", "직책", "기간"],
                                 [[names.get(p_, p_), "" if pd.isna(r_) else r_, f"{C.month_label(s)}~{C.month_label(e_)}"]
                                  for p_, r_, s, e_ in zip(h["project_id"], h["role"], h["start_month"], h["end_month"])],
                                 nowrap=(1, 2))), unsafe_allow_html=True)

# ---------------------------------------------------------------- 핵심 직책 · 직책 분포
c5, c6 = st.columns(2)
with c5.container(key="panel_key", border=True):
    C.panel_title("핵심 직책 현황", right="가용 < 예정 공석이면 빨간 글자")
    cells = ""
    for r in kr.itertuples():
        short = r.available < r.vacancies
        tone = 'color:#B42318;font-weight:700' if short else f'color:{C.INK2};font-weight:600'
        cells += (f'<div><span>{r.role}</span><b>{r.holders}명</b><span style="{tone}">가용 {r.available}명 (가용 인력 {r.available_now})'
                  f'{" · 부족" if short else ""}</span><span>현재 수행 {r.serving} · 예정 공석 {r.vacancies}</span></div>')
    st.markdown(f'<div class="kr">{cells}</div>', unsafe_allow_html=True)
    st.caption("보유자 = 해당 직책 이력이 있는 인력. 가용 = 가용 인력 + 후속 미배정 Demob 예정. 예정 공석 = 예정 프로젝트의 직책 소요.")

with c6.container(key="panel_role", border=True):
    C.panel_title("직책 분포 (현재 투입 기준)")
    cur = ps[ps["cur_end"].notna()]
    rc_ = cur["role"].value_counts()
    tot = int(rc_.sum()) or 1
    mx = max(1, int(rc_.max())) if len(rc_) else 1
    html_ = ""
    for r in C.ROLE_ORDER:
        n = int(rc_.get(r, 0))
        # 막대 길이 = 인원(가장 많은 직책 대비). 비율은 막대 안이 아니라 오른쪽 숫자에 함께 적는다(길이와 다른 값을 막대에 쓰지 않음).
        html_ += C.hbar(r, n, mx, "#1d4f9a" if r in ov.KEY_ROLES else "#6fa3e6", "", f"{n}명 · {n / tot:.0%}", 70)
    st.markdown(html_, unsafe_allow_html=True)
    st.caption("진한 막대 = 핵심직책(PM·공무팀장·공사팀장·EM). 직책은 경력 순위로 정한 가상 값입니다.")
