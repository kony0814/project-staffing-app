"""인력 수급·채용 검토: 소요(진행 미충원 + 예정 요청)와 가용(가용 인력 + 6개월 내 후속 미배정 Demob)을 비교하고,
부족분에 대해 경력 채용 검토 요청서를 만든다. 수요 예측·채용 계획은 하지 않는다.

2026-12-09 UX 검토:
- 직무표의 '판정'(이 화면의 결론)을 색 배지로, 과부족 음수는 빨간 글자로(글자와 함께라 색만으로 알리지 않음). 표 높이는 행 수에 맞춤.
- 경영진 요약은 옆 카드 숫자를 되풀이하지 않고 직무 이름·부족 추이·핵심직책 충당 여부를 적는다.
- 주 동작 버튼(요청 목록에 담기, CSV 내려받기)을 강조색으로. 화면에 없는 '육성 검토' 안내 문구 삭제.
"""
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ui import common as C  # noqa: E402
from ui.common import AS_OF, ov, rc  # noqa: E402

C.inject_css()
data, pos_all = C.load_ops()
# 이 화면은 6개월 비교다: 6개월 뒤(2027 하반기) 착수하는 예정 프로젝트의 요청·핵심직책 공석은 넣지 않는다(2026-12-10, 예정 8건 중 2건)
pos = pos_all[pos_all["need_month"] <= AS_OF + C.HORIZON]
later = pos_all[pos_all["need_month"] > AS_OF + C.HORIZON]
names = C.project_names()
ps = C.get_status(AS_OF, int(st.session_state.get("_long", ov.LONG_RUN_MONTHS)))
k = ov.kpis(ps)

if "hire_requests" not in st.session_state:
    st.session_state["hire_requests"] = {}
reqs: dict = st.session_state["hire_requests"]

C.header("인력 수급·채용 검토", [f"기준월 {rc.month_label(AS_OF)}", "본부 인사담당자 · 경영진"], section="수급·채용",
         desc="6개월 내 소요와 가용 인력을 직무별로 비교하고, 부족한 직무의 경력 채용 검토 요청서 초안을 만듭니다.")
C.note('<b>사용자</b> 본부 인사담당자(요청 작성) · 본부 경영진(수급 현황 확인)<span class="sep">|</span>'
       '<b>소요</b> 진행 프로젝트 미충원 포지션 + 예정 프로젝트 요청 인원(예측이 아니라 이미 정해진 요청의 합)<span class="sep">|</span>'
       '<b>가용</b> 현재 가용 인력 + 6개월 내 Demob 예정(후속 미배정)<span class="sep">|</span>채용 소요기간·비용은 반영하지 않음'
       + (f'<span class="sep">|</span>6개월 뒤 착수 예정 {later["project_id"].nunique()}건(요청 {int(later["headcount"].sum())}명)은 제외'
          if len(later) else ""))

# ---------------------------------------------------------------- 판정 조건(왼쪽 메뉴 아래)
with C.side_panel("판정 보기", "verdict"):
    tab = st.radio("판정", ["전체", "경력 채용 검토", "내부 재배치", "자체 충원"])
with C.side_panel("판정 기준", "rule"):
    hire_at = st.number_input("경력 채용 검토 기준: 부족 인원 이상", 1, 200, C.HIRE_AT)
    rotate_at = st.number_input("내부 재배치 기준: 부족 인원 이상", 1, int(hire_at), min(C.ROTATE_AT, int(hire_at)))

