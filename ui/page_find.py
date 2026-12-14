"""인력 찾기: (1) 신규 프로젝트 정보로 추천, (2) 상품·발주처·지역·공종 조건으로 경험 인력 검색. 두 화면 모두 후보 표 행에 마우스를 올리면
(또는 키보드로 행에 가면) 상세 팝업. 추천은 의사결정 보조이며 최종 배치는 사람이 결정한다. 점수는 능력 서열이 아니다.

2026-12-09 UX 검토로 추천 화면 배치를 바꿨다.
- 추천 조건(가용·일치 기준·고급 설정)을 '후보 선택' 패널 맨 위, 후보 표 바로 위로 옮겼다. 예전에는 조건이 표보다 약 600px 위에 있어
  조건을 바꿔도 결과가 화면 밖에서 바뀌었다.
- 선택 결과 요약(선택 현황: 지표 4개 + 점검 결과 + 전체 공종 CSV)은 공종별 소요 인원 표 옆에 둔다. 빈 안내 상자(고정 높이)는 없앴다.
- 공종 버튼에 '선택/요청' 인원을 붙여, 표에서 체크하면 그 자리에서 진행이 보이게 했다.
- 문구는 모두 '~합니다/~하세요'로 통일, 직원ID → 사번(현황판과 같은 말).
"""
import html  # noqa: F401
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ui import cand_table as CT  # noqa: E402
from ui import common as C  # noqa: E402
from ui import scurve as SC  # noqa: E402
from ui.common import AS_OF, ov, rc  # noqa: E402
from src import staffing_plan as SP  # noqa: E402

C.inject_css()
data, pos = C.load_ops()
names = C.project_names()
lm = int(st.session_state.get("_long", ov.LONG_RUN_MONTHS))
ps = C.get_status(AS_OF, lm)
pj = data.projects

PRODUCTS = sorted(pj["product"].dropna().unique())
# 발주처는 국내 → 해외, 지역은 국내(권역) → 해외(국가) 순서(2026-12-10 사용자 요청: 국내·해외 구분 정렬)
CLIENTS = sorted(pj["client"].dropna().unique(), key=lambda c: (bool(pj.loc[pj["client"] == c, "overseas"].iloc[0]), c))
REGIONS = C.area_regions(pj["region"].dropna().unique())
YEARS = list(range(2026, 2031))
FLEX_MAX = 12
NONE = "(조건 없음)"
AVAIL_N = "N개월 내 투입 가능 포함"
# 두 화면이 같은 순서로 보여 준다(좁은 조건 → 넓은 조건 / 일치도 순 → 100% 일치).
MATCH_OPTS = ["일치도 높은 순", "100% 일치만"]


def idx(options, preferred):
    return options.index(preferred) if preferred in options else 0


@st.cache_data(show_spinner=False)
def top_combo(as_of: int) -> tuple[str, str, str, str]:
    """경험 조건 검색의 첫 값: 상품·발주처·지역·공종 네 조건 조합 중 그 경험(기준월까지 시작한 투입)을 가진 인원이 가장 많은 조합.
    인원이 같으면 이름 순. 검색 화면 '100% 일치만'의 결과 인원과 같은 기준(ov.search_experience)."""
    d, _ = C.load_ops()
    a = d.assignments[d.assignments["start_month"] <= as_of]
    keys = ["product", "client", "region", "job"]
    g = a.groupby(keys)["person_id"].nunique().reset_index(name="n").sort_values(["n"] + keys, ascending=[False] + [True] * 4)
    return tuple(str(v) for v in g.iloc[0][keys])


def avail_text(avail: str) -> tuple[str, str]:
    """추천 로직의 가용 구분 → (화면 문구, 색 구분). 내부 값 '즉시 가용'은 화면에서 '시작일 투입 가능'으로 보인다."""
    if avail == "즉시 가용":
        return "시작일 투입 가능", "ok"
    if avail == "불가":
        return "불가(일정 충돌)", "no"
    return str(avail).replace("가용", "투입 가능"), "soon"


# 모드는 왼쪽 메뉴의 하위 메뉴(신규 프로젝트 추천 / 경험 조건 검색)로 정한다(app.py가 find_mode를 넣음).
mode = st.session_state.get("find_mode", "신규 프로젝트 추천")
# '가상 데이터'는 바로 아래 안내줄이 말하므로 칩에서는 뺀다(같은 말 세 번 → 한 번).
C.header(mode, [f"기준월 {rc.month_label(AS_OF)}"], section="인력 찾기",
         # 2026-12-14 사용자 요청: 추천 화면 머리의 작업 순서 문구('예정 프로젝트 고르기 → … 최종 배치는 담당자가 결정합니다.')를 지우고
         # 별도 설명서로 옮김. 검색 화면의 한 줄 설명은 그대로
         desc=("" if mode == "신규 프로젝트 추천" else "상품·발주처·지역·공종 경험으로 인력을 찾습니다."),
         # 2026-12-14 디자인 점검: 본 작업인 '후보 선택'이 맨 위에서 1,850~2,450px 아래라 바로 가는 칩을 둔다
         jump=("후보 선택으로 이동", "pick-cand") if mode == "신규 프로젝트 추천" else None)


STATUS_TONE = {ov.ST_IDLE: "ok", ov.ST_RET: "soon"}       # 팝업·표의 상태 점 색(가용 인력 초록, Demob 예정 주황, 그 외 회색)
PINFO = ps.set_index("person_id")
PNAME = C.person_names()          # 가상 이름(2026-12-14 사용자 요청: 사번 옆 이름, 팝업에 사진)


def detail_map(ids: list[str], conds: dict) -> dict[str, dict]:
    """후보 팝업 상세(두 화면 공용): 사람별 기본 정보 + 관련 경험 4건(conds 중 지정한 조건과 일치 많은 순 → 최근 순).
    값은 컴포넌트로 보내므로 파이썬 기본형으로 바꾼다."""
    use = [(c_, v) for c_, v in conds.items() if v]
    a = data.assignments[data.assignments["person_id"].isin(ids)].copy()
    a["m"] = sum((a[c_] == v).astype(int) for c_, v in use) if use else 0
    a = a.sort_values(["person_id", "m", "end_month"], ascending=[True, False, False]).groupby("person_id").head(4)
    exp = {pid: [[str(names.get(r.project_id, r.project_id)), str(r.role), int(r.m),
                  f"{C.month_label(r.start_month)}~{C.month_label(r.end_month)}"] for r in g.itertuples()]
           for pid, g in a.groupby("person_id")}
    out = {}
    for pid in ids:
        p = PINFO.loc[pid]
        out[pid] = {
            "id": str(pid), "name": PNAME.get(pid, ""), "photo": C.photo_uri(pid), "job": str(p["job"]), "role": "" if pd.isna(p["role"]) else str(p["role"]),
            "status": str(p["status"]), "status_tone": STATUS_TONE.get(p["status"], ""),
            "avail_from": "" if pd.isna(p["available_from"]) else C.month_label(p["available_from"]),
            "run_months": None if pd.isna(p["run_months"]) else int(p["run_months"]), "long": bool(p["long_flag"]),
            "key_roles": "" if pd.isna(p["key_roles"]) else str(p["key_roles"]), "n_projects": int(p["n_projects"]),
            "exp": exp.get(pid, [])}
    return out


def _s(v) -> str:
    return "" if v is None or (isinstance(v, float) and np.isnan(v)) or (not isinstance(v, (list, tuple)) and pd.isna(v)) else str(v)


