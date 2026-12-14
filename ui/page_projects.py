"""프로젝트 현황판: 종료·진행·예정 프로젝트를 전체 또는 일부 검색으로 본다.

2026-12-09 UX 검토:
- 프로젝트 목록 행을 클릭하면 바로 옆 '선택 프로젝트 상세'가 바뀐다(예전: 목록과 떨어진 드롭다운에서 따로 골라야 했다).
- 진행·예정 일정(간트)은 전체 폭으로 넓히고 30건 제한을 없앴다(예전: 34건 중 4건, 그중 가장 큰 P175가 빠졌다).
- '주요 현황'은 옆 카드 숫자를 되풀이하지 않고 이름이 드러나는 사항(미충원 최다·다음 착수·다음 종료·원가 초과)을 적는다.
- 상태 막대의 '조건 전체 100%'(늘 가득 찬 막대) 삭제, 진행률은 정수 %, 핵심 숫자 막대는 '진행 중 6개월 내 종료 비중'.
"""
import sys
from pathlib import Path

import numpy as np  # noqa: F401
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ui import common as C  # noqa: E402
from ui.common import AS_OF, ov, rc  # noqa: E402

C.inject_css()
data, pos = C.load_ops()
names = C.project_names()
ps = C.get_status(AS_OF, int(st.session_state.get("_long", ov.LONG_RUN_MONTHS)))
k = ov.kpis(ps)
pt = ov.project_table(data, pos, AS_OF)
cnt = pt["status"].value_counts()
done = pt[pt["status"] == "종료"]
live = pt[pt["status"] == "진행"]
planned = pt[pt["status"] == "예정"]
soon = live[live["end_month"] <= AS_OF + C.HORIZON]
returning = int((ps["status"] == ov.ST_RET).sum())
ret_by_proj = ps[ps["status"] == ov.ST_RET].groupby("cur_project_id").size()

plan_need = int(pos[pos["kind"] == "예정 요청"]["headcount"].sum())
vac_live = int(pos[pos["kind"] == "진행 미충원"]["headcount"].sum())
n_live = int(cnt.get("진행", 0))
C.header("프로젝트 현황판", [f"기준월 {rc.month_label(AS_OF)}", f"프로젝트 {len(pt)}건"], section="현황판",
         desc="종료·진행·예정 프로젝트의 상태, 일정, 인력 투입을 봅니다. 목록에서 프로젝트를 클릭하면 옆에 상세가 나옵니다.")

# 주요 현황: 카드에 없는 '어느 프로젝트'를 적는다(모두 데이터에서 계산)
facts = []
if len(live):
    v = live.sort_values(["vacancy", "project_id"], ascending=[False, True]).iloc[0]
    facts.append(f"미충원 최다 · {v['name']} {int(v['vacancy'])}명")
if len(planned):
    n_ = planned.sort_values(["start_month", "project_id"]).iloc[0]
    facts.append(f"다음 착수 · {n_['name']} {C.month_label(n_['start_month'])} (요청 {int(n_['vacancy'])}명)")
if len(live):
    e_ = live.sort_values(["end_month", "project_id"]).iloc[0]
    facts.append(f"다음 종료 · {e_['name']} {C.month_label(e_['end_month'])} (후속 미배정 Demob {int(ret_by_proj.get(e_['project_id'], 0))}명)")
perf = done[done["cpi"].notna()]
if len(perf):
    facts.append(f"원가 초과(CPI 1 미만) 종료 프로젝트 {int((perf['cpi'] < 1).sum())}건 · 성과 기록 {len(perf)}건의 {(perf['cpi'] < 1).mean():.0%}")