gap = ov.job_gap(data, pos, AS_OF, hire_at=int(hire_at), rotate_at=int(rotate_at), ps=ps)
series = ov.horizon_series(data, pos, AS_OF, ps=ps)
demand, supply = int(gap["demand"].sum()), int(gap["supply"].sum())
short = int(gap["shortage"].sum())
hire_jobs = gap[gap["verdict"] == "경력 채용 검토"]
# 부족 = 직무별 부족(소요 - 가용, 0 미만은 0)의 합. 한 직무의 여유(예: 공사 총괄)는 다른 직무의 부족을 메우지 않으므로
# '전체 소요 - 전체 가용'과 다를 수 있다. 여유 직무는 요약에 따로 적는다.
first_short = series[series["shortage"] > 0].iloc[0] if (series["shortage"] > 0).any() else None
top = gap.iloc[0]
surplus = gap[gap["gap"] > 0]
grp_gap = gap.assign(group=gap["job"].map(C.GROUP_OF_JOB)).groupby("group")[["demand", "supply", "shortage"]].sum()
kr = ov.key_role_status(data, pos, AS_OF, ps=ps)
kr_short = kr[kr["available"] < kr["vacancies"]]
n_key_vac = int(pos[pos["role"] != "일반"]["headcount"].sum())
s_at = {int(r.offset): int(r.shortage) for r in series.itertuples()}

summary = ["부족 직군 · " + " · ".join(f"{g} {int(r.shortage)}명" for g, r in grp_gap.iterrows() if r.shortage),
           (f"경력 채용 검토 직무 · " + " · ".join(f"{r.job} {int(r.shortage)}" for r in hire_jobs.itertuples())) if len(hire_jobs)
           else "경력 채용 검토 직무 없음",
           f"부족 추이 · 즉시 {s_at.get(0, 0)}명 → 3개월 내 {s_at.get(3, 0)}명 → 6개월 내 {s_at.get(6, 0)}명",
           (f"예정 핵심직책 공석 {n_key_vac}개 · 직책마다 가용 이력 보유자가 공석보다 많음" if kr_short.empty
            else f"예정 핵심직책 공석 {n_key_vac}개 · 가용 부족 직책: " + ", ".join(kr_short["role"]))]
if len(surplus):
    summary.append("여유 직무 · " + " · ".join(f"{r.job} +{int(r.gap)}" for r in surplus.itertuples()) + " (다른 직무 부족에 쓸 수 없음)")

C.overview(
    C.hero("6개월 내 부족 인원", short, "명", sub=f"직무별 부족 합계 · 소요 {demand}명, 가용 {supply}명", flag="부족" if short else "",
           meter=(supply / demand) if demand else None, meter_labels=(f"가용 {supply}명", f"소요 {demand}명")),
    [C.kpi("6개월 내 총 소요", demand, "명", sub=f"진행 미충원 {int(gap['demand_prog'].sum())} + 예정 {int(gap['demand_plan'].sum())}"),
     C.kpi("가용 인력", k["idle"], "명", sub="현재 미배치"),
     C.kpi("6개월 내 Demob 예정", k["return"], "명", sub="후속 미배정"),
     C.kpi("경력 채용 검토 직무", len(hire_jobs), "개", sub=f"부족 {int(hire_jobs['shortage'].sum())}명 · 기준 {int(hire_at)}명 이상"),
     C.kpi("가장 부족한 직무", top["job"], "", sub=f"부족 {int(top['shortage'])}명 · 소요 {int(top['demand'])} · 가용 {int(top['supply'])}",
           tone="warn", flag="부족"),
     C.kpi("부족이 처음 생기는 시점", "즉시" if first_short is not None and first_short["offset"] == 0 else
           (C.month_label(first_short["month"]) if first_short is not None else "없음"),
           sub=f"즉시 소요 {int(series.iloc[0]['demand'])} · 가용 {int(series.iloc[0]['supply'])}")],
    "경영진 요약", summary)