# ====================================================================== 1) 신규 프로젝트 추천
# 맨 위 필터 줄에서 예정 프로젝트를 찾아 고르면 → 프로젝트 개요·인력 투입 S-curve → 공종별 소요 인원 | 선택 현황 → 후보 선택(조건 → 공종 → 표).
if mode == "신규 프로젝트 추천":
    planned = data.projects[data.projects["status"] == "예정"].sort_values(["start_month", "project_id"])
    if planned.empty:
        C.empty("예정 프로젝트가 없습니다.")
        st.stop()
    # ---- 예정 프로젝트 찾기: 메인 화면 맨 위 필터 줄(검색·상품·지역 → 예정 프로젝트 선택). 예정 프로젝트는 확정된 프로젝트라
    #      왼쪽 보기 조건이 아니라 이 화면의 출발점으로 둔다(2026-12-09 사용자 요청).
    with st.container(key="panel_projfind", border=True):
        C.panel_title("예정 프로젝트 찾기", right=f"예정 {len(planned)}건 · 착수 빠른 순")
        fc = st.columns([2, 1.3, 1.3, 2.6])
        q = fc[0].text_input("프로젝트명·발주처 검색", placeholder="예: Yanbu, 오창", key="rec_q")
        f_prod = fc[1].multiselect("상품", sorted(planned["product"].dropna().unique()), placeholder="전체", key="rec_f_prod")
        f_reg = fc[2].multiselect("지역", C.area_regions(planned["region"].dropna().unique()), placeholder="전체", key="rec_f_reg",
                                 format_func=C.region_label)
        mask = pd.Series(True, index=planned.index)
        if q.strip():
            nm = planned["project_id"].map(names).astype(str)
            mask &= nm.str.contains(q.strip(), case=False, regex=False) | planned["client"].astype(str).str.contains(q.strip(), case=False, regex=False)
        if f_prod:
            mask &= planned["product"].isin(f_prod)
        if f_reg:
            mask &= planned["region"].isin(f_reg)
        pids = planned.loc[mask, "project_id"].tolist()
        if pids:
            if st.session_state.get("rec_project") not in pids:      # 조건을 바꿔 목록에서 빠지면 첫 프로젝트로
                st.session_state["rec_project"] = pids[0]
            pid = fc[3].selectbox(f"예정 프로젝트 ({len(pids)}/{len(planned)}건)", pids, key="rec_project",
                                  format_func=lambda p: f"{names.get(p, p)}  ·  {C.month_label(planned.set_index('project_id').loc[p, 'start_month'])} 착수")
        else:
            fc[3].selectbox(f"예정 프로젝트 (0/{len(planned)}건)", ["조건에 맞는 프로젝트 없음"], disabled=True, key="rec_project_none")
    if not pids:
        C.empty("조건에 맞는 예정 프로젝트가 없습니다. 검색어나 상품·지역 조건을 줄여 주세요.")
        st.stop()
    PL = planned.set_index("project_id")
    P = PL.loc[pid]
    product, client, region = P["product"], P["client"], P["region"]

    CSV_COLS = ["프로젝트 코드", "프로젝트명", "공종", "배치 예정 직책", "사번", "성명", "현재 직책", "추천 점수", "유사경험 여부", "일치 기준",
                "근거 프로젝트", "계획 투입 시작월", "계획 투입 종료월", "실제 투입 가능월", "투입 지연 개월", "가용 상태", "후보 선정 상태",
                "계획 M/M", "유효 확보 M/M", "일정 충돌 여부", "검토 사유"]
    # ---- 선택 상태(한 세션 = 배치 시나리오 하나). 2026-12-14 정합성 개선: 확보 산정은 src/staffing_plan.py 하나로 한다.
    #      선택(체크) ≠ 배치: 선택한 사람은 가용 상태·요청 인원에 따라 배치 예정 / 예비 후보 / 검토 필요로 나뉜다.
    if "sel" not in st.session_state:
        st.session_state["sel"] = {}
    SEL = st.session_state["sel"]                                   # 선택(체크): {"프로젝트|직무": {사번}}
    SEQ = st.session_state.setdefault("sel_seq", {})                # 선택 순서: {"프로젝트|직무|사번": n} — 자리 배정·프로젝트 간 우선
    RES = st.session_state.setdefault("sel_reserve", {})            # 예비 후보 표시: {"프로젝트|직무": {사번}} — 자동 승격하지 않음
    KEYR = st.session_state.setdefault("keyrole", {})               # 핵심직책 배치 예정 지정: {프로젝트: {직책: 사번}}

    def sel_key(job: str, q: str | None = None) -> str:
        return f"{q or pid}|{job}"

    def ckey(job: str) -> str:
        return f"cand_{pid}_{job}"

    order = {j: i for i, j in enumerate(C.JOB_ORDER)}
    jobs_df, monthly, _ = ov.project_plan(data, pos, pid)
    job_list = sorted(jobs_df["job"], key=lambda j: order.get(j, 99))
    for j in job_list:                                              # 후보 표에서 체크한 결과를 화면을 그리기 전에 반영
        fe = CT.selection_from_frontend(ckey(j))
        if fe is not None:
            SEL[sel_key(j)] = set(fe)

    def sync_state() -> None:
        """선택 순서·예비 표시·핵심직책 지정을 지금 선택(체크)과 맞춘다. 해제한 사람의 순서·예비·지정은 지운다."""
        n = int(st.session_state.get("sel_seq_n", 0))
        for k_, ch in SEL.items():
            for p_ in sorted(ch):
                if f"{k_}|{p_}" not in SEQ:
                    n += 1
                    SEQ[f"{k_}|{p_}"] = n
            if k_ in RES:
                RES[k_] &= set(ch)
        for sk in [x for x in SEQ if x.rsplit("|", 1)[1] not in SEL.get(x.rsplit("|", 1)[0], set())]:
            del SEQ[sk]
        for q_, roles in KEYR.items():
            chosen_q = set().union(*[v for k_, v in SEL.items() if k_.split("|", 1)[0] == q_])
            for r_ in [r_ for r_, p_ in roles.items() if p_ not in chosen_q]:
                del roles[r_]
        st.session_state["sel_seq_n"] = n

    sync_state()
    jobs_df = jobs_df.set_index("job").loc[job_list].reset_index()
    OPEN = {r.job: int(r.open) for r in jobs_df.itertuples() if r.open > 0}
    WIN = {r.job: (int(r.win_start), int(r.win_months)) for r in jobs_df.itertuples()}
    P_START, P_MONTHS = int(P["start_month"]), int(P["months"])
    _plans_cache: dict = {}

    def plans_of(q: str) -> list:
        """프로젝트 q의 공종 계획(공종 투입 모양 = 한 사람의 월별 요청 투입률)."""
        if q not in _plans_cache:
            pr_ = data.projects.set_index("project_id").loc[q]
            s0, m0 = int(pr_["start_month"]), int(pr_["months"])
            jd = ov.project_plan(data, pos, q)[0]
            kr = pos[(pos["project_id"] == q) & (pos["role"] != "일반")].groupby("job")["role"].agg(tuple)
            _plans_cache[q] = sorted([SP.JobPlan(r.job, s0, m0, int(r.win_start), int(r.win_end), int(r.booked), int(r.open),
                                                 ov.loading_shape(r.job, s0, m0), tuple(kr.get(r.job, ()))) for r in jd.itertuples()],
                                     key=lambda jp: order.get(jp.job, 99))
        return _plans_cache[q]

    PLANS = plans_of(pid)
    PLAN_OF = {jp.job: jp for jp in PLANS}
    VAC = [(r.role, r.job) for r in pos[(pos["project_id"] == pid) & (pos["role"] != "일반")].itertuples()]
    BOOKED_ROLES = set(data.assignments.loc[(data.assignments["project_id"] == pid) & data.assignments["key_role"].notna(), "key_role"])

    def pct(v) -> str:
        return "산정 불가" if v is None else f"{v:.0%}"

    def jobreq_table(res, krs: dict) -> str:
        """공종별 소요 인원 표(2026-12-14 사용자 요청): 직군(대분류, 여러 행에 걸친 띠) | 공종(중분류) | 투입 기간('27.01 ~ 27.12') |
        계획·확정·요청·배치 예정·미충원(같은 폭) | 충원율 | 핵심직책(직책마다 한 줄, 이름 | 상태 배지). 고정 표 배치라 칸 폭이 글자에 따라 늘지 않는다."""
        esc = C.esc
        # 칸 몫(%)은 C.JRT_W: 표 폭에 따라 3단계(2026-12-14 사용자 요청: 넓을 때 핵심직책 칸을 줄이고 왼쪽 칸을 넓게).
        # 기본값은 1366px(표 약 566px)에서 '미충원' 머리글이 한 줄, 충원율 막대·핵심직책 배지가 칸 안에 들게 측정해 정함
        heads = [("직군", ""), ("공종", ""), ("투입 기간", ""), ("계획", ""), ("확정", ""), ("요청", ""),
                 ("배치 예정", "요청 인원 안에서 배치 가능한 후보. 아래 '조정 N' = 그중 공종 시작보다 늦게 투입 가능한 사람"),
                 ("미충원", "미충원 = 요청 − 시작일부터 투입 가능한 배치 예정(0 미만은 0)"),
                 ("충원율", "시작일 기준 충원율 = (확정 + 시작일부터 투입 가능한 배치 예정) ÷ 계획"), ("핵심직책", "")]
        th = "".join(f'<th class="c{i}"' + (f' title="{esc(t)}"' if t else "") + f">{esc(h).replace(' ', '<br>') if h == '배치 예정' else esc(h)}</th>"
                     for i, (h, t) in enumerate(heads))
        groups: dict = {}
        for jr in res.jobs:
            groups.setdefault(C.GROUP_OF_JOB.get(jr.job, jr.job), []).append(jr)
        body = ""
        for g, lst in groups.items():
            for i, jr in enumerate(lst):
                trade = "" if jr.job == "사업" else ("총괄" if jr.job.endswith("총괄") else jr.job.split("-", 1)[1])
                band = f'<td class="band" rowspan="{len(lst)}">{esc(g)}</td>' if i == 0 else ""
                pl = f"{jr.placed_ok + jr.placed_delayed}" + (f"<small>조정 {jr.placed_delayed}</small>" if jr.placed_delayed else "")
                fr = ("" if jr.fill_rate is None else
                      f'<span class="mb"><i style="width:{jr.fill_rate * 100:.0f}%"></i></span><span class="mp">{jr.fill_rate * 100:.0f}%</span>')
                roles = [r_ for r_, j_ in VAC if j_ == jr.job]
                kr = ('<span class="krg">' + "".join(f"<b>{esc(r_)}</b>{C.state_tag(krs[r_], SP.KR_TONE[krs[r_]])}" for r_ in roles)
                      + "</span>") if roles else ""
                body += (f'<tr data-job="{esc(jr.job)}">{band}<td class="nw">{esc(trade)}</td>'
                         f'<td class="nw pd">{C.short_month(jr.win_start)} ~ {C.short_month(jr.win_end)}</td>'
                         f'<td class="n">{jr.plan}</td><td class="n">{jr.booked}</td><td class="n">{jr.open}</td><td class="n jn">{pl}</td>'
                         f'<td class="n">{jr.unfilled}</td><td class="nw">{fr}</td><td>{kr}</td></tr>')
        return f'<div class="jrtw"><div class="mtw"><table class="mt big stab jrt"><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div></div>'

    # ---- 위쪽 패널 자리(값은 확보 산정 뒤에 채운다: 후보 선택 조건을 먼저 읽어야 하므로)
    top_l, top_r = st.columns([1, 2.1])
    pov_box = top_l.container(key="panel_pov", border=True)
    sc_box = top_r.container(key="panel_scurve", border=True)
    mid_l, mid_r = st.columns([1.75, 1])
    jr_box = mid_l.container(key="panel_jobreq", border=True)
    status_box = mid_r.container(key="panel_status", border=True)

    def render_top(res, krs: dict) -> None:
        """프로젝트 개요 · S-curve · 공종별 소요 인원: 모두 같은 산정 결과(res)를 쓴다."""
        curve = pd.DataFrame({"month": np.arange(P_START, P_START + P_MONTHS), "plan_hc": res.plan_hc, "secured_hc": res.secured_hc})
        curve["plan_cum"], curve["secured_cum"] = curve["plan_hc"].cumsum(), curve["secured_hc"].cumsum()
        plan_mm, sec_mm = res.plan_mm, res.secured_mm
        n_place = res.placed_ok + res.placed_delayed
        with pov_box:
            C.panel_title("프로젝트 개요", right=pid)
            st.markdown(C.kv([
                ("프로젝트", names.get(pid, pid), True),
                ("발주처", client, False), ("지역", C.region_label(region), False),
                ("상품", product, False), ("도급액", C.amount_label(P["contract_eok"]), False),
                ("기간", f"{C.month_label(P['start_month'])} ~ {C.month_label(P['end_month'])} · {int(P['months'])}개월", True),
                # 2026-12-14 사용자 요청: '계획 인원 · 미충원 · 공종' 한 줄(두 배치 모두 셋으로 나눔), '계획 M/M · 확보 M/M' 한 줄.
                # 넓은 개요(4칸)는 아랫줄 = 확정·요청·배치 예정 | 계획 M/M | 확보 M/M(셋으로 나눔), 좁은 개요(2칸)는 확정·요청·배치 예정이 한 줄 전체
                ("계획 인원", f"{res.plan_heads}명", C.THIRD), ("미충원", f"{res.unfilled}명", C.THIRD),
                ("공종", f"{len(PLANS)}개", C.THIRD),
                # 같은 날 사용자 요청: 개요의 핵심직책 삭제(공종별 소요 인원 표에 있음), 확정·요청·배치 예정 이름과 음영 값 정렬
                ("", C.kv_parts([("확정", res.booked), ("요청", res.requested), ("배치 예정", n_place)], "명"), (12, 4)),
                ("계획 M/M", f"{plan_mm:,.0f}", (6, 4)), ("확보 M/M", f"{sec_mm:,.0f} ({pct(res.mm_rate)})", (6, 4))]),
                unsafe_allow_html=True)
            st.caption("계획 인원 = 공종별 최대 인원 합(확정 + 요청). 미충원 = 공종별 (요청 − 시작일부터 투입 가능한 배치 예정) 합."
                       + ("" if P["start_month"] <= AS_OF + C.HORIZON else
                          " 6개월 뒤 착수라 아직 후속 배정이 없고, 수급·채용 화면의 6개월 소요에는 들어가지 않습니다."))
        with sc_box:
            C.panel_title("인력 투입 S-curve", right="가상 투입 계획 · 설계 앞쪽, 공사 뒤쪽")
            st.markdown(C.legend(SC.legend_items_scurve(), tail="누적 M/M"), unsafe_allow_html=True)
            st.altair_chart(SC.s_curve(curve), width="stretch",
                            alt=f"인력 투입 S-curve: 준공까지 누적 계획 {plan_mm:,.0f} M/M 중 {sec_mm:,.0f} M/M({pct(res.mm_rate)}) 확보")
            st.markdown(C.legend(SC.legend_items_groups(monthly["group"]), tail="월별 계획 투입 인원(직군별 쌓음)"), unsafe_allow_html=True)
            st.altair_chart(SC.monthly_bars(monthly, curve["month"].tolist()), width="stretch",
                            alt="월별 계획 투입 인원(직군별): 설계는 앞쪽, 공사는 뒤쪽에 몰리고 사업은 전 기간 일정합니다")
            st.caption("계획 = 공종별 계획 인원 × 직군별 투입 모양(가상). 확보 = 확정(후속 배정) + 배치 예정자의 월별 유효 투입"
                       "(실제 투입 가능한 달만, 예비·검토 필요 제외). 마우스를 올리면 월별 값이 나옵니다.")
        with jr_box:
            C.panel_title("공종별 소요 인원", right=f"요청 {res.requested}명 · 확정 {res.booked}명 · 배치 예정 {n_place}명")
            st.markdown(jobreq_table(res, krs), unsafe_allow_html=True)
            st.caption("계획 = 확정(후속 배정) + 요청. 일정 충돌·정보 부족 후보와 요청을 넘은 예비 후보는 배치 예정·충원율·확보 M/M에 넣지 않습니다. "
                       "투입 기간은 직군별 가상 투입 계획(설계 착수~45%, 공사 20%~준공, 사업 전 기간)입니다. 공사 총괄 = 공사팀장, 설계 총괄 = EM.")

    if not OPEN:
        RESULT = SP.compute(PLANS, {})
        render_top(RESULT, SP.key_role_status(VAC, BOOKED_ROLES, {}, RESULT))
        with status_box:
            C.panel_title("선택 현황")
            C.empty("이 프로젝트에는 요청(미충원) 인원이 없습니다.")
        st.stop()

    extra = ps[["person_id", "role", "long_flag", "run_months", "status"]]

    @st.cache_data(show_spinner="후보를 계산하는 중...")
    def run(job_label, start_month, months, decision_month, headcount, product, client, region, weights):
        d, _ = C.load_ops()
        req = rc.Request(product=product, client=client, region=region, group=C.GROUP_OF_JOB[job_label], job=job_label,
                         start_month=start_month, months=months, headcount=headcount, weights=weights,
                         decision_month=decision_month, flex_months=FLEX_MAX)
        return rc.recommend(req, d, avail_filter="전체")

    REC_COLS = [{"k": "id", "label": "이름 · 사번", "type": "id"}, {"k": "pick", "label": "선정", "type": "tags"},
                {"k": "role", "label": "직책"},
                {"k": "score", "label": "점수", "type": "score"}, {"k": "similar", "label": "유사경험", "type": "flag", "tag": "sim", "text": "유사"},
                {"k": "ev_project", "label": "근거 프로젝트", "type": "proj"}, {"k": "ev_period", "label": "근거 기간", "type": "muted"},
                {"k": "ev_match", "label": "일치 기준"}, {"k": "avail", "label": "가용", "type": "avail", "tone": "avail_tone"},
                {"k": "start", "label": "가능 시작"}, {"k": "long", "label": "장기", "type": "flag", "tag": "long", "text": "장기"},
                {"k": "key_roles", "label": "핵심직책 이력"}]

    # ---- 후보 선택: 고정 요약 → 추천 조건(표 바로 위) → 공종 → 후보 표
    job_opts = list(OPEN)
    with st.container(key="panel_cand", border=True):
        C.panel_title("후보 선택", right="조건을 정하고 공종을 고른 뒤 표 왼쪽 칸을 체크 · 행에 마우스를 올리면 상세", anchor="pick-cand")
        sticky = st.container(key="sticky_sum")          # 스크롤해도 패널 위쪽에 남는 요약(값은 산정 뒤에 채운다)
        st.markdown(f'<div class="sec">추천 조건 <span>일치 비교 기준: {C.esc(product)} · {C.esc(client)} · {C.esc(region)}</span></div>',
                    unsafe_allow_html=True)
        cc = st.columns([2.5, 1.3, 1.7, 1.0], vertical_alignment="bottom")
        avail_mode = cc[0].radio("가용 조건", ["시작일 투입 가능", AVAIL_N, "가용 무관"], index=1, horizontal=True,
                                 help="표에 보일 후보의 범위만 정합니다(가용 상태·확보 산정은 바뀌지 않음). 시작일 = 공종별 투입 시작월.")
        flex_v = cc[1].slider("N (개월)", 1, FLEX_MAX, 6, disabled=avail_mode != AVAIL_N,
                              help="‘N개월 내 투입 가능 포함’을 고를 때만 적용합니다.")
        flex = int(flex_v) if avail_mode == AVAIL_N else 0
        match_mode = cc[2].radio("일치 기준", MATCH_OPTS, index=0, horizontal=True,
                                 help="100% 일치만: 이 프로젝트와 상품·발주처·지역이 한 프로젝트에서 모두 일치한 경험이 있는 후보만 보여 줍니다.")
        with cc[3].popover("고급 설정", icon=":material/tune:", width="stretch"):
            st.markdown("**가중치 · 기준일 · 목표 투입률**")
            w_raw = [st.slider("상품 가중치", 0, 100, 40), st.slider("발주처 가중치", 0, 100, 35), st.slider("지역 가중치", 0, 100, 25)]
            d1, d2 = st.columns(2)
            dy = d1.selectbox("기준일 연도", list(range(2025, 2030)), index=1)
            dm = d2.selectbox("기준일 월", list(range(1, 13)), index=11)
            target_pct = st.number_input("목표 유사경험 투입률(%)", 0, 100, 0, help="0이면 표시하지 않습니다. 분석 결과가 아니라 사용자 가정입니다.")
            w_sum = sum(w_raw)
            if w_sum:
                st.caption(f"적용: 상품 {w_raw[0] / w_sum:.0%} · 발주처 {w_raw[1] / w_sum:.0%} · 지역 {w_raw[2] / w_sum:.0%}. "
                           "유사경험자 표시는 가중치와 무관하게 ‘세 기준 중 2개 이상 일치’로 고정됩니다. 기준일 이전에 수행한 이력만 경험으로 셉니다.")
        weights = tuple(v / w_sum for v in w_raw) if w_sum else None
        decision_month = rc.to_month(dy, dm)
        if weights is None:
            st.error("가중치가 모두 0입니다. ‘고급 설정’에서 하나 이상 올려 주세요.")
            st.stop()
        filter_name = {"시작일 투입 가능": "즉시 가용", AVAIL_N: "가용 후보", "가용 무관": "전체"}[avail_mode]

        def frame(q: str, job: str) -> pd.DataFrame:
            """프로젝트 q·공종의 후보 전체(가용 상태 포함). 추천 조건 필터와 무관 — 확보 산정은 이 값을 쓴다."""
            pr_ = data.projects.set_index("project_id").loc[q]
            jp_ = next(x for x in plans_of(q) if x.job == job)
            return run(job, jp_.win_start, jp_.win_end - jp_.win_start + 1, decision_month, max(1, jp_.open),
                       pr_["product"], pr_["client"], pr_["region"], weights)

        def full_of(job: str) -> pd.DataFrame:
            return frame(pid, job)

        def build_picks(q: str) -> dict:
            """프로젝트 q에서 선택한 사람 → SP.Pick(가용 상태·실제 가용 시작월·유사경험·선택 순서·예비 표시·중복)."""
            entries = []
            for jp_ in plans_of(q):
                ch = SEL.get(sel_key(jp_.job, q), set())
                if not ch:
                    continue
                fr = frame(q, jp_.job).set_index("person_id")
                for p_ in ch:
                    seq = SEQ.get(f"{sel_key(jp_.job, q)}|{p_}", 0)
                    if p_ in fr.index:
                        r_ = fr.loc[p_]
                        a_s = None if pd.isna(r_["avail_start"]) else int(r_["avail_start"])
                        entries.append((seq, jp_.job, p_, SP.avail_state(r_["avail"], r_["avail_start"]), a_s, bool(r_["similar"]),
                                        str(r_.get("exp_status", "")) == "확인 필요"))
                    else:                                        # 후보 목록에 없으면 가용성을 판단할 수 없다
                        entries.append((seq, jp_.job, p_, SP.UNKNOWN, None, False, False))
            picks, first_job = {}, {}
            for seq, job, p_, stt, a_s, simi, miss in sorted(entries):
                dup = p_ in first_job and first_job[p_] != job      # 같은 프로젝트의 다른 공종에 먼저 선택됨 → 중복
                first_job.setdefault(p_, job)
                picks.setdefault(job, []).append(SP.Pick(p_, stt, a_s, simi, seq, p_ in RES.get(sel_key(job, q), set()), dup, miss))
            return picks

        # 같은 배치 시나리오(이 세션)의 다른 프로젝트 배치 예정 → 프로젝트 간 중복·우선순위(먼저 선택한 쪽 우선)
        valid_q = set(data.projects["project_id"])
        others = []
        for q in sorted({k_.split("|", 1)[0] for k_, v in SEL.items() if v} - {pid}):
            if q not in valid_q:
                continue
            pq = plans_of(q)
            rq = SP.compute(pq, build_picks(q))
            for pr_ in rq.people:
                if pr_.pick == SP.PLACED and pr_.req_monthly is not None:
                    others.append(SP.Placement(q, pr_.job, pr_.person_id, SEQ.get(f"{q}|{pr_.job}|{pr_.person_id}", 0),
                                               {pq[0].proj_start + i: float(v) for i, v in enumerate(pr_.req_monthly) if v > SP.EPS}))
        PICKS = build_picks(pid)
        first_seq = {}
        for lst in PICKS.values():
            for p in lst:
                first_seq[p.person_id] = min(p.seq, first_seq.get(p.person_id, p.seq))
        base = rc.monthly_load(data.assignments[data.assignments["person_id"].isin(list(first_seq))], P_START, P_START + P_MONTHS - 1)
        LOADS = {}
        for p_, sq in first_seq.items():
            arr = np.zeros(P_MONTHS)
            for m_, l_ in base.loc[base["person_id"] == p_, ["month", "load"]].itertuples(index=False):
                arr[int(m_) - P_START] += float(l_)
            LOADS[p_] = arr + SP.prior_load(others, pid, p_, sq, P_START, P_MONTHS)
        RESULT = SP.compute(PLANS, PICKS, LOADS)
        for job, lst in RESULT.newly_reserved.items():                  # 요청 초과 → 예비 표시를 저장(자동 승격 안 함)
            RES.setdefault(sel_key(job), set()).update(lst)
            st.toast("요청 인원을 초과하여 예비 후보로 등록되었습니다. 예비 후보는 확보 인원과 M/M에 반영되지 않습니다.",
                     icon=":material/info:")
        mine = [SP.Placement(pid, p.job, p.person_id, SEQ.get(f"{pid}|{p.job}|{p.person_id}", 0),
                             {P_START + i: float(v) for i, v in enumerate(p.req_monthly) if v > SP.EPS})
                for p in RESULT.people if p.pick == SP.PLACED and p.req_monthly is not None]
        OVERLAPS = [o for o in SP.overlaps(others + mine) if pid in o["projects"]]
        PICK_OF = {(p.job, p.person_id): p for p in RESULT.people}

        def pick_tags(job: str, person: str, out_of_filter: bool) -> list:
            p = PICK_OF.get((job, person))
            tags = []
            if p is not None:
                if p.pick == SP.PLACED:
                    tags.append(["배치 예정", "sel", "●", "배치 예정 — 시작일부터 투입 가능"] if p.state == SP.AVAILABLE else
                                ["일정 조정", "delay", "◷", f"배치 예정(일정 조정 필요) — {p.reason}"])
                elif p.pick == SP.RESERVE:
                    tags.append(["예비", "none", "○", "예비 후보 — 요청 인원 초과, 확보 인원·M/M에 넣지 않음"])
                else:
                    tags.append(["검토 필요", "review", "!", f"검토 필요 — {p.reason}"])
            if out_of_filter:
                tags.append(["조건 미충족", "out", "⊘", "현재 조건 미충족 — 지금 추천 조건(가용·일치 기준)에는 맞지 않는 기존 선택"])
            return tags

        def rec_rows(tt: pd.DataFrame, job: str, out_ids: set) -> list[dict]:
            """추천 후보 표 칸 값 + 팝업 상세(관련 경험은 상품·발주처·지역 일치 순)."""
            det = detail_map(tt["person_id"].tolist(), {"product": product, "client": client, "region": region})
            out = []
            for r in tt.to_dict("records"):
                d = dict(det[r["person_id"]])
                txt, tone = avail_text(r["avail"])
                ev = "" if pd.isna(r["evidence_project"]) else str(names.get(r["evidence_project"], r["evidence_project"]))
                period, match = _s(r["evidence_period"]), _s(r["evidence_match"])
                # 근거 기간은 좁은 칸이라 짧은 월('12.11~14.12', 2026-12-14 1366px 표 폭), 전체 기간은 팝업(ev_sub)에
                short_period = " ~ ".join(C.short_month(rc.to_month(int(x[:4]), int(x[5:7]))) for x in period.split(" ~ ")) if period else ""
                d.update({"score": float(r["score"]), "similar": bool(r["similar"]), "ev_project": ev, "ev_period": short_period.replace(" ~ ", "~"),
                          "ev_match": match,
                          "avail": txt, "avail_tone": tone, "start": rc.month_label(r["avail_start"]), "key_roles": _s(r["key_roles"]),
                          "avail_note": txt, "ev_title": f"추천 근거 · 점수 {float(r['score']):.1f}",
                          "ev_sub": " · ".join(x for x in (period, match) if x),
                          "pick": pick_tags(job, r["person_id"], r["person_id"] in out_ids)})
                out.append(d)
            return out

        def shown(t_full: pd.DataFrame) -> pd.DataFrame:
            t = rc.filter_available(t_full, filter_name, flex)
            if match_mode == "100% 일치만":
                t = t[t["score"] >= 99.95]
            return t.merge(extra, on="person_id", how="left")

        def job_counts(job: str) -> dict:
            jr = next((x for x in RESULT.jobs if x.job == job), None)
            return {} if jr is None else {"placed": jr.placed_ok + jr.placed_delayed, "res": jr.reserve, "rev": jr.review, "unf": jr.unfilled}

        # 공종 버튼: 숫자 = 배치 예정 / 요청 인원(표에서 체크하면 바로 바뀐다)
        cur = st.pills("공종 (배치 예정 / 요청 인원)", job_opts, key=f"rec_job_{pid}", default=job_opts[0], required=True,
                       format_func=lambda j: f"{j}  {job_counts(j).get('placed', 0)}/{OPEN[j]}")
        lab = cur if cur in OPEN else job_opts[0]
        s_j, m_j = WIN[lab]
        hc = OPEN[lab]
        t_full = full_of(lab)
        t = shown(t_full)
        chosen = SEL.get(sel_key(lab), set())
        jc = job_counts(lab)
        n_sim, n_now = int(t["similar"].sum()), int((t["avail"] == "즉시 가용").sum())
        out_filter = chosen - set(t["person_id"])
        rev_txt = f" · 검토 필요 <b>{jc.get('rev', 0)}</b>명" if jc.get("rev") else ""
        st.markdown(C.stat_strip(
            [f'<span class="hd">{C.esc(lab)}</span>',
             f'요청 <b>{hc}</b>명 · 배치 예정 <b>{jc.get("placed", 0)}</b>명 · 예비 <b>{jc.get("res", 0)}</b>명'
             f'{rev_txt} · 미충원 <b>{jc.get("unf", hc)}</b>명', "|",
             f'투입 {C.esc(C.month_label(s_j))} ~ {C.esc(C.month_label(s_j + m_j - 1))} ({m_j}개월)', "|",
             f'조건 통과 <b>{len(t):,}</b>명 · 기존 선택 <b>{len(chosen)}</b>명 · 조건 외 선택 <b>{len(out_filter)}</b>명',
             f'(전체 후보 {len(t_full):,} · 유사경험 {n_sim} · 시작일 투입 가능 {n_now})']
            + (["|", "후보: 이 직책 이력 보유자 전체(현재 공종 무관)"] if lab in C.LEAD_JOBS else [])), unsafe_allow_html=True)
        r1 = st.columns([3.2, 1.25, 1.6, 1.6], vertical_alignment="center")       # 표시 인원 · 초기화 버튼은 요약 띠 아래 한 줄
        top_n = int(r1[1].selectbox("표시할 후보 수", [20, 50, 100, 200, 500], index=1, key=f"topn_{pid}_{lab}",
                                    format_func=lambda n: f"상위 {n}명 표시", label_visibility="collapsed"))

        def clear_job(job: str) -> None:
            k_ = sel_key(job)
            SEL[k_] = set()
            RES.pop(k_, None)
            for sk in [x for x in SEQ if x.startswith(k_ + "|")]:
                del SEQ[sk]
            for r_, j_ in VAC:
                if j_ == job:
                    KEYR.get(pid, {}).pop(r_, None)
            CT.reset_selection(ckey(job))

        if r1[2].button("현재 공종 선택 초기화", key=f"clr_{pid}_{lab}", disabled=not chosen, width="stretch",
                        help=f"‘{lab}’ 공종의 선택·예비 표시만 지웁니다."):
            clear_job(lab)
            st.rerun()
        any_sel = any(SEL.get(sel_key(j)) for j in job_list)
        with r1[3].popover("프로젝트 전체 초기화", icon=":material/restart_alt:", width="stretch", disabled=not any_sel):
            st.markdown(f"**{C.esc(names.get(pid, pid))}**의 모든 공종 선택·예비 표시·핵심직책 지정을 지웁니다. 다른 프로젝트 선택은 그대로입니다.")
            if st.button("전체 초기화 확인", type="primary", key=f"clr_all_{pid}", width="stretch"):
                for j in job_list:
                    clear_job(j)
                KEYR.pop(pid, None)
                st.rerun()
        sh = t.head(top_n)
        pinned_ids = chosen - set(sh["person_id"])                     # 상위 목록 밖이거나 현재 조건 밖인 기존 선택 → 표 아래 고정
        pinned = t_full[t_full["person_id"].isin(pinned_ids)].merge(extra, on="person_id", how="left")
        pinned = pinned.assign(_out=pinned["person_id"].isin(out_filter)).sort_values(["_out", "person_id"], ascending=[False, True]).drop(columns="_out")
        view_t = pd.concat([sh, pinned], ignore_index=True)
        CT.candidate_table(rec_rows(view_t, lab, out_filter), REC_COLS, ckey(lab), selectable=True, selected=sorted(chosen),
                           pinned=sorted(pinned["person_id"]), height=min(37 * len(view_t) + 44, 520),
                           foot=f"관련 경험의 ● 일치 · ✕ 불일치 = 이 프로젝트와 비교한 조건(상품·발주처·지역). 사진은 가상 일러스트. 기준월 {rc.month_label(AS_OF)}.")
        # 이 공종의 즉시 확인할 경고(일정 충돌 · 시작일 조정) + 예비 안내
        jp_cur = [p for p in RESULT.people if p.job == lab]
        cur_conf = [p for p in jp_cur if p.pick == SP.REVIEW]
        cur_delay = [p for p in jp_cur if p.pick == SP.PLACED and p.state == SP.DELAYED]
        res_list = [p.person_id for p in jp_cur if p.pick == SP.RESERVE]
        placed_list = [p.person_id for p in jp_cur if p.pick == SP.PLACED]
        if cur_conf:
            st.markdown('<div class="rnote err"><b>! 검토 필요 ' + str(len(cur_conf)) + '명</b> — '
                        + C.esc(", ".join(f"{C.person_label(p.person_id)}({p.reason.split(' — ')[0]})" for p in cur_conf[:4]))
                        + (" 외" if len(cur_conf) > 4 else "") + ". 배치 예정 자리를 차지하지 않고 확보 인원·M/M에 넣지 않습니다.</div>",
                        unsafe_allow_html=True)
        if cur_delay:
            st.markdown('<div class="rnote warn"><b>◷ 시작일 조정 필요 ' + str(len(cur_delay)) + '명</b> — '
                        + C.esc(", ".join(f"{C.person_label(p.person_id)} {rc.month_label(p.actual_start)}부터({p.delay}개월 늦음)"
                                          for p in cur_delay[:4])) + (" 외" if len(cur_delay) > 4 else "")
                        + ". 시작일 기준 충원에서는 빼고, 실제 투입 가능한 달의 M/M만 확보에 넣습니다.</div>", unsafe_allow_html=True)
        if res_list:
            st.markdown('<div class="rnote"><b>○ 요청 인원을 초과하여 예비 후보로 등록되었습니다.</b> 예비 후보는 확보 인원과 M/M에 반영되지 않습니다. '
                        '배치 예정자를 해제해도 예비 후보는 자동으로 올라가지 않으니, 아래에서 직접 교체하세요.</div>', unsafe_allow_html=True)
            sw = st.columns([2, 2, 1.1], vertical_alignment="bottom")
            up = sw[0].selectbox("배치 예정으로 올릴 예비 후보", res_list, format_func=C.person_label, key=f"sw_up_{pid}_{lab}")
            free = OPEN[lab] - len(placed_list)
            opts = (["(빈 자리에 올리기)"] if free > 0 else []) + placed_list
            down = sw[1].selectbox("예비로 내릴 배치 예정자", opts, key=f"sw_dn_{pid}_{lab}",
                                   format_func=lambda x: x if x.startswith("(") else C.person_label(x))
            if sw[2].button("교체", key=f"sw_go_{pid}_{lab}", width="stretch", icon=":material/swap_horiz:"):
                RES.setdefault(sel_key(lab), set()).discard(up)
                if not down.startswith("("):
                    RES[sel_key(lab)].add(down)
                st.rerun()
        # 핵심직책 배치 예정 지정(이력이 있다고 자동으로 주지 않는다, 한 사람은 한 직책만)
        roles_here = [r_ for r_, j_ in VAC if j_ == lab]
        if roles_here and chosen:
            kr_map = KEYR.setdefault(pid, {})
            kc = st.columns(max(2, len(roles_here)))
            changed = False
            ordered = sorted(chosen, key=lambda p_: SEQ.get(f"{sel_key(lab)}|{p_}", 0))
            for i, r_ in enumerate(roles_here):
                taken = {p_ for rr, p_ in kr_map.items() if rr != r_}
                opts = ["미선정"] + [p_ for p_ in ordered if p_ not in taken]
                cur_v = kr_map.get(r_, "미선정")
                v = kc[i].selectbox(f"{r_} 배치 예정자 지정", opts, index=opts.index(cur_v) if cur_v in opts else 0,
                                    format_func=lambda x: x if x == "미선정" else f"{C.person_label(x)} · {PICK_OF[(lab, x)].pick if (lab, x) in PICK_OF else ''}",
                                    help="핵심직책 이력이 있어도 자동으로 정하지 않습니다. 배치 예정(시작일 투입 가능)이면 '후보 선정', 늦게 투입이면 '일정 조정 필요', 예비·검토 필요면 '검토 필요'.")
                if v != cur_v and not (v == "미선정" and r_ not in kr_map):
                    changed = True
                    if v == "미선정":
                        kr_map.pop(r_, None)
                    else:
                        kr_map[r_] = v
            if changed:
                st.rerun()
        if n_sim < hc:
            st.caption(f"유사경험자가 {n_sim}명으로 요청 {hc}명에 못 미칩니다. 경험 점수가 낮은 후보는 새 경험 기회로 따로 검토할 수 있습니다.")
        if match_mode == "100% 일치만" and len(t) == 0:
            C.empty("세 기준이 모두 일치한 경험을 가진 후보가 없습니다. ‘일치도 높은 순’으로 바꾸면 부분 일치 후보를 볼 수 있습니다.")
        st.caption("정렬: 점수 높은 순 → 투입 가능 시작일 빠른 순 → 사번 순. 순위는 능력 전체의 서열이 아닙니다. "
                   "표 아래 파란 줄 = 상위 목록 밖이거나 현재 조건에 맞지 않는 기존 선택(‘현재 조건 미충족’ 배지). 조건을 바꿔도 선택은 해제되지 않습니다.")

    # ---- 산정 결과를 위쪽 패널·고정 요약·선택 현황에 그린다(모두 같은 RESULT)
    KRS = SP.key_role_status(VAC, BOOKED_ROLES, KEYR.get(pid, {}), RESULT)
    render_top(RESULT, KRS)
    n_conf = sum(1 for p in RESULT.people if p.pick == SP.REVIEW and p.state == SP.CONFLICT)
    n_unk = sum(1 for p in RESULT.people if p.pick == SP.REVIEW and p.state == SP.UNKNOWN)
    with sticky:
        st.markdown(
            '<div class="ssum">'
            f'<span>계획<b>{RESULT.plan_heads}</b></span><span>{C.state_tag("확정", "ok")}<b>{RESULT.booked}</b></span>'
            f'<span>{C.state_tag("배치 예정", "sel")}<b>{RESULT.placed_ok}</b></span>'
            f'<span>{C.state_tag("일정 조정", "delay")}<b>{RESULT.placed_delayed}</b></span>'
            f'<span>{C.state_tag("예비", "none")}<b>{RESULT.reserve}</b></span>'
            + (f'<span>{C.state_tag("검토 필요", "review")}<b>{RESULT.review}</b></span>' if RESULT.review else "")
            + '<i class="sep"></i>'
            f'<span>미충원<b>{RESULT.unfilled}</b></span><span>M/M 확보율<b>{pct(RESULT.mm_rate)}</b></span>'
            f'<span>예상 유사경험 투입률<b>{pct(RESULT.similar_rate)}</b></span></div>', unsafe_allow_html=True)

    def plan_csv(res) -> pd.DataFrame:
        """선택 인력 CSV: 화면과 같은 산정 결과(res)에서 만든다. 배치 예정 → 예비 후보 → 검토 필요 순."""
        kr_by_person = {p_: r_ for r_, p_ in KEYR.get(pid, {}).items()}
        rank = {SP.PLACED: 0, SP.RESERVE: 1, SP.REVIEW: 2}
        rows = []
        for p in sorted(res.people, key=lambda x: (rank[x.pick], order.get(x.job, 99), x.person_id)):
            fr = full_of(p.job).set_index("person_id")
            r_ = fr.loc[p.person_id] if p.person_id in fr.index else None
            jp_ = PLAN_OF[p.job]
            role_now = PINFO.loc[p.person_id, "role"] if p.person_id in PINFO.index else ""
            rows.append({
                "프로젝트 코드": pid, "프로젝트명": names.get(pid, pid), "공종": p.job, "배치 예정 직책": kr_by_person.get(p.person_id, ""),
                "사번": p.person_id, "성명": PNAME.get(p.person_id, ""), "현재 직책": "" if pd.isna(role_now) else role_now,
                "추천 점수": "" if r_ is None else float(r_["score"]), "유사경험 여부": "Y" if p.similar else "N",
                "일치 기준": "" if r_ is None else _s(r_["evidence_match"]),
                "근거 프로젝트": "" if r_ is None or pd.isna(r_["evidence_project"]) else names.get(r_["evidence_project"], r_["evidence_project"]),
                "계획 투입 시작월": rc.month_label(jp_.win_start), "계획 투입 종료월": rc.month_label(jp_.win_end),
                "실제 투입 가능월": "" if p.actual_start is None else rc.month_label(p.actual_start),
                "투입 지연 개월": "" if p.actual_start is None else p.delay, "가용 상태": SP.AVAIL_TEXT[p.state],
                "후보 선정 상태": ("배치 예정(일정 조정 필요)" if p.pick == SP.PLACED and p.state == SP.DELAYED else p.pick),
                "계획 M/M": round(p.plan_mm, 2), "유효 확보 M/M": round(p.eff_mm, 2),
                "일정 충돌 여부": "Y" if p.state == SP.CONFLICT else "N", "검토 사유": p.reason})
        return pd.DataFrame(rows, columns=CSV_COLS)

    with status_box:
        C.panel_title("선택 현황", right="이 프로젝트 전체 공종 기준")
        rate = RESULT.similar_rate
        k3_sub = ("배치 예정자를 정하면 계산" if rate is None else
                  f"가정 {target_pct}% 대비 {rate * 100 - target_pct:+.0f}%p" if target_pct else
                  f"유사경험 {RESULT.similar_mm:.1f} / 배치 예정 {RESULT.placed_mm:.1f} M/M")
        n_place = RESULT.placed_ok + RESULT.placed_delayed
        st.markdown(C.tiles_grid([
            C.kpi("배치 예정 / 요청", f"{n_place} / {RESULT.requested}", "명",
                  sub=f"시작일 투입 {RESULT.placed_ok} · 일정 조정 {RESULT.placed_delayed} · 예비 {RESULT.reserve}"),
            C.kpi("미충원", RESULT.unfilled, "명", tone="warn" if RESULT.unfilled else "", flag="미충원",
                  sub=f"공종 {sum(1 for j in RESULT.jobs if j.unfilled)}개 · 시작일 기준 충원율 {pct(RESULT.fill_rate)}"),
            C.kpi("M/M 확보율", pct(RESULT.mm_rate), sub=f"유효 확보 {RESULT.secured_mm:,.1f} / 계획 {RESULT.plan_mm:,.1f} M/M"),
            C.kpi("예상 유사경험 투입률", pct(rate), sub=k3_sub)], 2), unsafe_allow_html=True)
        # 점검 결과: 중요도 순(일정 충돌 → 중복 배치 → 시작일 조정 → 정보 부족 → 미충원 → 예비), 건수 먼저·상세는 펼쳐서
        conf = [p for p in RESULT.people if p.pick == SP.REVIEW and p.state == SP.CONFLICT]
        dup = [p for p in RESULT.people if p.pick == SP.REVIEW and p.state in SP.PLACEABLE]
        late = [p for p in RESULT.people if p.pick == SP.PLACED and p.state == SP.DELAYED]
        lack = [p for p in RESULT.people if p.state == SP.UNKNOWN or "경험 이력 정보 누락" in p.reason]
        short = [j for j in RESULT.jobs if j.unfilled]
        resv = [p for p in RESULT.people if p.pick == SP.RESERVE]
        items = [(":red[**일정 충돌**]", f"{len(conf)}명", ":material/error:", conf, lambda p: f"{C.person_label(p.person_id)} · {p.job} — {p.reason}"),
                 (":red[**중복 배치**]", f"{len(OVERLAPS) + len(dup)}건", ":material/content_copy:", None, None),
                 (":orange[**시작일 조정 필요**]", f"{len(late)}명", ":material/schedule:", late,
                  lambda p: f"{C.person_label(p.person_id)} · {p.job} — {rc.month_label(p.actual_start)}부터 투입({p.delay}개월 늦음), 유효 {p.eff_mm:.1f} / 계획 {p.plan_mm:.1f} M/M"),
                 (":gray[**정보 부족**]", f"{len(lack)}명", ":material/help:", lack, lambda p: f"{C.person_label(p.person_id)} · {p.job} — {p.reason}"),
                 (":orange[**미충원**]", f"{len(short)}개 공종 {sum(j.unfilled for j in short)}명", ":material/person_off:", short,
                  lambda j: f"{j.job} {j.unfilled}명 (요청 {j.open} · 배치 예정 {j.placed_ok + j.placed_delayed}, 그중 일정 조정 {j.placed_delayed})"),
                 (":gray[**예비 후보**]", f"{len(resv)}명", ":material/bookmark:", resv, lambda p: f"{C.person_label(p.person_id)} · {p.job}")]
        shown_any = False
        for title, cnt, icon, lst, fmt in items:
            if title.startswith(":red[**중복"):
                if not (OVERLAPS or dup):
                    continue
                shown_any = True
                with st.expander(f"{title} {cnt}", icon=icon):
                    for p in dup:
                        st.markdown(f"- {C.person_label(p.person_id)} · {p.job} — {p.reason}")
                    for o in OVERLAPS:
                        st.markdown(f"- {C.person_label(o['person_id'])} — {', '.join(names.get(x, x) for x in o['projects'])}: "
                                    f"{rc.month_label(o['period'][0])} ~ {rc.month_label(o['period'][1])} 중 {o['months']}개월 겹침, "
                                    + " · ".join(f"{names.get(k_, k_)} {v:.0%}" for k_, v in o["rates"].items())
                                    + f" → 합산 {o['total']:.0%}(초과 {o['excess']:.0%}). 먼저 선택한 프로젝트가 우선이고, 겹친 달은 뒤 프로젝트 확보에서 뺍니다.")
                continue
            if not lst:
                continue
            shown_any = True
            with st.expander(f"{title} {cnt}", icon=icon):
                for x in lst[:30]:
                    st.markdown(f"- {fmt(x)}")
                if len(lst) > 30:
                    st.caption(f"외 {len(lst) - 30}건은 CSV에서 확인하세요.")
        if not RESULT.people:
            C.empty("아래 ‘후보 선택’에서 공종별로 후보를 체크하면 배치 예정·확보 M/M·유사경험 투입률과 점검 결과가 여기에 나타납니다.")
        elif not shown_any:
            st.success("일정 충돌·시작일 조정·정보 부족·미충원·예비 후보가 없습니다.")
        if RESULT.notes:
            st.caption("계산 기록: " + " / ".join(RESULT.notes))
        out_csv = plan_csv(RESULT)
        st.download_button("선택 인력 CSV 내려받기 (전체 공종)", out_csv.to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"선택_{pid}.csv", key=f"dl_{pid}", type="primary", disabled=out_csv.empty, width="stretch",
                           icon=":material/download:", mime="text/csv")

    # ---- 주소에 #pick-cand가 있으면(직접 접속·새로고침) 후보 선택 영역으로 이동. 고정 대기시간 대신 화면 변화(Mutation)를 보며
    #      앵커가 생기고 앱 실행이 끝날 때까지 맞추고, 사용자가 스크롤·클릭하면 멈춘다. 페이지를 한 번 열 때 한 번만(다시 실행 땐 안 함).
    st.html("""<script>
(function () {
  const KEY = '__pickJump_' + Math.round(performance.timeOrigin);
  if (window[KEY]) return;
  window[KEY] = true;
  if (location.hash !== '#pick-cand') return;
  let stop = false, raf = 0;
  const cancel = () => { stop = true; obs.disconnect(); };
  ['wheel', 'touchstart', 'keydown', 'mousedown'].forEach((ev) => window.addEventListener(ev, cancel, { once: true, passive: true }));
  const idle = () => !document.querySelector('[data-testid="stStatusWidget"]');
  const go = () => {
    raf = 0;
    if (stop) return;
    const el = document.getElementById('pick-cand');
    if (!el) return;
    el.scrollIntoView({ block: 'start' });
    const table = el.closest('[class*="st-key-panel_cand"]');
    if (idle() && table && table.querySelector('.ct-root')) { settle++; if (settle > 2) cancel(); } else { settle = 0; }
  };
  let settle = 0;
  const obs = new MutationObserver(() => { if (!raf) raf = requestAnimationFrame(go); });
  obs.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['style', 'class'] });
  go();
})();
</script>""", unsafe_allow_javascript=True)