C.overview(
    C.hero("진행 프로젝트", n_live, "건", sub=f"진행 프로젝트 미충원 {vac_live}명",
           meter=len(soon) / max(1, n_live), meter_labels=(f"그중 6개월 내 종료 {len(soon)}건", f"{len(soon) / max(1, n_live):.0%}")),
    [C.kpi("예정 프로젝트", int(cnt.get("예정", 0)), "건", sub=f"신규 필요 인력 {plan_need}명"),
     C.kpi("종료 프로젝트", int(cnt.get("종료", 0)), "건", sub=f"평균 CPI {done['cpi'].mean():.2f}"),
     C.kpi("6개월 내 종료 예정", len(soon), "건", sub=f"후속 미배정 Demob {returning}명"),
     C.kpi("투입 인원", f"{k['busy']:,}", "명", sub=f"전체 인력 {k['total']:,}명"),
     C.kpi("평균 가동률", f"{k['utilization'] * 100:.1f}", "%", sub=f"가용 인력 {k['idle']}명"),
     C.kpi("평균 지연율(종료)", f"{done['delay_pct'].mean():.1f}", "%", sub=f"성과 기록 {int(done['delay_pct'].notna().sum())}건 기준")],
    "주목할 프로젝트", facts)

# ---------------------------------------------------------------- 보기 조건(왼쪽 메뉴 아래)
with C.side_panel("보기 조건", "projects"):
    status_pick = st.radio("상태", ["전체", "진행", "예정", "종료"])
    q = st.text_input("프로젝트명·발주처 검색", placeholder="예: Jubail, 여수")
    prods = st.multiselect("상품", sorted(pt["product"].dropna().unique()), placeholder="전체")
    # 지역: 국내(권역)·해외(국가)를 먼저 고르고, 그 안의 지역을 국내 → 해외 순서로 고른다(2026-12-10 사용자 요청)
    area = st.radio("국내·해외", ["전체", "국내", "해외"], horizontal=True)
    regs = st.multiselect("지역", C.area_regions(pt["region"].dropna().unique(), area), placeholder="전체",
                          format_func=C.region_label, key=f"regs_{area}")
    cl_ = pt.drop_duplicates("client").set_index("client")["overseas"].astype(bool)
    clis = st.multiselect("발주처", sorted(cl_.index, key=lambda c: (cl_[c], c)), placeholder="전체")   # 국내 → 해외
view = pt.copy()
if status_pick != "전체":
    view = view[view["status"] == status_pick]
if q:
    m = view["name"].str.contains(q, case=False, regex=False) | view["client"].astype(str).str.contains(q, case=False, regex=False)
    view = view[m]
if prods:
    view = view[view["product"].isin(prods)]
if area != "전체":
    view = view[view["region"].map(ov.region_area) == area]
if regs:
    view = view[view["region"].isin(regs)]
if clis:
    view = view[view["client"].isin(clis)]
C.filter_bar([status_pick] + ([f"검색 ‘{q}’"] if q else []) + prods + ([area] if area != "전체" else []) + regs + clis, len(view), len(pt), "건",
             "조건은 아래 패널에 적용 · 위 지표는 전체 기준")

# ---------------------------------------------------------------- 상태 · 상품 · 성과
v_cnt = view["status"].value_counts()
v_live, v_done = view[view["status"] == "진행"], view[view["status"] == "종료"]
c1, c2, c3 = st.columns(3)
with c1.container(key="panel_state", border=True):
    C.panel_title("프로젝트 상태 현황")
    n = max(1, len(view))
    # 막대 이름이 상태를 말하므로 색은 한 가지(파랑). 비율 글자는 막대가 좁으면 막대 끝 바깥에 둔다.
    # 늘 100%로 가득 찬 '조건 전체' 막대는 정보가 없어 빼고, 전체 건수는 위 작은 칩으로 적는다.
    st.markdown(f'<div class="sub">조건에 맞는 프로젝트 {len(view)}건</div>'
                + "".join(C.hbar(lab, v_cnt.get(s, 0), n, C.BLUE, f"{v_cnt.get(s, 0) / n:.0%}", f"{v_cnt.get(s, 0)}건")
                          for lab, s in (("종료", "종료"), ("진행 중", "진행"), ("예정", "예정"))),
                unsafe_allow_html=True)
    lv = v_live
    st.markdown(f'<div class="mini"><div>진행 평균 인원<b>{(lv["current_staff"].mean() if len(lv) else 0):.0f}명</b></div>'
                f'<div>평균 기간<b>{(lv["months"].mean() if len(lv) else 0):.0f}개월</b></div>'
                f'<div>해외 비중<b>{((lv["overseas"] == True).mean() * 100 if len(lv) else 0):.0f}%</b></div></div>', unsafe_allow_html=True)