# ---------------------------------------------------------------- 직무별 수급(통합 표) | 시점별 · 요청서 · 요청 목록
# 2026-12-11 사용자 결정('통합 직무 수급표'): 예전 시점별·직군별·부족 직무 소요 구성 패널 3개와 직무별 소요–가용 표가 같은 숫자
# (부족·가용·소요·판정)를 되풀이해 표 하나로 합쳤다. 직군별 → 직군 묶음과 소계 줄, 부족 직무 소요 구성 → 소요처 칸(진행 미충원 + 예정 프로젝트),
# 직무표의 가용 인력·Demob → 가용 칸 아래 작은 글자. 시점별 그래프는 오른쪽 위에 남긴다(시간 축은 표에 없다).
def job_sources(job: str) -> dict:
    """직무의 6개월 소요가 어디서 나오는지: 진행 미충원(즉시) 인원·프로젝트 수, 예정 요청 인원과 요청이 큰 예정 프로젝트(인원 많은 순)."""
    pj = pos[pos["job"] == job]
    pr = pj[pj["kind"] == "진행 미충원"]
    pl_ = (pj[pj["kind"] == "예정 요청"].groupby("project_id").agg(n=("headcount", "sum"), m=("need_month", "min")).reset_index()
           .sort_values(["n", "m", "project_id"], ascending=[False, True, True]))
    top2 = [f"{names.get(p, p)} {int(n)}명({C.month_label(m)})" for p, n, m in zip(pl_["project_id"][:2], pl_["n"][:2], pl_["m"][:2])]
    rest = pl_.iloc[2:]
    if len(rest):
        top2.append(f"외 {len(rest)}건 {int(rest['n'].sum())}명")
    return dict(prog=int(pr["headcount"].sum()), prog_n=int(pr["project_id"].nunique()), plan=int(pl_["n"].sum()), plan_top=" · ".join(top2))


def source_text(job: str) -> str:
    """요청서 근거·CSV에 넣는 소요처 글."""
    s_ = job_sources(job)
    parts = ([f"진행 미충원 {s_['prog']}명({s_['prog_n']}건)"] if s_["prog"] else []) + ([s_["plan_top"]] if s_["plan"] else [])
    return " · ".join(parts)


# 소요처 칸: 진행 미충원 + 6개월 안 착수 예정 프로젝트(착수 빠른 순). 프로젝트 이름은 머리글에 한 번(이름 + 착수월, 전체 이름은 도움말)
# 2026-12-14 사용자 요청: 예정 프로젝트가 늘면 칸에 다 넣을 수 없으니 '착수가 가장 가까운 대표 3건'만 칸으로 두고 나머지는 '그 외 N건' 한 칸에
# 합친다(칸 수 고정 → 칸 폭이 넓어짐). 같은 착수월이면 요청 인원이 많은 프로젝트가 먼저.
TOP_PL = 3
PL = (pos[pos["kind"] == "예정 요청"].groupby("project_id").agg(m=("need_month", "min"), n=("headcount", "sum")).reset_index()
      .sort_values(["m", "n", "project_id"], ascending=[True, False, True]))
PIDS = PL["project_id"].tolist()[:TOP_PL]
REST = PL.iloc[TOP_PL:]
CELL = pos[pos["kind"] == "예정 요청"].groupby(["job", "project_id"])["headcount"].sum()
PROG = pos[pos["kind"] == "진행 미충원"].groupby("job")["headcount"].sum()
NSRC = 1 + len(PIDS) + (1 if len(REST) else 0)                       # 진행 미충원 + 대표 프로젝트 + 그 외


def yymm(m) -> str:
    """착수월을 짧게: 2027-01 → '27.01'(2026-12-14 사용자 요청)."""
    return C.short_month(m)       # 그래프 축·간트와 같은 짧은 월 표기(2026-12-14 디자인 점검에서 공용 함수로)


def short_names(pids: list[str]) -> dict:
    """머리글용 짧은 이름 = 현장명(이름의 첫 단어: 'Yanbu Ammonia-Urea Plant' → 'Yanbu', '오창 전자부품 신공장' → '오창').
    대표 프로젝트끼리 현장명이 겹치면 두 번째 단어까지 쓴다. 전체 이름은 머리글 도움말."""
    full = {p: str(names.get(p, p)).split() for p in pids}
    first = [w[0] for w in full.values()]
    return {p: (" ".join(w[:2]) if first.count(w[0]) > 1 else w[0]) for p, w in full.items()}


