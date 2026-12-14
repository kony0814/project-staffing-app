"""핵심 인력 (현황판 › 인력 현황판 › 핵심 인력).

2026-12-14 사용자 요청: 처음엔 '장기·핵심 인력' 한 화면이었으나 "섞여 있어 관리가 제대로 안 된다" → 분리. 이 화면은 핵심 인력 관리·현황에 집중.
메뉴는 인력 현황판의 하위 화면처럼 들여 쓴다(app.py CSS).
- 핵심 인력 = 핵심직책(PM·공무팀장·공사팀장·EM) 이력 보유자 + 승계 후보(사용자 결정).
- 승계 후보(같은 날 사용자 요청으로 바꿈): 그 직책 수행자가 아닌 사람 중 '매년 검증을 통과한 후보', 승계 비율 = 현재 수행 인원의 100%,
  PM은 공무팀장 60% · 공사팀장 30% · EM 10% 출신(공무팀장←FCE, 공사팀장←SI, EM←LE). 가상 검증 결과 = data_ops/succession_pool.csv
  (src/succession_pool.py: 매년 12월 검증, 승진자는 빠지고 모자라면 준비도 순으로 추가·넘치면 재검증 탈락).
- 예정 핵심직책 공석은 수급 화면과 같은 6개월 안. 공석 충당 초안 = ops_views.key_vacancy_plan(이력자 우선, 없으면 승계 후보).
  초안대로 후보를 쓰면 그 직책 승계 비율이 100% 아래로 내려가 다음 해 검증에서 보충해야 한다('충당 후' 칸).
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
pos6 = pos_all[pos_all["need_month"] <= AS_OF + C.HORIZON]
lm = int(st.session_state.get("_long", ov.LONG_RUN_MONTHS))          # 장기 기준은 인력 현황판·장기 인력 화면과 공유
THIS_YEAR = AS_OF // 12

with C.side_panel("핵심 인력 조건", "key"):
    roles_sel = st.multiselect("핵심직책", ov.KEY_ROLES, placeholder="전체", help="목록에서 이 직책 이력이 있는 사람만 봅니다.")
    st_pick = st.radio("상태", ["전체", "가용(가용 인력·Demob 예정)", "투입 중"])

ps = C.get_status(AS_OF, lm)
P = ps.set_index("person_id")
EXP = PPOP.recent_exp(data, names, AS_OF)
sc = ov.succession_candidates(C.succession_pool())
kr = ov.key_role_status(data, pos6, AS_OF, ps=ps)
vp = ov.key_vacancy_plan(data, ps, pos6, AS_OF, sc)
cnt = ov.key_role_counts(data, AS_OF)
holders = ps[ps["key_roles"] != ""]
key_ids = set(holders["person_id"])
serving = int(kr["serving"].sum())
n_vac = len(vp)
n_by_hold, n_by_cand = int((vp["kind"] == "이력자").sum()), int((vp["kind"] == "승계 후보").sum())
n_unfilled = int((vp["kind"] == "미충당").sum())

C.header("핵심 인력", [f"기준월 {rc.month_label(AS_OF)}", f"핵심직책 이력 {len(key_ids)}명"], section="현황판 › 인력 현황판",
         desc="핵심직책(PM·공무팀장·공사팀장·EM)을 맡을 사람을 봅니다: 직책별 보유·가용, 예정 공석 충당 초안, 매년 검증한 승계 후보.")

# ---------------------------------------------------------------- 직책별 현황(표·요약·지표에 같이 쓴다)
rows_ = []
for r in kr.itertuples():
    c_ = sc[sc["target"] == r.role]
    c_av = int(P.loc[c_["person_id"], "status"].isin(ov.SUPPLY_STATUS).sum()) if len(c_) else 0
    h_ = holders[holders["key_roles"].str.contains(r.role, regex=False)]
    v_ = vp[vp["role"] == r.role]
    used = int((v_["kind"] == "승계 후보").sum())                       # 초안에서 공석에 쓰는 후보(그 직책에 오르면 풀에서 빠짐)
    rows_.append(dict(role=r.role, holders=r.holders, serving=r.serving, av=r.available, av_now=r.available_now, vac=r.vacancies,
                      by_hold=int((v_["kind"] == "이력자").sum()), by_cand=used, unfilled=int((v_["kind"] == "미충당").sum()),
                      cand=len(c_), cand_av=c_av, new=int((c_["verified_year"] == THIS_YEAR).sum()),
                      ratio=(len(c_) / r.serving) if r.serving else float("nan"),
                      after=((len(c_) - used) / r.serving) if r.serving else float("nan"),
                      refill=max(0, r.serving - (len(c_) - used)), long=int(h_["long_flag"].sum())))
RT = pd.DataFrame(rows_)
refill = RT[RT["refill"] > 0]

# ---------------------------------------------------------------- 개요 줄
cand_fill = vp[vp["kind"] == "승계 후보"]
most = cnt.sort_values(ascending=False)
facts = []
if n_by_cand:
    facts.append("이력자가 없어 승계 후보로 채우는 공석 · " + " · ".join(
        f"{names.get(r_.project_id, r_.project_id)} {r_.role}" for r_ in cand_fill.head(3).itertuples()))
facts.append("충당 후 승계 비율이 100% 아래인 직책 · " + (", ".join(f"{r.role} {r.after:.0%}" for r in refill.itertuples())
                                                 if len(refill) else "없음"))
low_av = RT.sort_values(["av", "role"]).iloc[0]
facts.append(f"가용 이력자가 가장 적은 직책 · {low_av['role']} (가용 인력 {int(low_av['av_now'])}명 · Demob 예정 {int(low_av['av'] - low_av['av_now'])}명)")
if len(most):
    (pid_m, role_m), n_m = most.index[0], int(most.iloc[0])
    facts.append(f"핵심직책을 가장 많이 맡은 인력 · {C.person_label(pid_m)} {role_m} {n_m}회")
facts.append(f"핵심직책 이력자 중 장기 연속 투입 · {int(holders['long_flag'].sum())}명 (휴식·순환은 ‘장기 인력’ 화면)")

n_cand = sc["person_id"].nunique()
C.overview(
    C.hero("예정 핵심직책 공석", n_vac, "개", sub=f"6개월 안 · 이력자로 충당 {n_by_hold} · 승계 후보로 {n_by_cand} · 미충당 {n_unfilled}",
           flag="미충당" if n_unfilled else ("후보 투입" if n_by_cand else ""), meter=(n_by_hold / n_vac) if n_vac else None,
           meter_labels=(f"이력자 충당 {n_by_hold}", f"공석 {n_vac}")),
    [C.kpi("핵심직책 이력 보유", len(key_ids), "명", sub=" · ".join(f"{r.role} {r.holders}" for r in kr.itertuples())),
     C.kpi("현재 수행", serving, "명", sub=" · ".join(f"{r.role} {r.serving}" for r in kr.itertuples())),
     C.kpi("가용 이력자", int(holders["status"].isin(ov.SUPPLY_STATUS).sum()), "명",
           sub=f"가용 인력 {int((holders['status'] == ov.ST_IDLE).sum())} · 6개월 내 Demob 예정 {int((holders['status'] == ov.ST_RET).sum())}"),
     C.kpi("승계 후보(검증 통과)", n_cand, "명", sub=f"{THIS_YEAR}년 신규 통과 {int(RT['new'].sum())}명 · 매년 12월 검증"),
     C.kpi("승계 비율", f"{n_cand / serving:.0%}" if serving else "-", "", sub="후보 ÷ 현재 수행 · 목표 100%"),
     C.kpi(f"{THIS_YEAR + 1}년 검증 보충", int(RT["refill"].sum()), "명", tone="warn" if len(refill) else "", flag="보충",
           sub=("공석 충당 후 100% 유지에 필요 · " + ", ".join(f"{r.role} {r.refill}" for r in refill.itertuples())) if len(refill)
           else "공석 충당 후에도 100% 유지")],
    "주목할 점", facts)

# ---------------------------------------------------------------- 1줄: 직책별 현황(전체 폭)
with st.container(key="panel_kroles", border=True):
    C.panel_title("핵심직책별 현황", right="예정 공석은 6개월 안 · 승계 비율 목표 100%")
    rows = [[r.role, r.holders, r.serving, r.av, r.vac, r.by_hold, r.by_cand, r.unfilled, r.cand, r.new,
             "-" if pd.isna(r.ratio) else f"{r.ratio:.0%}", "-" if pd.isna(r.after) else f"{r.after:.0%}"] for r in RT.itertuples()]
    st.markdown(C.mini_table(
        ["핵심직책", "이력 보유자", "현재 수행", "가용 이력자", "예정 공석", "이력자 충당", "후보 충당", "미충당",
         "승계 후보", f"{THIS_YEAR}년 신규", "승계 비율", "충당 후 비율"],
        rows, left=(), num=(1, 2, 3, 4, 5, 6, 7, 8, 9), strong=(0,), nowrap=(0, 10, 11), big=True,
        styles={6: lambda v: "color:#8A5300;font-weight:700" if v else "", 7: lambda v: "color:#B42318;font-weight:700" if v else "",
                10: lambda v: "color:#B42318;font-weight:700" if v != "-" and int(v[:-1]) < 100 else "",
                11: lambda v: "color:#B42318;font-weight:700" if v != "-" and int(v[:-1]) < 100 else ""},
        titles={3: "이력 보유자 중 가용 인력 + 6개월 내 Demob 예정", 5: "아래 공석 충당 초안에서 그 직책 이력자로 채운 공석",
                6: "가용 이력자가 없어 승계 후보(육성 배치)로 채운 공석", 7: "이력자도 후보도 없는 공석",
                8: "그 직책 수행자가 아닌 사람 중 매년 검증을 통과한 후보(가상 검증 결과)", 9: f"{THIS_YEAR}년 12월 검증에서 처음 통과한 후보",
                10: "승계 후보 ÷ 현재 수행. 목표 100%", 11: "초안대로 후보를 공석에 쓰면 그 사람은 풀에서 빠진다: (후보 − 후보 충당) ÷ 현재 수행"}),
                unsafe_allow_html=True)
    st.caption("승계 경로: PM ← 공무팀장 60% · 공사팀장 30% · EM 10%, 공무팀장 ← FCE, 공사팀장 ← SI, EM ← LE. "
               "후보는 매년 12월 검증에서 정합니다(가상 결과). 그 직책에 오르면 풀에서 빠지고, 다음 검증에서 100%가 되도록 보충합니다.")

# ---------------------------------------------------------------- 2줄: 승계 후보 구성 | 연간 검증
c1, c2 = st.columns(2)
with c1.container(key="panel_kmix", border=True):
    C.panel_title("승계 후보 구성 — 출신 직책", right="후보 ÷ 현재 수행")
    html_ = ""
    for r in RT.itertuples():
        c_ = sc[sc["target"] == r.role]
        mix = " · ".join(f"{f} {int((c_['feeder'] == f).sum())}" for f in ov.SUCCESSION_SOURCES[r.role])
        html_ += C.hbar(r.role, min(r.ratio, 1.5) if not pd.isna(r.ratio) else 0, 1.0, C.BLUE if r.ratio >= 1 else "#C2362F",
                        f"{r.ratio:.0%}", f"{r.cand}/{r.serving}명", 70, 70)
        html_ += f'<div class="sub" style="margin:-2px 0 8px 76px">출신 {C.esc(mix)}명</div>'
    st.markdown(html_, unsafe_allow_html=True)
    pm = sc[sc["target"] == "PM"]
    st.caption("PM 후보 출신 비율(목표 공무팀장 60 · 공사팀장 30 · EM 10%): "
               + " · ".join(f"{f} {(pm['feeder'] == f).mean():.0%}" for f in ov.SUCCESSION_SOURCES["PM"]) if len(pm) else "PM 후보가 없습니다.")

with c2.container(key="panel_kyear", border=True):
    C.panel_title("연간 검증 — 처음 통과한 해", right=f"현재 후보 {n_cand}명 기준")
    yc = sc["verified_year"].value_counts().sort_index()
    mxy = max([int(v) for v in yc.values] + [1])
    st.markdown("".join(C.hbar(f"{y}년" + (" (제도 시작)" if y == yc.index.min() else ""), int(n), mxy, C.BLUE, "", f"{int(n)}명", 110, 50)
                        for y, n in yc.items()), unsafe_allow_html=True)
    st.caption("후보는 해마다 다시 검증합니다. 제도 시작 해에 처음 풀을 만들고, 그 뒤에는 그 직책에 오른 사람만큼 새로 통과시켜 100%를 유지합니다.")

# ---------------------------------------------------------------- 3줄: 예정 공석 충당 초안(전체 폭)
with st.container(key="panel_vacplan", border=True):
    C.panel_title("예정 핵심직책 공석 충당 초안", right="필요 시점 빠른 순 · 한 사람은 한 공석에만 · 결정은 담당자")
    vr = []
    for v in vp.itertuples():
        who = "" if v.person_id is None or pd.isna(v.person_id) else v.person_id
        vr.append([C.month_label(v.need_month), names.get(v.project_id, v.project_id), v.role, v.job,
                   C.person_label(who) if who else "-", v.kind, C.month_label(P.at[who, "available_from"]) if who else "-",
                   str(P.at[who, "status"]) if who else "-", int(v.n_ready)])
    st.markdown(C.mini_table(["필요 시점", "프로젝트", "직책", "직무", "충당 초안", "구분", "투입 가능", "현재 상태", "남은 가용 이력자"], vr,
                             left=(1,), num=(8,), nowrap=(0, 2, 3, 4, 5, 6, 7), big=True,
                             pills={5: lambda v: {"이력자": "background:#E3F4EC;color:#0F6B45;font-weight:600",
                                                  "승계 후보": "background:#F1ECFB;color:#5B3EA6;font-weight:600",
                                                  "미충당": "background:#FDECEA;color:#B42318;font-weight:600"}.get(v, "")},
                             titles={4: "그 직책 이력이 있고 가용(가용 인력·Demob 예정)이며 필요 시점까지 투입 가능한 사람 중 그 직책 횟수 → 경력 많은 순. "
                                        "없으면 같은 조건의 승계 후보",
                                     8: "이 공석을 정할 때 아직 다른 공석에 쓰이지 않은 시작 가능 이력자 수"}), unsafe_allow_html=True)
    st.caption("초안입니다. 같은 사람을 다른 공석에 쓰려면 인력 찾기 › 신규 프로젝트 추천에서 직접 고르세요.")

# ---------------------------------------------------------------- 4줄: 핵심 인력 목록(전체 폭)
view = holders
if roles_sel:
    view = view[view["key_roles"].apply(lambda s: any(r in s for r in roles_sel))]
if st_pick.startswith("가용"):
    view = view[view["status"].isin(ov.SUPPLY_STATUS)]
elif st_pick == "투입 중":
    view = view[~view["status"].isin(ov.SUPPLY_STATUS)]
ORDER = {ov.ST_IDLE: 0, ov.ST_RET: 1, ov.ST_BOOKED: 2, ov.ST_BUSY: 3, ov.ST_WAIT: 4}
n_key_total = cnt.groupby(level=0).sum()                              # 사람별 핵심직책 프로젝트 수(모든 직책 합)
view = view.assign(_o=view["status"].map(ORDER), _n=view["person_id"].map(n_key_total).fillna(0))
view = view.sort_values(["_o", "available_from", "_n", "person_id"], ascending=[True, True, False, True])
with st.container(key="panel_klist", border=True):
    C.panel_title("핵심 인력 목록 — 핵심직책 이력 보유자", right="가용 먼저 → 투입 가능 빠른 순 · 행에 마우스를 올리면 상세")
    C.filter_bar((roles_sel or ["직책 전체"]) + [st_pick], len(view), len(holders), "명", "조건은 왼쪽 메뉴에서 선택")
    KCOLS = [{"k": "id", "label": "이름 · 사번", "type": "id"}, {"k": "kr", "label": "핵심직책 이력", "type": "flag", "tag": "key"},
             {"k": "role", "label": "현재 직책"}, {"k": "job", "label": "직무"},
             {"k": "status", "label": "상태", "type": "avail", "tone": "status_tone"}, {"k": "avail_from", "label": "투입 가능"},
             {"k": "cur", "label": "현재 프로젝트", "type": "proj"}, {"k": "end", "label": "종료", "type": "muted"},
             {"k": "run", "label": "연속 투입", "type": "num"}, {"k": "long", "label": "장기", "type": "flag", "tag": "long", "text": "장기"}]
    krows = []
    for p_ in view["person_id"]:
        d_ = PPOP.base_row(p_, P, PNAME, EXP)
        d_["kr"] = " · ".join(f"{r}{int(cnt.get((p_, r), 0))}" if int(cnt.get((p_, r), 0)) > 1 else r
                              for r in ov.KEY_ROLES if r in d_["key_roles"])
        krows.append(d_)
    CT.candidate_table(krows, KCOLS, "key_list", n_cond=0, height=min(38 * len(krows) + 44, 470), foot=PPOP.FOOT,
                       exp_title="최근 투입 이력", empty="조건에 맞는 핵심 인력이 없습니다.")
    st.caption("핵심직책 이력의 숫자 = 그 직책을 맡은 프로젝트 수(1회는 생략). 장기 배지가 있는 사람의 휴식·순환은 ‘장기 인력’ 화면에서 봅니다.")

# ---------------------------------------------------------------- 5줄: 승계 후보(전체 폭)
with st.container(key="panel_ksucc", border=True):
    C.panel_title("승계 후보 — 매년 검증 통과자", right="출신 비율 큰 순 → 출신 직책 이력 많은 순")
    tgt = st.segmented_control("핵심직책", ov.KEY_ROLES, default="PM", key="ksucc_role", label_visibility="collapsed",
                               format_func=lambda r_: f"{r_} {int((sc['target'] == r_).sum())}") or "PM"
    sv = sc[sc["target"] == tgt]
    srows = []
    for r_ in sv.itertuples():
        d_ = PPOP.base_row(r_.person_id, P, PNAME, EXP)
        d_.update({"feed": f"{r_.feeder} {r_.n_feed}건", "years": f"{r_.years:.0f}년", "vy": f"{r_.verified_year}년",
                   "new": "신규" if r_.verified_year == THIS_YEAR else "",
                   "ev_title": f"{tgt} 승계 후보 · {r_.verified_year}년 검증 통과", "ev_project": f"출신 {r_.feeder} {r_.n_feed}건 · 경력 {r_.years:.0f}년",
                   "ev_sub": "매년 12월 재검증(가상 결과)"})
        srows.append(d_)
    SCOLS = [{"k": "id", "label": "이름 · 사번", "type": "id"}, {"k": "feed", "label": "출신 직책 이력"}, {"k": "job", "label": "직무"},
             {"k": "role", "label": "현재 직책"}, {"k": "years", "label": "경력", "type": "num"},
             {"k": "vy", "label": "처음 통과"}, {"k": "new", "label": f"{THIS_YEAR}년", "type": "flag", "tag": "succ", "text": "신규"},
             {"k": "status", "label": "상태", "type": "avail", "tone": "status_tone"}, {"k": "avail_from", "label": "투입 가능"},
             {"k": "cur", "label": "현재 프로젝트", "type": "proj"}, {"k": "long", "label": "장기", "type": "flag", "tag": "long", "text": "장기"}]
    CT.candidate_table(srows, SCOLS, f"key_succ_{tgt}", n_cond=0, height=min(38 * len(srows) + 44, 420), foot=PPOP.FOOT,
                       exp_title="최근 투입 이력", empty="이 직책의 승계 후보가 없습니다.")
    st.caption("상태가 가용 인력·Demob 예정인 후보는 예정 공석에 육성 배치를 검토할 수 있습니다. 최종 선발은 담당자가 결정합니다.")
