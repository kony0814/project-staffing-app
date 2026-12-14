"""인력운영 화면용 집계 함수(현황판·수급 비교·장기 근무자).

recommender.py의 추천 로직과 분리해, 화면이 읽는 집계만 둔다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

LONG_RUN_MONTHS = 60     # 장기 근무자 기본 기준: 공백 없는 연속 투입 60개월(5년) 이상
GAP_TOL = 2              # 연속으로 보는 프로젝트 간 최대 공백(개월)

# 지역 구분과 순서(2026-12-10 사용자 요청): 국내는 권역, 해외는 국가. 화면 선택지는 국내 → 해외, 아래 순서로 보여 준다.
DOMESTIC_REGIONS = ["경인", "충청", "경남", "전남", "강원"]
OVERSEAS_REGIONS = ["사우디", "UAE", "오만", "베트남", "태국", "말레이시아", "인도네시아", "인도", "중국", "미국", "캐나다", "멕시코"]
REGION_ORDER = DOMESTIC_REGIONS + OVERSEAS_REGIONS


def region_area(region: str) -> str:
    """지역 → '국내' / '해외'."""
    return "국내" if region in DOMESTIC_REGIONS else "해외"


def sort_regions(regions) -> list[str]:
    """지역 목록을 국내(권역) → 해외(국가) 순서로. 목록에 없는 값은 맨 뒤(가나다순)."""
    rank = {r: i for i, r in enumerate(REGION_ORDER)}
    return sorted({r for r in regions if isinstance(r, str)}, key=lambda r: (rank.get(r, len(rank)), r))


def continuous_service(assignments: pd.DataFrame, as_of: int, gap_tol: int = GAP_TOL) -> pd.DataFrame:
    """기준월(as_of)에 투입 중인 인력의 연속 투입 개월과 현재 프로젝트 근무 개월.

    연속 투입: 직전 배정 종료월과 다음 배정 시작월의 공백이 gap_tol개월 이하이면 이어진 것으로 본다.
    기준월 이후에 시작하는 예정 배정은 세지 않는다. 투입 중이 아닌 인력은 결과에 없다.
    """
    a = assignments[assignments["start_month"] <= as_of].sort_values(["person_id", "start_month"])
    rows = []
    for pid, g in a.groupby("person_id", sort=False):
        s = g["start_month"].to_numpy()
        e = np.minimum(g["end_month"].to_numpy(), as_of)
        if e[-1] < as_of:                      # 기준월에 투입 중이 아님
            continue
        run_start, cur_start = s[-1], s[-1]
        for i in range(len(s) - 1, 0, -1):     # 뒤에서부터 공백이 작으면 이어 붙인다
            if s[i] - e[i - 1] - 1 <= gap_tol:
                run_start = s[i - 1]
            else:
                break
        rows.append((pid, as_of - run_start + 1, as_of - cur_start + 1))
    return pd.DataFrame(rows, columns=["person_id", "run_months", "current_months"])


def long_service(assignments: pd.DataFrame, as_of: int, threshold: int = LONG_RUN_MONTHS,
                 gap_tol: int = GAP_TOL) -> pd.DataFrame:
    """장기 근무자 표기. long_flag는 연속 투입이 threshold개월 이상이면 True."""
    t = continuous_service(assignments, as_of, gap_tol)
    t["long_flag"] = t["run_months"] >= threshold
    return t


# ================================================================ 인력 상태 · 수급 · 현황판 집계
HORIZON = 6
KEY_ROLES = ["PM", "공무팀장", "공사팀장", "EM"]
ST_IDLE, ST_RET, ST_BOOKED, ST_BUSY, ST_WAIT = "가용 인력", "Demob 예정", "후속 배정", "투입", "배정 예정"
SUPPLY_STATUS = (ST_IDLE, ST_RET)            # 가용 = 가용 인력(현재 미배치) + 후속 미배정 Demob 예정


def _names(data) -> dict:
    pr = data.projects
    col = "name" if "name" in pr.columns else "project_id"
    return pr.set_index("project_id")[col].to_dict()


def person_status(data, as_of: int, horizon: int = HORIZON, long_months: int = LONG_RUN_MONTHS) -> pd.DataFrame:
    """인력별 현재 상태. 가용 인력 / Demob 예정(후속 미배정) / 후속 배정 / 투입 / 배정 예정."""
    a = data.assignments
    names = _names(data)
    has_role = "role" in a.columns
    cur = (a[(a["start_month"] <= as_of) & (a["end_month"] >= as_of)].sort_values(["person_id", "start_month"])
           .groupby("person_id").tail(1).set_index("person_id"))
    fut = (a[a["start_month"] > as_of].sort_values(["person_id", "start_month"])
           .groupby("person_id").head(1).set_index("person_id"))
    past = a[a["start_month"] <= as_of]
    last = past.sort_values(["person_id", "end_month"]).groupby("person_id").tail(1).set_index("person_id")

    p = data.people[["person_id", "group", "job", "hire_month", "rating"]].copy()
    pid = p["person_id"]
    p["cur_project_id"] = pid.map(cur["project_id"])
    p["cur_project"] = p["cur_project_id"].map(names)
    p["cur_start"] = pid.map(cur["start_month"])
    p["cur_end"] = pid.map(cur["end_month"])
    p["next_start"] = pid.map(fut["start_month"])
    p["next_project"] = pid.map(fut["project_id"]).map(names)
    p["role"] = pid.map((cur if has_role else last)["role"]) if has_role else ""
    if has_role:
        p["role"] = p["role"].where(p["role"].notna(), pid.map(last["role"]))
    busy = p["cur_end"].notna()
    ending = busy & (p["cur_end"] <= as_of + horizon)
    booked = p["next_start"].notna()
    p["status"] = np.select(
        [~busy & ~booked, ~busy & booked, busy & ~ending, ending & booked, ending & ~booked],
        [ST_IDLE, ST_WAIT, ST_BUSY, ST_BOOKED, ST_RET], default=ST_BUSY)
    p["available_from"] = np.where(p["status"] == ST_IDLE, as_of, np.where(p["status"] == ST_RET, p["cur_end"] + 1, np.nan))
    p["n_projects"] = pid.map(past.groupby("person_id").size()).fillna(0).astype(int)
    keyh = (past[past["key_role"].notna()].groupby("person_id")["key_role"]
            .agg(lambda s: ",".join(sorted(set(s)))))
    p["key_roles"] = pid.map(keyh).fillna("")
    ls = long_service(a, as_of, long_months).set_index("person_id")
    p["run_months"] = pid.map(ls["run_months"])
    p["current_months"] = pid.map(ls["current_months"])
    p["long_flag"] = pid.map(ls["long_flag"]).fillna(False).astype(bool)
    return p


def kpis(ps: pd.DataFrame) -> dict:
    n = len(ps)
    idle = int((ps["status"] == ST_IDLE).sum())
    ret = int((ps["status"] == ST_RET).sum())
    return {"total": n, "busy": n - idle, "idle": idle, "return": ret, "utilization": (n - idle) / n if n else float("nan"),
            "booked": int((ps["status"] == ST_BOOKED).sum()), "long": int(ps["long_flag"].sum())}


def job_gap(data, positions: pd.DataFrame, as_of: int, horizon: int = HORIZON,
            hire_at: int = 12, rotate_at: int = 5, ps: pd.DataFrame | None = None) -> pd.DataFrame:
    """직무별 소요(진행 미충원 + 예정 요청) 대 가용(가용 인력 + 후속 미배정 Demob 예정) 비교와 판정."""
    ps = person_status(data, as_of, horizon) if ps is None else ps
    pos = positions[positions["need_month"] <= as_of + horizon]
    rows = []
    for j in sorted(ps["job"].unique()):
        pj = pos[pos["job"] == j]
        prog = int(pj.loc[pj["kind"] == "진행 미충원", "headcount"].sum())
        plan = int(pj.loc[pj["kind"] == "예정 요청", "headcount"].sum())
        sj = ps[ps["job"] == j]
        idle = int((sj["status"] == ST_IDLE).sum())
        ret = int((sj["status"] == ST_RET).sum())
        need = pj["need_month"].min() if len(pj) else np.nan
        rows.append(dict(job=j, headcount=len(sj), demand=prog + plan, demand_prog=prog, demand_plan=plan,
                         idle=idle, ret=ret, supply=idle + ret, first_need=need))
    df = pd.DataFrame(rows)
    df["gap"] = df["supply"] - df["demand"]
    df["shortage"] = (-df["gap"]).clip(lower=0)
    df["shortage_rate"] = np.where(df["demand"] > 0, df["shortage"] / df["demand"].where(df["demand"] > 0, 1), 0.0)
    df["verdict"] = np.select([df["shortage"] >= hire_at, df["shortage"] >= rotate_at],
                              ["경력 채용 검토", "내부 재배치"], default="자체 충원")
    return df.sort_values(["shortage", "job"], ascending=[False, True]).reset_index(drop=True)


def horizon_series(data, positions: pd.DataFrame, as_of: int, horizon: int = HORIZON,
                   ps: pd.DataFrame | None = None) -> pd.DataFrame:
    """월별 누적 소요와 누적 가용(0=기준월 ~ horizon). shortage = 그 시점의 직무별 부족(소요 - 가용, 0 미만은 0)의 합.
    한 직무의 여유(예: 공사 총괄)는 다른 직무의 부족을 메우지 않으므로 gap(전체 가용 - 전체 소요)과 다를 수 있다."""
    ps = person_status(data, as_of, horizon) if ps is None else ps
    idle_j = ps[ps["status"] == ST_IDLE].groupby("job").size()
    ret = ps.loc[ps["status"] == ST_RET, ["job", "cur_end"]]            # Demob 예정 인원의 현재 프로젝트 종료월
    rows = []
    for k in range(horizon + 1):
        m = as_of + k
        dem_j = positions[positions["need_month"] <= m].groupby("job")["headcount"].sum()
        # 0=즉시(이번 달 종료자는 다음 달부터라 제외), k개월=k개월 안에 종료되는 인원 포함
        sup_j = idle_j.add(ret[ret["cur_end"] <= m].groupby("job").size(), fill_value=0) if k else idle_j
        jobs = dem_j.index.union(sup_j.index)
        short = (dem_j.reindex(jobs, fill_value=0) - sup_j.reindex(jobs, fill_value=0)).clip(lower=0).sum()
        rows.append(dict(offset=k, month=m, demand=int(dem_j.sum()), supply=int(sup_j.sum()), shortage=int(short)))
    df = pd.DataFrame(rows)
    df["gap"] = df["supply"] - df["demand"]
    return df


def key_role_status(data, positions: pd.DataFrame, as_of: int, ps: pd.DataFrame | None = None) -> pd.DataFrame:
    """핵심직책별 이력 보유자, 현재 해당 직책 수행자, 가용 보유자, 예정 프로젝트 공석."""
    ps = person_status(data, as_of) if ps is None else ps
    a = data.assignments
    act = a[(a["start_month"] <= as_of) & (a["end_month"] >= as_of) & a["key_role"].notna()]
    rows = []
    for r in KEY_ROLES:
        holders = ps[ps["key_roles"].str.contains(r, regex=False)]
        rows.append(dict(role=r, holders=len(holders),
                         serving=int((act["key_role"] == r).sum()),
                         available=int(holders["status"].isin(SUPPLY_STATUS).sum()),
                         available_now=int((holders["status"] == ST_IDLE).sum()),
                         vacancies=int(positions.loc[positions["role"] == r, "headcount"].sum())))
    return pd.DataFrame(rows)


# ================================================================ 장기·핵심 인력 (2026-12-14 사용자 요청)
# 핵심 인력 = 핵심직책(PM·공무팀장·공사팀장·EM) 이력 보유자 + 승계 후보(사용자 선택). 장기 인력 = 연속 투입 LONG_RUN_MONTHS개월 이상(사용자 확정).
# 승계 후보(2026-12-14 사용자 요청으로 바꿈): 그 직책 수행자가 아닌 사람 중 '매년 검증을 통과한 후보', 승계 비율 = 현재 수행 인원의 100%,
# PM은 공무팀장 60% · 공사팀장 30% · EM 10% 출신. 가상 연간 검증 결과는 src/succession_pool.py → data_ops/succession_pool.csv.
SUCCESSION_SOURCES = {"PM": {"공무팀장": 0.6, "공사팀장": 0.3, "EM": 0.1},
                      "공무팀장": {"FCE": 1.0}, "공사팀장": {"SI": 1.0}, "EM": {"LE": 1.0}}


def succession_source_text(role: str) -> str:
    """'공무팀장 60% · 공사팀장 30% · EM 10%' 또는 'FCE'."""
    s = SUCCESSION_SOURCES[role]
    return " · ".join(f"{k} {v:.0%}" for k, v in s.items()) if len(s) > 1 else next(iter(s))
REST_NOREST, REST_GAP, REST_DEMOB, REST_STAY = "휴식 없이 다음 배정", "다음 배정 전 공백", "Demob 때 휴식 가능", "현장 계속(순환 검토)"
REST_ORDER = [REST_NOREST, REST_STAY, REST_DEMOB, REST_GAP]          # 검토 우선순위


def career_years(data, as_of: int) -> pd.Series:
    """경력(년) = 입사 후 기간 + 입사 전 경력. person_id 색인."""
    p = data.people.set_index("person_id")
    pre = p["pre_career_years"].fillna(0) if "pre_career_years" in p.columns else 0
    return (as_of - p["hire_month"]) / 12 + pre


def succession_candidates(pool: pd.DataFrame) -> pd.DataFrame:
    """승계 후보 = 연간 검증 통과자(data_ops/succession_pool.csv). 직책 순 → 출신 비율 큰 순(PM: 공무팀장 → 공사팀장 → EM) → 준비도
    (출신 직책 프로젝트 수 → 경력) 순. 열: target(핵심직책), feeder(출신 직책), person_id, n_feed, years, verified_year(처음 통과한 해)."""
    df = pool.copy()
    df["_o"] = df["target"].map({r: i for i, r in enumerate(KEY_ROLES)})
    df["_s"] = [-SUCCESSION_SOURCES[t].get(f, 0) for t, f in zip(df["target"], df["feeder"])]
    return (df.sort_values(["_o", "_s", "n_feed", "years", "person_id"], ascending=[True, True, False, False, True])
              .drop(columns=["_o", "_s"]).reset_index(drop=True))


def key_role_counts(data, as_of: int) -> pd.Series:
    """사람 × 핵심직책별 맡은 프로젝트 수((person_id, key_role) 색인)."""
    a = data.assignments
    a = a[(a["start_month"] <= as_of) & a["key_role"].notna()]
    return a.groupby(["person_id", "key_role"]).size()


def key_vacancy_plan(data, ps: pd.DataFrame, positions: pd.DataFrame, as_of: int, cands: pd.DataFrame) -> pd.DataFrame:
    """예정 핵심직책 공석 충당 초안(필요 시점 빠른 순으로 한 명씩, 한 사람은 한 공석에만).
    1순위: 그 직책 이력 보유자 중 가용(가용 인력·Demob 예정)이고 필요 시점까지 투입 가능한 사람(그 직책 횟수 → 경력 많은 순).
    2순위: 없으면 같은 조건의 승계 후보(육성 배치). 둘 다 없으면 '미충당'. 결정은 담당자가 한다(초안)."""
    P = ps.set_index("person_id")
    cnt = key_role_counts(data, as_of)
    yrs = career_years(data, as_of)
    vac = positions[positions["role"].isin(KEY_ROLES)].sort_values(["need_month", "project_id", "role"])
    vac = vac.loc[vac.index.repeat(vac["headcount"].astype(int))]
    sup = P[P["status"].isin(SUPPLY_STATUS)]
    used, rows = set(), []
    for v in vac.itertuples():
        ready = sup[(sup["available_from"] <= v.need_month) & ~sup.index.isin(used)]
        hold = ready[ready["key_roles"].str.contains(v.role, regex=False)]
        pick, kind = None, "미충당"
        if len(hold):
            order = sorted(hold.index, key=lambda p: (-cnt.get((p, v.role), 0), -yrs[p], p))
            pick, kind = order[0], "이력자"
        else:
            cs = cands[(cands["target"] == v.role) & cands["person_id"].isin(ready.index)]
            if len(cs):
                pick, kind = cs.iloc[0]["person_id"], "승계 후보"
        if pick is not None:
            used.add(pick)
        rows.append(dict(project_id=v.project_id, role=v.role, job=v.job, need_month=int(v.need_month), person_id=pick, kind=kind,
                         n_ready=len(hold)))
    return pd.DataFrame(rows, columns=["project_id", "role", "job", "need_month", "person_id", "kind", "n_ready"])


def rest_review(ps: pd.DataFrame, gap_tol: int = GAP_TOL) -> pd.DataFrame:
    """장기 연속 투입자(long_flag)의 휴식·순환 검토 신호. 번아웃 판정이 아니라 일정으로 본 검토 신호다.
    - 휴식 없이 다음 배정: 6개월 안 종료 후 gap_tol개월 안에 다음 프로젝트(연속 투입이 이어짐)
    - 다음 배정 전 공백: 6개월 안 종료 후 다음 프로젝트까지 공백이 있음
    - Demob 때 휴식 가능: 6개월 안 종료, 후속 미배정
    - 현장 계속(순환 검토): 현재 프로젝트가 6개월 넘게 이어짐"""
    lg = ps[ps["long_flag"]].copy()
    gap = lg["next_start"] - lg["cur_end"] - 1
    lg["signal"] = np.select([(lg["status"] == ST_BOOKED) & (gap <= gap_tol), lg["status"] == ST_BOOKED, lg["status"] == ST_RET],
                             [REST_NOREST, REST_GAP, REST_DEMOB], default=REST_STAY)
    lg["run_at_end"] = lg["run_months"] + (lg["cur_end"] - lg["cur_start"] - lg["current_months"] + 1)   # 현재 프로젝트 종료 때 연속 개월
    lg["_o"] = lg["signal"].map({s: i for i, s in enumerate(REST_ORDER)})
    return lg.sort_values(["_o", "run_months", "person_id"], ascending=[True, False, True]).drop(columns="_o").reset_index(drop=True)


def project_table(data, positions: pd.DataFrame, as_of: int) -> pd.DataFrame:
    """프로젝트 목록: 상태, 진행률, 현재 투입, 미충원."""
    pr = data.projects.copy()
    a = data.assignments
    act = a[(a["start_month"] <= as_of) & (a["end_month"] >= as_of)].groupby("project_id")["person_id"].nunique()
    vac = positions.groupby("project_id")["headcount"].sum()
    if "status" not in pr.columns:
        pr["status"] = np.where(pr["end_month"] < as_of, "종료", np.where(pr["start_month"] > as_of, "예정", "진행"))
    if "name" not in pr.columns:
        pr["name"] = pr["project_id"]
    pr["current_staff"] = pr["project_id"].map(act).fillna(0).astype(int)
    pr["vacancy"] = pr["project_id"].map(vac).fillna(0).astype(int)
    elapsed = (as_of - pr["start_month"] + 1) / pr["months"]
    pr["progress"] = np.where(pr["status"] == "종료", 1.0, np.where(pr["status"] == "예정", 0.0, elapsed.clip(0, 1)))
    return pr


def search_experience(data, as_of: int, product=None, client=None, region=None, job=None,
                      strict: bool = True) -> pd.DataFrame:
    """경험 조건 검색. 지정한 조건(상품·발주처·지역·공종) 중 한 프로젝트에서 일치한 개수로 평가한다.

    strict=True면 지정한 조건이 모두 일치한 이력이 있는 인력만(100% 일치), False면 1개 이상 일치한 인력을
    일치 개수 많은 순으로 돌려준다. 이력은 기준월까지 시작한 투입만 센다.
    """
    conds = [(c, v) for c, v in (("product", product), ("client", client), ("region", region), ("job", job)) if v]
    if not conds:
        raise ValueError("조건을 하나 이상 지정해야 한다")
    a = data.assignments[data.assignments["start_month"] <= as_of].copy()
    for c, v in conds:
        a[f"m_{c}"] = (a[c] == v).astype(int)
    a["n_match"] = a[[f"m_{c}" for c, _ in conds]].sum(axis=1)
    need = len(conds)
    a = a[a["n_match"] == need] if strict else a[a["n_match"] >= 1]
    if a.empty:
        return pd.DataFrame(columns=["person_id", "n_conditions", "n_match", "n_projects", "last_end", "evidence_project"]
                            + [f"m_{c}" for c, _ in conds])
    a["perf_end"] = np.minimum(a["end_month"], as_of)
    best = a.sort_values(["person_id", "n_match", "perf_end"], ascending=[True, False, False]).groupby("person_id").head(1)
    top = best.set_index("person_id")["n_match"]
    a["is_best"] = a["person_id"].map(top) == a["n_match"]
    cnt = a[a["is_best"]].groupby("person_id")["project_id"].nunique()
    out = best[["person_id", "n_match", "project_id", "perf_end"] + [f"m_{c}" for c, _ in conds]].rename(
        columns={"project_id": "evidence_project", "perf_end": "last_end"})
    out["n_conditions"] = need
    out["n_projects"] = out["person_id"].map(cnt)
    return out.sort_values(["n_match", "last_end", "person_id"], ascending=[False, False, True]).reset_index(drop=True)


# ---------------------------------------------------------------- 예정 프로젝트 인력 투입 계획(가상, S-curve)
# 직무별 투입 구간(프로젝트 기간 대비 비율)과 월별 투입 모양. EPC에서 흔한 형태를 가정한 가상 값이다.
#  - 투입 구간은 인력 투입 규모 규칙(src/staffing_rule.GROUP_WINDOW)과 같다: 설계 착수 ~ 45%, 공사 20% ~ 준공, 사업 전 기간.
#    (2026-12-10: 예전 설계 착수~60%·공사 총괄 15%~를 1부 이력·진행 프로젝트의 단계 투입률과 같은 구간으로 맞춤)
#  - 구간 안 모양: 설계는 앞쪽에 몰리고, 공사는 73% 무렵 최대(뒤쪽에 몰림)
#  - 사업(PM·공무팀장·FCE): 전 기간 일정 / 총괄 직책(설계 총괄=EM, 공사 총괄=공사팀장): 1명이 자기 직군 구간 내내
# 직무별 최대 인원 = 확정(후속 배정) + 요청(미충원). 월별 인원 = 최대 인원 × 모양(최대 1).
LOADING = {"사업": (0.0, 1.0, None), "설계": (0.0, 0.45, (2.2, 3.0)), "공사": (0.2, 1.0, (3.0, 2.0)),
           "설계 총괄": (0.0, 0.45, None), "공사 총괄": (0.2, 1.0, None)}
LEAD_JOBS = ("공사 총괄", "설계 총괄")


def _group(job: str) -> str:
    return "사업" if job == "사업" else job.replace(" ", "-").split("-")[0]


def _load_key(job: str) -> str:
    return job if job in LEAD_JOBS else _group(job)


def job_window(job: str, start_month: int, months: int) -> tuple[int, int]:
    """직무의 투입 구간(시작월, 종료월). 추천 요청의 투입 기간으로도 쓴다."""
    a, b, _ = LOADING[_load_key(job)]
    s = start_month + int(np.floor(a * months))
    e = start_month + int(np.ceil(b * months)) - 1
    return s, max(s, e)


def loading_shape(job: str, start_month: int, months: int) -> np.ndarray:
    """프로젝트 월별(0 ~ months-1) 투입 비율. 구간 밖은 0, 최대 1."""
    _, _, ab = LOADING[_load_key(job)]
    s, e = job_window(job, start_month, months)
    out = np.zeros(months)
    i0, i1 = s - start_month, e - start_month
    n = i1 - i0 + 1
    if ab is None:
        out[i0:i1 + 1] = 1.0
    else:
        al, be = ab
        u = (np.arange(n) + 0.5) / n
        f = u ** (al - 1) * (1 - u) ** (be - 1)
        out[i0:i1 + 1] = f / f.max()
    return out


def project_plan(data, positions: pd.DataFrame, project_id: str, selected: dict | None = None):
    """예정 프로젝트의 직무별 소요와 월별 인력 투입 계획.

    반환 (jobs, monthly, curve)
      jobs: job, group, booked(확정 후속 배정), open(요청=미충원), plan(최대 인원), selected, secured(확정+선택, 요청 이내),
            win_start, win_end, win_months, key_roles(그 직무의 핵심직책 공석)
      monthly: month, group, plan(그 달 계획 인원) — 직군별 쌓은 막대용
      curve: month, plan_hc, secured_hc, plan_cum, secured_cum(누적 M/M) — S-curve용
    """
    selected = selected or {}
    pr = data.projects.set_index("project_id").loc[project_id]
    start, months = int(pr["start_month"]), int(pr["months"])
    pos = positions[positions["project_id"] == project_id]
    open_ = pos.groupby("job")["headcount"].sum()
    keys = pos[pos["role"] != "일반"].groupby("job")["role"].agg(lambda s: "·".join(s))
    a = data.assignments
    booked = a[a["project_id"] == project_id].groupby("job")["person_id"].nunique()
    rows, mon_rows = [], []
    plan_hc = np.zeros(months)
    sec_hc = np.zeros(months)
    for j in sorted(set(open_.index) | set(booked.index)):
        o, b = int(open_.get(j, 0)), int(booked.get(j, 0))
        sel = int(selected.get(j, 0))
        sec = b + min(sel, o)
        s, e = job_window(j, start, months)
        shape = loading_shape(j, start, months)
        plan_hc += (o + b) * shape
        sec_hc += sec * shape
        rows.append(dict(job=j, group=_group(j), booked=b, open=o, plan=o + b, selected=sel, secured=sec,
                         win_start=s, win_end=e, win_months=e - s + 1, key_roles=keys.get(j, "")))
        for i in range(months):
            if shape[i] > 0:
                mon_rows.append(dict(month=start + i, group=_group(j), plan=(o + b) * shape[i]))
    jobs = pd.DataFrame(rows)
    monthly = pd.DataFrame(mon_rows).groupby(["month", "group"], as_index=False)["plan"].sum()
    curve = pd.DataFrame({"month": np.arange(start, start + months), "plan_hc": plan_hc, "secured_hc": sec_hc})
    curve["plan_cum"] = curve["plan_hc"].cumsum()
    curve["secured_cum"] = curve["secured_hc"].cumsum()
    return jobs, monthly, curve