SHORT = short_names(PIDS)


def src_vals(job: str) -> list[int]:
    vals = [int(PROG.get(job, 0))] + [int(CELL.get((job, p), 0)) for p in PIDS]
    if len(REST):
        vals.append(int(sum(CELL.get((job, p), 0) for p in REST["project_id"])))
    return vals


VMAX = max([max(src_vals(j)) for j in gap["job"]] or [1]) or 1


def supply_table(view: pd.DataFrame) -> str:
    """직군 묶음(왼쪽 띠, 소계 줄 포함) × 판정·부족·가용·소요·소요처 표(HTML)."""
    esc = C.esc

    def heat(v: int) -> str:                                             # 인원이 많을수록 진한 파랑 바탕
        return f' style="background:rgba(37,99,235,{0.06 + 0.30 * v / VMAX:.2f})"' if v else ""

    # 칸 폭(2026-12-14 사용자 지적 '직군·직무·부족·가용·소요 칸이 너무 좁다'): 칸마다 표 폭의 몫(%)을 정해 숫자 칸도 넉넉하게.
    # 예전에는 예정 프로젝트 칸(이름이 긴 머리글)이 남는 폭을 거의 다 가져갔다. 합 = 100%(직군 7·직무 7·판정 15·부족·가용·소요 8·소요처 5칸 9.4)
    # 같은 날 사용자 요청 '그 외 칸 착수 일자 삭제, 칸 넓이 맞춤' → 이어서 '부족부터 그 외 3건까지 넓이를 같게':
    # 숫자 8칸(부족·가용·소요·진행 미충원·대표 3건·그 외)은 같은 몫(EQ_W %)이고 표는 table-layout:fixed라 글자 길이와 상관없이 정확히 같은 폭.
    # 좁은 화면(1366px 등, 컨테이너 1100px 이하)은 CSS가 직군·직무 5%·판정 16%·8칸 9.25%로 바꾼다(ui/common.py .stab).
    EQ_W = 8.875                                                         # (100 − 직군 7 − 직무 7 − 판정 15) ÷ 8
    heads = [("직군", "", 7, "c-g"), ("직무", "", 7, "c-j"), ("판정", "", 15, "c-v"),
             ("부족", "부족 = 소요 − 가용 (0 미만은 0). '+N' = 여유(가용이 소요보다 많음, 다른 직무 부족을 메우지 않음)", EQ_W, "eq"),
             ("가용", "가용 = 가용 인력(현재 미배치) + 6개월 내 Demob 예정(후속 미배정). 아래 작은 글자 = 가용 인력 + Demob 예정", EQ_W, "eq"),
             ("소요", "소요 = 진행 미충원 + 예정 요청 (오른쪽 칸들의 합)", EQ_W, "eq"),
             ("진행​미충원", "진행 프로젝트의 미충원(즉시 필요)", EQ_W, "eq src")]

    def _th(h: str, t: str, w: float, cls: str) -> str:
        tip = f' title="{esc(t)}"' if t else ""
        # '진행 / 미충원'은 옆 프로젝트 칸(이름 + 착수 두 줄)과 같게 두 줄로 고정
        inner = "<br>".join(f'<span class="nw">{esc(x)}</span>' for x in h.split("​"))
        return f'<th class="{cls}" style="width:{w}%"{tip}>{inner}</th>'

    def _pth(name: str, sub: str, tip: str) -> str:
        """예정 프로젝트 머리글: 짧은 이름(현장명) + 아래 작은 글자(착수 '27.01'). 전체 이름·착수월·요청 인원은 도움말.
        sub가 비면(그 외 N건) 빈 줄을 둬서 이름이 다른 칸 이름과 같은 줄에 온다."""
        small = f"<small>{esc(sub)}</small>" if sub else '<small class="blank" aria-hidden="true">&nbsp;</small>'
        return f'<th class="eq src pj" style="width:{EQ_W}%" title="{esc(tip)}"><span class="pn">{esc(name)}</span>{small}</th>'

    th = "".join(_th(h, t, w, c) for h, t, w, c in heads)
    th += "".join(_pth(SHORT[p], f"{yymm(m)} 착수", f"{names.get(p, p)} · 착수 {C.month_label(m)} · 예정 요청 {int(n)}명")
                  for p, m, n in zip(PL["project_id"][:TOP_PL], PL["m"][:TOP_PL], PL["n"][:TOP_PL]))
    if len(REST):
        # 착수 일자는 적지 않는다(2026-12-14 사용자 요청; 예전 '27.04~ 착수'). 프로젝트별 이름·착수월·인원은 도움말
        th += _pth(f"그 외 {len(REST)}건", "",
                   f"그 외 예정 프로젝트 {len(REST)}건(착수 빠른 순): "
                   + " · ".join(f"{names.get(p, p)}({C.month_label(m)}) {int(n)}명" for p, m, n in zip(REST["project_id"], REST["m"], REST["n"])))

    def nums(vals: list[int], heat_on: bool) -> str:
        return "".join(f'<td class="n"{heat(v) if heat_on else ""}>{v or ""}</td>' for v in vals)

    def net_note(d_: dict, full: bool = False) -> str:
        """소계·합계의 부족(직무별 부족 합)이 '소요 − 가용'과 다르면 그 차이(여유 직무)를 판정 칸에 작게 적는다(2026-12-11 사용자 질문:
        '공사 소요 200, 가용 117인데 부족 90?' → 공사 총괄 여유 7은 공종 부족을 메우지 않는다는 규칙 유지, 계산이 보이게)."""
        net, extra = d_["dem"] - d_["sup"], d_["short"] - (d_["dem"] - d_["sup"])
        if extra <= 0:
            return ""
        who = " · ".join(f"{(j if full else ('총괄' if j.endswith('총괄') else j.split('-')[-1]))} +{v}" for j, v in d_["plus"])   # 합계 줄은 직무 전체 이름
        # 좁은 판정 칸에서는 '여유 7 별도' / '(총괄 +7)' 자리에서만 줄이 접힌다(괄호 안이 갈라지지 않게)
        return (f'<small class="netn"><span class="nw">순부족 {net}</span><br><span class="nw">여유 {extra} 별도</span>'
                f'<span class="nw">({esc(who)})</span></small>')

    body, tot = "", dict(short=0, sup=0, dem=0, src=[0] * NSRC, plus=[])
    for grp, gg in view.assign(_g=view["job"].map(lambda j: C.GROUP_OF_JOB.get(j, j))).groupby("_g", sort=False):
        span = len(gg) + (1 if len(gg) > 1 else 0)
        sub = dict(short=0, sup=0, dem=0, src=[0] * NSRC, plus=[])
        for i, r in enumerate(gg.itertuples()):
            trade = "" if r.job == "사업" else ("총괄" if r.job.endswith("총괄") else r.job.split("-", 1)[1])
            vals = src_vals(r.job)
            short_cell = (f"<b>{int(r.shortage)}</b>" if r.shortage > 0 else
                          (f'<span class="spl" title="여유: 다른 직무 부족을 메우지 않음">+{int(r.gap)}</span>' if r.gap > 0 else "0"))
            pill = f'<span class="pl" style="{C.VERDICT_CSS.get(r.verdict, "")}">{esc(r.verdict)}</span>'
            body += (f'<tr data-job="{esc(r.job)}">' + (f'<td class="band" rowspan="{span}">{esc(grp)}</td>' if i == 0 else "")
                     + f'<td class="nw jn">{esc(trade)}{"<small class=rq>담김</small>" if r.job in reqs else ""}</td><td class="nw">{pill}</td>'
                     + f'<td class="n">{short_cell}</td><td class="n av">{int(r.supply)}<small>{int(r.idle)}+{int(r.ret)}</small></td>'
                     + f'<td class="n">{int(r.demand)}</td>' + nums(vals, True) + "</tr>")
            for d_ in (sub, tot):
                d_["short"] += int(r.shortage); d_["sup"] += int(r.supply); d_["dem"] += int(r.demand)
                d_["src"] = [a + b for a, b in zip(d_["src"], vals)]
                if r.gap > 0:
                    d_["plus"].append((r.job, int(r.gap)))
        if len(gg) > 1:
            body += (f'<tr class="subt"><td class="nw">소계</td><td>{net_note(sub)}</td><td class="n">{sub["short"]}</td><td class="n">{sub["sup"]}</td>'
                     f'<td class="n">{sub["dem"]}</td>' + nums(sub["src"], False) + "</tr>")
    body += (f'<tr class="tot"><td colspan="2">합계</td><td>{net_note(tot, full=True)}</td><td class="n">{tot["short"]}</td><td class="n">{tot["sup"]}</td>'
             f'<td class="n">{tot["dem"]}</td>' + nums(tot["src"], False) + "</tr>")
    return f'<div class="xtab"><div class="mtw"><table class="mt big stab"><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div></div>'