# ====================================================================== 2) 경험 조건 검색
else:
    # 2026-12-10 사용자 요청: 찾고 싶은 경험 = 왼쪽 '경험 조건'(무엇을 찾나) | 오른쪽 '보기 조건'(어떻게 거르나)을 구분선으로 나눈다.
    # '표시할 상위 인원'은 결과를 보는 방법이라 검색 결과 패널 오른쪽 위로 옮겼다.
    with st.container(key="panel_search", border=True):
        C.panel_title("찾고 싶은 경험", right="선택한 조건만 적용 · ‘(조건 없음)’은 적용하지 않음")
        left, right = st.columns([2.05, 1.15], gap="medium")      # 2026-12-10 사용자 요청: 보기 조건을 줄이고 경험 조건을 넓게(예전 1.7:1.3)
        with left:
            st.markdown('<div class="sec">경험 조건 <span>한 프로젝트에서 함께 일치했는지 봅니다</span></div>', unsafe_allow_html=True)
            # 첫 값(2026-12-14 사용자 요청): 네 조건 조합 중 경험 인원이 가장 많은 조합(예전: 오일·가스 · Najd Energy · 사우디 · 공사-배관, 8명)
            d_prod, d_client, d_region, d_job = top_combo(AS_OF)
            a = st.columns(2)
            s_product = a[0].selectbox("상품(분야)", [NONE] + PRODUCTS, index=idx([NONE] + PRODUCTS, d_prod))
            s_client = a[1].selectbox("발주처", [NONE] + CLIENTS, index=idx([NONE] + CLIENTS, d_client))
            a2 = st.columns(2)
            s_region = a2[0].selectbox("지역", [NONE] + REGIONS, index=idx([NONE] + REGIONS, d_region),
                                       format_func=lambda r: r if r == NONE else C.region_label(r))
            s_job = a2[1].selectbox("공종(직무)", [NONE] + C.JOB_ORDER, index=idx([NONE] + C.JOB_ORDER, d_job))
        with right.container(key="srch_opts"):
            st.markdown('<div class="sec">보기 조건</div>', unsafe_allow_html=True)
            b = st.columns([1, 1.45], gap="small")    # 가용 조건 글자가 길어 칸을 조금 넓게
            strict_pick = b[0].radio("일치 기준", MATCH_OPTS, index=1,
                                     help="100% 일치만: 지정한 조건이 한 프로젝트에서 모두 일치한 경험이 있는 인력만. 일치도 높은 순: 1개 이상 일치하면 일치 개수 순으로 표시.")
            avail_pick = b[1].radio("가용 조건", ["가용 인력만", "가용 인력 + Demob 예정", "가용 무관"], index=2,
                                    help="가용 인력 = 현재 미배치. Demob 예정 = 6개월 안에 후속 배정 없이 Demob되는 인력.")
    conds = {"product": s_product, "client": s_client, "region": s_region, "job": s_job}
    conds = {k_: (None if v == NONE else v) for k_, v in conds.items()}
    if not any(conds.values()):
        C.empty("조건을 하나 이상 선택해 주세요.")
        st.stop()
    res = ov.search_experience(data, AS_OF, strict=(strict_pick == "100% 일치만"), **conds)
    res = res.merge(ps[["person_id", "job", "role", "status", "available_from", "long_flag", "key_roles", "cur_project"]], on="person_id", how="left")
    if avail_pick == "가용 인력만":
        res = res[res["status"] == ov.ST_IDLE]
    elif avail_pick == "가용 인력 + Demob 예정":
        res = res[res["status"].isin(ov.SUPPLY_STATUS)]
    n_idle, n_ret = int((res["status"] == ov.ST_IDLE).sum()), int((res["status"] == ov.ST_RET).sum())
    n_ret3 = int(((res["status"] == ov.ST_RET) & (res["available_from"] <= AS_OF + 3)).sum())
    n_busy = int((~res["status"].isin(ov.SUPPLY_STATUS)).sum())
    # 가용 시점별 인원은 예전에 결과 표 아래 한 줄에 따로 있었다 → 지표 카드 보조 줄로 합쳤다
    # 카드가 넓어 왼쪽 정렬이면 오른쪽이 비어 보여 가운데 정렬(2026-12-10 사용자 요청, CSS .st-key-srch_kpis)
    k1, k2, k3, k4 = st.container(key="srch_kpis").columns(4)
    k1.markdown(C.kpi("검색 결과", f"{len(res):,}", "명", sub=f"그중 투입 중 {n_busy}명"), unsafe_allow_html=True)
    k2.markdown(C.kpi("가용 인력", n_idle, "명", tone="warn" if n_idle == 0 else "", flag="없음", sub="현재 미배치"), unsafe_allow_html=True)
    k3.markdown(C.kpi("6개월 내 Demob 예정", n_ret, "명", sub=f"3개월 내 {n_ret3}명 · 4~6개월 {n_ret - n_ret3}명"), unsafe_allow_html=True)
    k4.markdown(C.kpi("관련 프로젝트", int(res["evidence_project"].nunique()) if len(res) else 0, "건", sub="대표 근거 기준"), unsafe_allow_html=True)

    ALL_CONDS = (("product", "상품"), ("client", "발주처"), ("region", "지역"), ("job", "공종"))
    sel_conds = [(c_, lab_) for c_, lab_ in ALL_CONDS if conds[c_]]
    # 일치 조건: 머리글에 조건 이름을 한 번만 쓰고 칸에는 기호만(2026-12-10 사용자 요청. 예전에는 행마다 '● 상품 ● 발주처…' 칩을 되풀이했다).
    # 2026-12-13 사용자 요청: 4칸(상품·발주처·지역·공종)은 조건을 빼도 그대로 두고, 고른 조건 ● / 고르지 않은 조건 ○.
    # '일치도 높은 순'에서 고른 조건과 맞지 않는 칸은 ✕(사용자 선택).
    SEARCH_COLS = ([{"k": "id", "label": "이름 · 사번", "type": "id"}, {"k": "job", "label": "직무"}, {"k": "role", "label": "직책"}]
                   + [{"k": f"m_{c_}", "label": lab_, "type": "dot", "group": "일치 조건"} for c_, lab_ in ALL_CONDS]
                   + [{"k": "nm", "label": "일치도", "type": "center"},
                      {"k": "np", "label": "일치 프로젝트", "type": "num"}, {"k": "ev_project", "label": "대표 근거", "type": "proj"},
                      {"k": "last", "label": "마지막 경험", "type": "muted"}, {"k": "status", "label": "상태", "type": "avail", "tone": "status_tone"},
                      {"k": "avail_from", "label": "가용 시점"}, {"k": "long", "label": "장기", "type": "flag", "tag": "long", "text": "장기"}])
    with st.container(key="panel_res", border=True):
        # 제목 줄 오른쪽에 '상위 N명 표시'(2026-12-10 사용자 요청; 신규 프로젝트 추천의 표시 인원 선택과 같은 모양)
        with st.container(key="res_head"):
            h = st.columns([5, 1.25], vertical_alignment="center")
            with h[0]:
                C.panel_title("검색 결과", right="행에 마우스를 올리면 후보 상세")
            top_n = int(h[1].selectbox("표시할 상위 인원", [20, 50, 100, 200, 500], index=2, key="search_topn",
                                       format_func=lambda n: f"상위 {n}명 표시", label_visibility="collapsed"))
        if res.empty:
            C.empty("조건에 맞는 인력이 없습니다. 조건을 줄이거나 ‘일치도 높은 순’으로 바꿔 보세요.")
        else:
            top = res.head(top_n)
            det = detail_map(top["person_id"].tolist(), conds)
            rows = []
            for r in top.to_dict("records"):
                d = dict(det[r["person_id"]])
                nm = f"{int(r['n_match'])}/{int(r['n_conditions'])}"
                ev = "" if pd.isna(r["evidence_project"]) else str(names.get(r["evidence_project"], r["evidence_project"]))
                last = rc.month_label(r["last_end"])
                d.update({f"m_{c_}": bool(r[f"m_{c_}"]) if conds[c_] else None for c_, _ in ALL_CONDS})   # None = 조건으로 고르지 않음(○)
                d.update({"nm": nm, "np": int(r["n_projects"]),
                          "ev_project": ev, "last": last, "avail_note": f"현재 {_s(r['cur_project'])}" if _s(r["cur_project"]) else "현재 미배치",
                          "ev_title": f"대표 근거 · 일치 {nm}", "ev_sub": f"마지막 경험 {last} · 일치 프로젝트 {int(r['n_projects'])}건"})
                rows.append(d)
            CT.candidate_table(rows, SEARCH_COLS, "search_table", n_cond=len(sel_conds), height=min(38 * len(rows) + 72, 560),   # 머리글 두 줄
                               foot="관련 경험의 ● 일치 · ✕ 불일치 = 고른 검색 조건(" + "·".join(lab_ for _, lab_ in sel_conds) + f")과 비교. 사진은 가상 일러스트. 기준월 {rc.month_label(AS_OF)}.")
            st.caption(f"일치 조건: ● 일치 · ✕ 불일치 · ○ 검색 조건으로 고르지 않음. {len(rows)}명 표시 / 검색 {len(res):,}명. "
                       "정렬: 일치도 → 마지막 경험이 최근인 순. 순위는 능력 서열이 아닙니다.")