with c2.container(key="panel_prod", border=True):
    C.panel_title("진행 프로젝트 상품 분포")
    if len(v_live):
        # 도넛 대신 한 색의 순위 막대(많은 순). 값이 8·7·6건처럼 가까워 도넛 조각으로는 비교가 안 된다.
        pc = v_live["product"].value_counts()
        mx, tot = int(pc.max()), int(pc.sum())
        st.markdown(f'<div class="sub">진행 중 {tot}건</div>'
                    + "".join(C.hbar(str(p), int(c_), mx, C.BLUE, "", f"{int(c_)}건 · {int(c_) / tot:.0%}", 84) for p, c_ in pc.items()),
                    unsafe_allow_html=True)
        ct = v_live["client_type"].value_counts()
        st.markdown(f'<div class="mini">' + "".join(f'<div>{t}<b>{int(ct.get(t, 0))}건</b></div>' for t in ("공공", "민간", "해외")) + "</div>",
                    unsafe_allow_html=True)
    else:
        C.empty("조건에 맞는 진행 프로젝트가 없습니다.")

with c3.container(key="panel_perf", border=True):
    C.panel_title("종료 프로젝트 성과")         # 2026-12-14 사용자 요청: 제목 옆 '(1부 분석)' 삭제(아래 설명 줄에 1부 가설 검증 자료라고 적혀 있음)
    s = v_done[v_done["cpi"].notna()]
    if len(s):
        st.markdown(f'<div class="kr"><div><span>평균 CPI</span><b>{s["cpi"].mean():.2f}</b></div>'
                    f'<div><span>평균 지연율</span><b>{s["delay_pct"].mean():.1f}%</b></div>'
                    f'<div><span>유사경험 투입률 평균</span><b>{v_done["sim_rate"].mean() * 100:.0f}%</b></div>'
                    f'<div><span>분석 표본</span><b>{len(s)}건</b></div></div>', unsafe_allow_html=True)
    else:
        C.empty("조건에 맞는 종료 프로젝트(성과 기록 있음)가 없습니다.")
    st.caption("※ 1부 가설 검증에 쓴 종료 프로젝트 기준. 효과 크기는 설정값이며 실제 성과가 아닙니다(가상데이터). "
               "CPI는 진행·예정 프로젝트에는 없습니다.")