# 오른쪽 패널(시점별·요청서·요청 목록) 폭을 위 '경영진 요약' 상자 폭에 맞춘다(2026-12-14 사용자 제안). 개요 줄과 같은 격자를
# CSS로 입힌다(C.CSS '.st-key-sup_row'): 넓은 화면에서 왼쪽 표 = 핵심 숫자+지표 카드 폭, 오른쪽 = 경영진 요약 폭. 개요 줄이 두 줄로
# 바뀌는 폭(1100px 이하, 요약 상자가 아래 전체 폭)에서는 아래 2:1 열 그대로.
left, right = st.container(key="sup_row").columns([2, 1])
with left.container(key="panel_jobs", border=True):
    C.panel_title("직무별 수급 — 부족은 얼마이고, 소요는 어느 프로젝트에서 나오나", right=f"판정 보기: {tab} · 6개월")
    view = C.sort_jobs(gap if tab == "전체" else gap[gap["verdict"] == tab])
    if view.empty:
        C.empty(f"‘{tab}’ 판정인 직무가 없습니다.")
    else:
        st.markdown(supply_table(view), unsafe_allow_html=True)
    st.caption(f"부족 = 소요 − 가용. 가용 = 가용 인력 + 6개월 내 Demob 예정(작은 글자), 소요 = 진행 미충원 + 예정 요청(오른쪽 칸의 합, 진할수록 많음). "
               f"판정: 부족 {int(hire_at)}명 이상 = 경력 채용 검토, {int(rotate_at)}~{int(hire_at) - 1}명 = 내부 재배치, 그 미만 = 자체 충원. "
               "소계·합계의 부족은 직무별 부족의 합입니다. 여유 직무(예: 공사 총괄)는 다른 직무 부족을 메우지 않아, 그만큼 ‘소요 − 가용’(순부족)보다 큽니다. "
               "머리글에 마우스를 올리면 설명·전체 이름이 나옵니다.")

