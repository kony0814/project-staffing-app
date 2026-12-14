"""2부 인력 추천 로직 (계획서 4.1 절).

화면(Streamlit)과 분리해 두어 단독으로 테스트할 수 있다.

- 경험점수: 기준일 이전에 같은 직군·세부 직무로 실제 수행한 과거 프로젝트마다
  상품·발주처·지역 일치(1/0)에 가중치를 곱해 더하고, 가장 큰 값을 0~100점으로 쓴다.
- 유사경험자 표시: 한 과거 프로젝트에서 세 기준 중 2개 이상 일치하면 참. 가중치와 무관하다.
- 가용성: 요청 기간 매월 (기존 확정·예정 투입률 + 신규 필요 투입률) <= 100% 인지 본다.
- 정렬: 점수 내림차순, 가용 시작일 오름차순, 직원 ID 오름차순.

월 인덱스는 common.py와 같이 연도*12 + (월-1)이다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path(__file__).resolve().parent.parent / "data"

SIMILAR_MIN_MATCH = 2          # 유사경험자 판정: 세 기준 중 2개 이상 일치
KEY_ROLES = ["PM", "공무팀장", "공사팀장", "EM"]
LEAD_JOBS = ("공사 총괄", "설계 총괄")    # 공종이 없는 총괄 직무(공사팀장·EM). ops_data.LEAD_JOB 참고
EPS = 1e-9


# ---------------------------------------------------------------- 월 인덱스 도우미
def to_month(year: int, month: int) -> int:
    return year * 12 + month - 1


def month_label(m) -> str:
    if m is None or (isinstance(m, float) and np.isnan(m)):
        return "-"
    m = int(m)
    return f"{m // 12}-{m % 12 + 1:02d}"


# ---------------------------------------------------------------- 자료 구조
@dataclass(frozen=True)
class Request:
    """신규 프로젝트 한 직무의 인력 요청."""
    product: str
    client: str
    region: str
    group: str                      # 사업 / 공사 / 설계
    job: str                        # 세부 직무
    start_month: int                # 요청 시작월
    months: int                     # 요청 기간(개월)
    headcount: int = 1              # 필요 인원
    weights: tuple = (1 / 3, 1 / 3, 1 / 3)   # (상품, 발주처, 지역), 음이 아니고 합 1
    decision_month: int | None = None        # 기준일(의사결정월). 없으면 시작월
    rate: float = 1.0               # 신규 필요 투입률(0~1)
    flex_months: int = 0            # "N개월 내 가용" 후보를 볼 최대 N

    @property
    def end_month(self) -> int:
        return self.start_month + self.months - 1

    @property
    def ref_month(self) -> int:
        return self.start_month if self.decision_month is None else self.decision_month

    def validate(self):
        w = np.asarray(self.weights, dtype=float)
        if (w < 0).any() or abs(w.sum() - 1.0) > 1e-6:
            raise ValueError("가중치는 음이 아니고 합이 1이어야 한다")
        if self.months < 1 or self.headcount < 0 or not (0 < self.rate <= 1):
            raise ValueError("기간·인원·투입률이 올바르지 않다")


@dataclass
class Data:
    people: pd.DataFrame
    projects: pd.DataFrame
    assignments: pd.DataFrame       # 프로젝트 속성이 붙은 투입 이력


def load_data(data_dir: Path = DATA) -> Data:
    people = pd.read_csv(data_dir / "people.csv")
    projects = pd.read_csv(data_dir / "projects.csv")
    assign = pd.read_csv(data_dir / "assignments.csv")
    return build_data(people, projects, assign)


def build_data(people: pd.DataFrame, projects: pd.DataFrame, assign: pd.DataFrame) -> Data:
    cols = ["project_id", "product", "client", "region"]
    a = assign.merge(projects[cols], on="project_id", how="left")
    if "rate" not in a.columns:
        a["rate"] = 1.0             # 이력의 투입률. 자료에 없으면 전일 투입(100%)으로 본다
    if "key_role" not in a.columns:
        a["key_role"] = np.nan
    return Data(people.copy(), projects.copy(), a)


# ---------------------------------------------------------------- 경험점수
def experience_scores(req: Request, data: Data) -> pd.DataFrame:
    """후보별 경험점수·근거·유사경험자 여부. 후보는 요청 직군·직무의 입사 완료 인력 전체."""
    req.validate()
    ref = req.ref_month
    cand = data.people[(data.people["group"] == req.group) & (data.people["job"] == req.job)]
    if req.job in LEAD_JOBS:
        # 총괄 직무(공사 총괄=공사팀장, 설계 총괄=EM)는 공종이 없다. 지금 총괄인 사람에 더해, 같은 직군에서
        # 그 직책을 맡은 이력이 있는 사람(지금은 SI·LE 등)도 후보로 본다. 경험은 총괄 직책 이력으로만 센다.
        held = data.assignments.loc[(data.assignments["job"] == req.job) & (data.assignments["start_month"] < ref), "person_id"]
        cand = data.people[(data.people["group"] == req.group)
                           & ((data.people["job"] == req.job) | data.people["person_id"].isin(held))]
    cand = cand[cand["hire_month"] <= ref][["person_id", "group", "job"]].copy()

    a = data.assignments
    a = a[(a["group"] == req.group) & (a["job"] == req.job)].copy()
    a = a[a["start_month"] < ref]            # 기준일 이전에 시작한 투입만. 예정 배치는 경험이 아니다
    a["perf_end"] = np.minimum(a["end_month"], ref - 1)
    a["perf_months"] = a["perf_end"] - a["start_month"] + 1

    known = a[["product", "client", "region"]].notna().all(axis=1)
    missing_info = a[~known].groupby("person_id").size().rename("n_missing")
    a = a[known].copy()

    w_prod, w_cli, w_reg = req.weights
    a["m_product"] = (a["product"] == req.product).astype(int)
    a["m_client"] = (a["client"] == req.client).astype(int)
    a["m_region"] = (a["region"] == req.region).astype(int)
    a["n_match"] = a[["m_product", "m_client", "m_region"]].sum(axis=1)
    a["raw"] = w_prod * a["m_product"] + w_cli * a["m_client"] + w_reg * a["m_region"]
    a["is_similar"] = a["n_match"] >= SIMILAR_MIN_MATCH   # 가중치와 무관한 고정 판정

    # 사람마다 raw 최대 한 건을 근거로 쓴다. 동점이면 참여가 길고 최근인 것.
    best = (a.sort_values(["person_id", "raw", "perf_months", "perf_end"],
                          ascending=[True, False, False, False])
              .groupby("person_id", as_index=False).first())
    sim = a.groupby("person_id").agg(
        similar=("is_similar", "any"),
        n_similar_projects=("is_similar", "sum"),
        n_related_projects=("project_id", "nunique"),
    ).reset_index()
    roles = (data.assignments[(data.assignments["start_month"] < ref)
                              & data.assignments["key_role"].notna()]
             .groupby("person_id")["key_role"].agg(lambda s: ",".join(sorted(set(s)))).rename("key_roles"))

    out = cand.merge(best[["person_id", "raw", "project_id", "start_month", "perf_end",
                           "m_product", "m_client", "m_region"]], on="person_id", how="left")
    out = out.merge(sim, on="person_id", how="left").merge(roles, on="person_id", how="left")
    out = out.merge(missing_info, on="person_id", how="left")
    out["score"] = (out["raw"].fillna(0.0) * 100).round(1)
    out["similar"] = out["similar"].fillna(False).astype(bool)
    out[["n_similar_projects", "n_related_projects"]] = out[["n_similar_projects", "n_related_projects"]].fillna(0).astype(int)
    out["n_missing"] = out["n_missing"].fillna(0).astype(int)
    out["key_roles"] = out["key_roles"].astype(object).where(out["key_roles"].notna(), "")

    def status(r):
        if r["project_id"] is None or pd.isna(r["project_id"]):
            return "확인 필요" if r["n_missing"] > 0 else "관련 이력 없음"
        return ""
    out["exp_status"] = out.apply(status, axis=1)
    out["evidence_project"] = out["project_id"]
    out["evidence_period"] = [
        f"{month_label(s)} ~ {month_label(e)}" if pd.notna(s) else ""
        for s, e in zip(out["start_month"], out["perf_end"])
    ]
    out["evidence_match"] = [
        "·".join(n for n, f in (("상품", p), ("발주처", c), ("지역", g)) if f == 1) if pd.notna(p) else ""
        for p, c, g in zip(out["m_product"], out["m_client"], out["m_region"])
    ]
    return out.drop(columns=["raw", "project_id", "start_month", "perf_end",
                             "m_product", "m_client", "m_region"])


# ---------------------------------------------------------------- 가용성
def monthly_load(a: pd.DataFrame, start: int, end: int) -> pd.DataFrame:
    """요청 기간 [start, end]의 사람×월 기존 투입률 합계."""
    a = a[(a["end_month"] >= start) & (a["start_month"] <= end)]
    if a.empty:
        return pd.DataFrame(columns=["person_id", "month", "load"])
    rows = pd.DataFrame({
        "person_id": a["person_id"].to_numpy(),
        "lo": np.maximum(a["start_month"].to_numpy(), start),
        "hi": np.minimum(a["end_month"].to_numpy(), end),
        "rate": a["rate"].to_numpy(),
    })
    rows["month"] = [range(l, h + 1) for l, h in zip(rows["lo"], rows["hi"])]
    ex = rows.explode("month")
    ex["month"] = ex["month"].astype(int)
    return ex.groupby(["person_id", "month"], as_index=False)["rate"].sum().rename(columns={"rate": "load"})


def availability(req: Request, data: Data, person_ids) -> pd.DataFrame:
    """후보별 가용 구분과 가능 시작월.

    즉시 가용: 요청 시작월부터 전체 기간 매월 기존 투입률+필요 투입률 <= 100%.
    N개월 후 가용: 마지막으로 찬 달의 다음 달부터 끝까지 비어 있고 N <= flex_months.
    이후 예정 투입이 기간 안에 있으면 그 달 이후는 막힌 것으로 본다.
    """
    start, end = req.start_month, req.end_month
    ids = pd.Index(person_ids)
    load = monthly_load(data.assignments[data.assignments["person_id"].isin(ids)], start, end)
    busy = load[load["load"] + req.rate > 1.0 + EPS]
    last_busy = busy.groupby("person_id")["month"].max()
    first_busy = busy.groupby("person_id")["month"].min()

    rows = []
    for pid in ids:
        if pid not in last_busy.index:
            rows.append((pid, "즉시 가용", start, 0, 0))
            continue
        s_new = int(last_busy[pid]) + 1          # 이 달부터 끝까지 비어 있다
        gap = s_new - start
        if s_new <= end and gap <= req.flex_months:
            rows.append((pid, f"{gap}개월 후 가용", s_new, gap, 0))
        else:
            rows.append((pid, "불가", np.nan, np.nan, int(first_busy[pid])))
    out = pd.DataFrame(rows, columns=["person_id", "avail", "avail_start", "gap_months", "first_busy"])
    return out.drop(columns="first_busy")


# ---------------------------------------------------------------- 추천
def filter_available(t: pd.DataFrame, mode: str = "전체", n: int = 0) -> pd.DataFrame:
    """가용 필터. '즉시 가용' | '가용 후보'(N개월 내 시작 가능 포함) | '전체'.

    필터는 표시 범위만 정한다. 가용 구분 자체는 availability()가 정하며 필터 값에 따라 바뀌지 않는다.
    """
    if mode == "즉시 가용":
        return t[t["avail"] == "즉시 가용"]
    if mode == "가용 후보":
        return t[(t["avail"] != "불가") & (t["gap_months"] <= n)]
    return t


def recommend(req: Request, data: Data, avail_filter: str = "전체") -> pd.DataFrame:
    """후보표. avail_filter: '전체' | '가용 후보' | '즉시 가용' (N은 req.flex_months)."""
    exp = experience_scores(req, data)
    av = availability(req, data, exp["person_id"])
    t = filter_available(exp.merge(av, on="person_id"), avail_filter, req.flex_months).copy()
    t["_start"] = t["avail_start"].fillna(np.inf)
    t = t.sort_values(["score", "_start", "person_id"], ascending=[False, True, True]).drop(columns="_start")
    return t.reset_index(drop=True)


def plan_summary(selected: pd.DataFrame, headcounts: dict, months: dict) -> dict:
    """선택 인력의 계획 인월, 유사경험 투입률(인월 기준), 미충원.

    selected: person_id, job(키), similar 열. headcounts·months: 직무별 필요 인원·기간.
    """
    mm = selected["job"].map(months).astype(float)
    total = float(mm.sum())
    sim = float(mm[selected["similar"]].sum())
    need = {j: headcounts[j] for j in headcounts}
    got = selected.groupby("job").size().to_dict()
    short = {j: max(0, need[j] - got.get(j, 0)) for j in need}
    return {
        "planned_mm": total,
        "similar_mm": sim,
        "similar_rate": (sim / total) if total else float("nan"),
        "shortfall_heads": short,
        "shortfall_mm": sum(short[j] * months[j] for j in short),
    }