# ---------------------------------------------------------------- 목록(행 클릭) | 선택 프로젝트 상세
order = {"진행": 0, "예정": 1, "종료": 2}
show = view.assign(_o=view["status"].map(order)).sort_values(["_o", "start_month", "project_id"], ascending=[True, False, True])
show = show.reset_index(drop=True)
t1, t2 = st.columns([1.7, 1])
with t1.container(key="panel_table", border=True):
    C.panel_title("프로젝트 목록", right="행을 클릭하면 오른쪽에 상세 · 머리글을 누르면 정렬")
    # 발주처·지역은 옆 상세와 왼쪽 조건에 있으므로 목록에서는 빼서, 패널 폭 안에 핵심 열(투입·미충원·진행률)이 다 보이게 한다
    tbl = pd.DataFrame({
        "상태": show["status"], "프로젝트": show["name"], "상품": show["product"],
        "기간": [f"{C.month_label(s_)} ~ {C.month_label(e_)}" for s_, e_ in zip(show["start_month"], show["end_month"])],
        "현재 투입": show["current_staff"], "미충원": show["vacancy"], "진행률": (show["progress"] * 100).round(0)})
    # 조건이 바뀌면 선택을 새로 시작한다(예전 행 번호가 다른 프로젝트를 가리키지 않게)
    tkey = "ptbl|" + "|".join([status_pick, q, ",".join(prods), area, ",".join(regs), ",".join(clis)])
    # 높이(2026-12-14 사용자 요청): 예전 640px 고정이라 목록이 줄 높이를 정해 옆 상세 아래가 비었다 → 목록 패널은 줄 높이를 정하지 않고
    # (CSS contain:size, 최소 높이) 표가 패널의 남는 높이를 채운다(height="stretch") = 옆 상세 패널 높이에 맞춰진다
    ev = st.dataframe(tbl, hide_index=True, width="stretch", height="stretch", key=tkey, on_select="rerun", selection_mode="single-row",
                      alt=f"프로젝트 목록 {len(tbl)}건: 진행 → 예정 → 종료, 같은 상태는 착수 최근 순. 행을 고르면 옆에 상세가 나옵니다",
                      selection_default={"selection": {"rows": [0]}} if len(tbl) else None,
                      # 기간 126 → C.PERIOD_W(146): Pretendard 숫자 폭에 맞춤. 그만큼 프로젝트 칸을 줄여 표 전체 폭은 그대로(1600px에서 한 화면)
                      # 정렬: 프로젝트명만 왼쪽, 나머지 가운데(C.tcol 참고)
                      column_config={"상태": C.tcol(44), "프로젝트": C.tcol(190, left=True),
                                     "상품": C.tcol(72), "기간": C.tcol(C.PERIOD_W),
                                     "현재 투입": C.ncol(62), "미충원": C.ncol(52),
                                     "진행률": st.column_config.ProgressColumn("진행률", min_value=0, max_value=100, format="%.0f%%", width=96)})
    rows_sel = list(ev.selection.rows) if ev is not None and hasattr(ev, "selection") else []