with right:
    with st.container(key="panel_time", border=True):
        C.panel_title("시점별 소요 대비 가용 (누적)")
        st.markdown(C.legend([("#1d4f9a", "소요"), ("#6fa3e6", "가용")], tail="빨간 숫자 = 직무별 부족 합계"), unsafe_allow_html=True)
        mx = max(1, series["demand"].max())
        # 막대는 한 기준선(아래 선)에 맞춘다(2026-12-11 사용자 지적: 막대 아래 글자 줄 수에 따라 막대 위치가 달라 그래프가 튀었다).
        bars, labs = "", ""
        for off, lab in ((0, "즉시"), (3, "3개월 내"), (6, "6개월 내")):
            r = series[series["offset"] == off].iloc[0]
            bars += ('<div class="tb">' + "".join(
                f'<div class="tbar"><b>{int(v)}</b><i style="height:{v / mx * 130:.0f}px;background:{c}"></i></div>'
                for v, c in ((r.demand, "#1d4f9a"), (r.supply, "#6fa3e6"))) + "</div>")
            labs += f'<div class="tl"><b>{lab}</b><span>부족 {int(r.shortage)}</span></div>'
        st.markdown(f'<div class="tchart">{bars}{labs}</div>', unsafe_allow_html=True)

    with st.container(key="panel_form", border=True):
        C.panel_title("경력 채용 검토 요청서 (초안)")
        job_opts = C.sort_jobs(gap)["job"].tolist()                 # 직무표와 같은 순서, 처음 선택은 부족 인원이 가장 많은 직무
        job = st.selectbox("직무", job_opts, index=job_opts.index(top["job"]),
                           help="직무별 수급 표와 같은 순서(사업 → 공사 → 설계)입니다. 처음에는 부족 인원이 가장 많은 직무가 선택돼 있습니다.")
        r = gap[gap["job"] == job].iloc[0]
        f1, f2 = st.columns(2)
        qty = f1.number_input("요청 인원 (수정 가능)", 0, 500, int(r["shortage"]), key=f"qty_{job}")
        prio = f2.selectbox("우선순위", ["높음", "보통", "낮음"], index=0 if r["verdict"] == "경력 채용 검토" else 1, key=f"prio_{job}")
        need_lab = "-" if pd.isna(r["first_need"]) else ("즉시" if r["first_need"] <= AS_OF else C.month_label(r["first_need"]))
        basis = (f"소요 {int(r['demand'])}명(진행 미충원 {int(r['demand_prog'])} + 예정 {int(r['demand_plan'])}) − "
                 f"가용 {int(r['supply'])}명(가용 인력 {int(r['idle'])} + Demob 예정 {int(r['ret'])}) = 부족 {int(r['shortage'])}명"
                 + (f" / 소요처: {source_text(job)}" if source_text(job) else ""))
        st.markdown(f'<div style="font-size:.8rem;line-height:1.7;color:#44546f"><b>필요 시점</b> {need_lab} · <b>판정</b> {r["verdict"]}<br><b>근거</b> {basis}</div>',
                    unsafe_allow_html=True)
        note = st.text_area("의견 (본부 인사담당자)", key=f"note_{job}", height=70)
        # 버튼은 세로로 한 줄씩(가로 두 칸이면 긴 문구가 잘린다). 한 건 담기가 주 동작.
        if st.button("요청 목록에 담기", key="add_one", width="stretch", type="primary", icon=":material/playlist_add:"):
            reqs[job] = dict(직무=job, 요청인원=int(qty), 필요시점=need_lab, 우선순위=prio, 판정=r["verdict"], 근거=basis, 의견=note)
            st.rerun()
        if st.button("경력 채용 검토 대상 모두 담기", key="add_all", width="stretch"):
            for rr in hire_jobs.itertuples():
                b = (f"소요 {rr.demand}명(진행 미충원 {rr.demand_prog} + 예정 {rr.demand_plan}) − 가용 {rr.supply}명"
                     f"(가용 인력 {rr.idle} + Demob 예정 {rr.ret}) = 부족 {int(rr.shortage)}명"
                     + (f" / 소요처: {source_text(rr.job)}" if source_text(rr.job) else ""))
                reqs[rr.job] = dict(직무=rr.job, 요청인원=int(rr.shortage), 필요시점="즉시" if (not pd.isna(rr.first_need) and rr.first_need <= AS_OF)
                                    else (C.month_label(rr.first_need) if not pd.isna(rr.first_need) else "-"),
                                    우선순위="높음", 판정=rr.verdict, 근거=b, 의견="")
            st.rerun()
        st.caption("요청서는 초안입니다. 승인·결재 절차는 이 시스템 범위 밖이며, 내려받아 기존 채용 절차에 전달합니다.")

    with st.container(key="panel_reqs", border=True):
        C.panel_title("경력 채용 검토 요청 목록 (작성 중)", right=f"{len(reqs)}건")
        if reqs:
            rq = C.sort_jobs(pd.DataFrame(list(reqs.values())), "직무")       # 담은 순서가 아니라 직무 순서
            st.markdown(C.mini_table(["직무", "요청 인원", "필요 시점", "우선순위", "판정"], rq[["직무", "요청인원", "필요시점", "우선순위", "판정"]].values.tolist(),
                                     left=(), num=(1,), nowrap=(0, 2, 3), pills={4: lambda v: C.VERDICT_CSS.get(v, "")}),
                        unsafe_allow_html=True)
            st.markdown(f"**합계 {int(rq['요청인원'].sum())}명 · {len(rq)}개 직무**")
            out = rq.assign(기준월=rc.month_label(AS_OF))[["기준월", "직무", "요청인원", "필요시점", "우선순위", "판정", "근거", "의견"]]
            st.download_button("요청서 CSV 내려받기", out.to_csv(index=False).encode("utf-8-sig"), file_name="경력채용검토요청_초안.csv",
                               type="primary", width="stretch", icon=":material/download:")
            d2, d3, d4 = st.columns([1.6, 1, 1], vertical_alignment="bottom")
            rm = d2.selectbox("삭제할 직무", list(reqs), label_visibility="collapsed")
            if d3.button("선택 삭제", key="rm_one", width="stretch"):
                reqs.pop(rm, None)
                st.rerun()
            if d4.button("모두 비우기", key="rm_all", width="stretch"):
                reqs.clear()
                st.rerun()
        else:
            C.empty("아직 담은 요청이 없습니다. 위에서 직무를 골라 ‘요청 목록에 담기’를 누르세요.")