with t2.container(key="panel_detail", border=True):
    if show.empty:
        C.panel_title("선택 프로젝트 상세")
        C.empty("조건에 맞는 프로젝트가 없습니다.")
    else:
        pick = show.iloc[rows_sel[0]]["project_id"] if rows_sel and rows_sel[0] < len(show) else show.iloc[0]["project_id"]
        r = pt[pt["project_id"] == pick].iloc[0]
        C.panel_title("선택 프로젝트 상세", right=pick)
        st.markdown(f'<div style="font-size:1rem;font-weight:700;color:{C.INK};margin:0 0 8px 0;line-height:1.4">{C.esc(r["name"])}</div>',
                    unsafe_allow_html=True)
        a = data.assignments[(data.assignments["project_id"] == pick)]
        cur_ = a[(a["start_month"] <= AS_OF) & (a["end_month"] >= AS_OF)]
        grp = cur_["group"].value_counts()
        # 도급액·계획 인원(2026-12-10): 인력 규모 규칙(도급액·상품·지역)을 화면에서 확인할 수 있게 함께 보여 준다
        if r["status"] == "종료":
            size_card = (f'<div><span>투입 인원(실적)</span><b>{int(r["team_size"])}명</b>'
                         f'<span>1부 이력 · 계획 {int(r["planned_size"])}명</span></div>')
        elif r["status"] == "예정":
            size_card = (f'<div><span>계획 인원</span><b>{int(r["planned_size"])}명</b>'
                         f'<span>확정 {int(r["team_size"])} · 요청 {int(r["vacancy"])}명</span></div>')
        else:
            size_card = (f'<div><span>계획 인원</span><b>{int(r["planned_size"])}명</b>'
                         f'<span>현재 단계 필요 {int(r["need_now"])}명(투입+미충원)</span></div>')
        st.markdown(f'<div class="kr"><div><span>상태 · 기간</span><b>{C.esc(r["status"])}</b><span>{C.month_label(r["start_month"])} ~ {C.month_label(r["end_month"])}</span></div>'
                    f'<div><span>도급액</span><b style="font-size:.95rem">{C.esc(C.amount_label(r["contract_eok"]))}</b>'
                    f'<span>{C.esc(r["product"])} · {"해외" if bool(r["overseas"]) else "국내"}</span></div>'
                    f'<div><span>현재 투입</span><b>{int(r["current_staff"])}명</b><span>미충원 {int(r["vacancy"])}명</span></div>'
                    f'{size_card}'
                    # 2026-12-14 사용자 요청: 설계·공사·사업 값이 '10 · 1 · 4'로 붙어 보여 직군마다 이름(위) + 음영 값(아래)
                    + C.kr_parts("현재 투입 직군별", [(g_, int(grp.get(g_, 0))) for g_ in ("설계", "공사", "사업")], "명") +
                    f'<div><span>상품 · 발주처</span><b style="font-size:.95rem">{C.esc(r["product"])}</b><span>{C.esc(r["client"])} · {C.esc(C.region_label(r["region"]))}</span></div></div>',
                    unsafe_allow_html=True)
        kr_rows = cur_[cur_["key_role"].notna()][["role", "person_id", "job"]].rename(columns={"person_id": "사번", "role": "핵심직책", "job": "직무"})
        # 2026-12-14 사용자 요청: 제목은 위 카드와 띄우고 아래 표와 붙인다(제목·표를 한 마크다운에), '소요(미충원) 포지션' 표는 삭제
        # (미충원 인원은 위 '현재 투입' 카드에, 직무별 미충원은 수급·채용 화면에 있다)
        if len(kr_rows):
            # 머리글까지 가운데 정렬되는 HTML 표(st.dataframe은 머리글이 왼쪽에만 그려진다)
            kr_rows.insert(2, "이름", kr_rows["사번"].map(C.person_names()).fillna(""))     # 가상 이름(2026-12-14)
            st.markdown(C.titled("현재 핵심직책 수행자",
                                 C.mini_table(["핵심직책", "사번", "이름", "직무"], kr_rows.values.tolist(), left=(), nowrap=(0, 1, 2, 3))),
                        unsafe_allow_html=True)
        else:
            st.caption("현재 핵심직책 수행자가 없습니다(종료·예정 프로젝트 등).")

# ---------------------------------------------------------------- 진행·예정 일정(전체 폭)
with st.container(key="panel_gantt", border=True):
    gv = view[view["status"].isin(["진행", "예정"])].sort_values(["end_month", "project_id"])
    C.panel_title("진행·예정 프로젝트 일정", right=f"{len(gv)}건 · 종료월 빠른 순 · 막대에 마우스를 올리면 기간")
    colors = {"진행": C.BLUE, "예정": C.TEAL}
    rows = [{"name": r_.name, "start": int(r_.start_month), "end": int(r_.end_month),
             "color": C.AMBER if (r_.status == "진행" and r_.end_month <= AS_OF + C.HORIZON) else colors[r_.status],
             "note": f"{r_.status} · 현재 투입 {int(r_.current_staff)}명 · 미충원 {int(r_.vacancy)}명"}
            for r_ in gv.itertuples()]
    if rows:
        st.markdown(C.legend([(C.BLUE, "진행"), (C.AMBER, "6개월 내 종료"), (C.TEAL, "예정")], line=(C.REF, f"기준월 {C.month_label(AS_OF)}"))
                    + C.gantt(rows, AS_OF - 12, 54, AS_OF, label_w=300), unsafe_allow_html=True)
        st.caption(f"종료 프로젝트는 표시하지 않습니다. 표시 기간({C.month_label(AS_OF - 12)} ~ {C.month_label(AS_OF + 41)}) 밖으로 "
                   "이어지는 막대는 오른쪽 끝에 종료월을 적습니다.")
    else:
        C.empty("조건에 맞는 진행·예정 프로젝트가 없습니다.")