# ---------------------------------------------------------------- 예정 프로젝트 핵심직책 공석
with st.container(key="panel_keyrole", border=True):
    C.panel_title("예정 프로젝트 핵심직책 공석과 후보", right=f"공석 {n_key_vac}개")
    krr = kr.set_index("role")
    kv = pos[pos["role"] != "일반"].copy()
    kv["프로젝트"] = kv["project_id"].map(names)
    kv["필요 시점"] = kv["need_month"].map(C.month_label)
    kv["이력 보유자"] = kv["role"].map(krr["holders"])
    kv["그중 가용(가용 인력+Demob 예정)"] = kv["role"].map(krr["available"])
    kvt = kv.sort_values(["need_month", "project_id", "role"])[["프로젝트", "role", "job", "필요 시점", "이력 보유자", "그중 가용(가용 인력+Demob 예정)"]]
    # 머리글까지 가운데 정렬되는 HTML 표. 프로젝트명만 왼쪽(길이가 제각각).
    # 2026-12-14 사용자 요청: 직책~그중 가용 5칸 같은 폭(예전엔 긴 머리글 칸만 넓었다). 머리글은 '(가용 인력+Demob 예정)' 앞에서 접는다
    st.markdown(C.mini_table(["프로젝트", "직책", "직무", "필요 시점", "이력 보유자", "그중 가용​(가용 인력​+Demob 예정)"],
                             [[p_, r_, j_, m_, int(h_), int(a_)] for p_, r_, j_, m_, h_, a_ in kvt.itertuples(index=False)],
                             num=(4, 5), nowrap=(1, 2, 3), big=True, widths=C.equal_widths(1, 5, 70)), unsafe_allow_html=True)
    st.caption("핵심직책(PM·공무팀장·공사팀장·EM)은 이력 보유자 중 가용 인원이 후보입니다. 후보 상세는 ‘인력 찾기 › 신규 프로젝트 추천’에서 "
               "해당 프로젝트를 고르면 공종별 후보 표로 확인할 수 있습니다.")
