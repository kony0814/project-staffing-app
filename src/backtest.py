"""2부 추천 백테스트: 추천 로직이 과거 팀 구성보다 유사경험 투입률을 얼마나 높였을지 보는 모의 검증.

가장 최근에 착수한 분석 표본 프로젝트에 대해, 착수 시점에 알 수 있던 이력만으로 2부 추천 로직이 뽑은 직무별 상위 후보로
팀을 구성했다면 유사경험 투입률(인월 기준)이 실제보다 얼마나 높았을지 비교하고, 1부 주모형 계수로 CPI 변화를 환산한다.

정보 누출을 막는 규칙
 - 의사결정 시점 = 프로젝트 착수월. 경험과 가용 계산에는 그 달 이전에 시작한 투입만 쓴다.
   대상 프로젝트 자신과 이후에 시작한 프로젝트의 투입은 보이지 않는다.
 - 후보는 요청 기간 내내 비어 있는 인력(즉시 가용)만이다. 후보가 모자라면 미충원으로 두고, 유사경험 투입률 분모에는 넣는다(보수적).
이 백테스트는 가상데이터에서 추천 로직이 의도대로 동작하는지 보는 모의 실험이다. 실제 성과 개선의 증거가 아니다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

import recommender as rc

ROOT = Path(__file__).resolve().parent.parent
N_TARGETS = 15
N_RANDOM = 200
N_BOOT = 2000
SEED = 20261208
WEIGHT_SETS = {
    "기본 (상품40·발주처35·지역25)": (0.40, 0.35, 0.25),
    "동일 (각 1/3)": (1 / 3, 1 / 3, 1 / 3),
    "발주처 우선 (25·50·25)": (0.25, 0.50, 0.25),
}
BASE = next(iter(WEIGHT_SETS))


# ---------------------------------------------------------------- 대상 선정
def select_targets(projects: pd.DataFrame, n: int = N_TARGETS) -> pd.DataFrame:
    """분석 표본 중 가장 최근에 착수한 n개(최근 연도 한 해에는 표본이 2건뿐이라 연도를 거슬러 올라가 채운다)."""
    s = projects[projects["analysis_sample"] == True]          # noqa: E712
    s = s.sort_values(["start_month", "project_id"], ascending=[False, True]).head(n)
    return s.sort_values(["start_month", "project_id"]).reset_index(drop=True)


def known_view(data: rc.Data, decision_month: int) -> rc.Data:
    """의사결정 시점에 알 수 있던 자료. 착수월 이전에 시작한 투입만 남긴다(대상 프로젝트·이후 프로젝트는 숨김)."""
    a = data.assignments
    return rc.Data(data.people, data.projects, a[a["start_month"] < decision_month].copy())


# ---------------------------------------------------------------- 프로젝트 단위 실행
def run_project(data: rc.Data, proj: pd.Series, weights: tuple, rng: np.random.Generator,
                n_random: int = N_RANDOM) -> tuple[pd.DataFrame, dict]:
    pid, ref = proj["project_id"], int(proj["start_month"])
    kd = known_view(data, ref)
    a = data.assignments[data.assignments["project_id"] == pid]
    rows = []
    for job, g in a.groupby("job"):
        members = g.groupby("person_id").agg(mm=("man_months", "sum"), start=("start_month", "min")).reset_index()
        n = len(members)
        months = max(1, int(round(g["man_months"].mean())))
        start = int(g["start_month"].min())
        req = rc.Request(product=proj["product"], client=proj["client"], region=proj["region"], group=g["group"].iloc[0],
                         job=job, start_month=start, months=months, headcount=n, weights=weights,
                         decision_month=ref, flex_months=0)
        exp = rc.experience_scores(req, kd)
        sim_map = exp.set_index("person_id")["similar"].to_dict()
        actual_sim = members["person_id"].map(lambda p: bool(sim_map.get(p, False)))
        pool = rc.recommend(req, kd, avail_filter="즉시 가용")
        rec = pool.head(n)
        n_rec, sim_rec = len(rec), int(rec["similar"].sum())
        draws = []
        for _ in range(n_random):
            k = min(n, len(pool))
            pick = rng.choice(len(pool), size=k, replace=False) if k else []
            draws.append(int(pool["similar"].to_numpy()[pick].sum()) if k else 0)
        rows.append(dict(project_id=pid, job=job, n=n, months=months, mm_actual=float(members["mm"].sum()),
                         sim_actual=int(actual_sim.sum()), sim_actual_mm=float(members.loc[actual_sim, "mm"].sum()),
                         n_rec=n_rec, sim_rec=sim_rec, shortfall=n - n_rec, pool=len(pool),
                         sim_rand=float(np.mean(draws)), hit=len(set(rec["person_id"]) & set(members["person_id"])),
                         avg_score_rec=float(rec["score"].mean()) if n_rec else np.nan))
    jobs = pd.DataFrame(rows)
    slot = jobs["n"] * jobs["months"]
    summ = dict(
        project_id=pid, start_month=ref, product=proj["product"], client=proj["client"], region=proj["region"],
        team=int(jobs["n"].sum()), x_actual_true=jobs["sim_actual_mm"].sum() / jobs["mm_actual"].sum(),
        x_sim_rate_part1=float(proj.get("sim_rate", np.nan)),
        x_actual=float((jobs["sim_actual"] * jobs["months"]).sum() / slot.sum()),
        x_rec=float((jobs["sim_rec"] * jobs["months"]).sum() / slot.sum()),
        x_rand=float((jobs["sim_rand"] * jobs["months"]).sum() / slot.sum()),
        fill=float(jobs["n_rec"].sum() / jobs["n"].sum()), hit=float(jobs["hit"].sum() / jobs["n"].sum()),
        shortfall=int(jobs["shortfall"].sum()))
    summ["delta"] = summ["x_rec"] - summ["x_actual"]
    summ["delta_vs_rand"] = summ["x_rec"] - summ["x_rand"]
    return jobs, summ


# ---------------------------------------------------------------- 요약 통계와 CPI 환산
def bootstrap_ci(x: np.ndarray, n_boot: int = N_BOOT, seed: int = SEED, stat=np.mean) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    x = np.asarray(x, float)
    boots = [stat(rng.choice(x, size=len(x), replace=True)) for _ in range(n_boot)]
    return float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))


@dataclass(frozen=True)
class H1Estimate:
    beta: float        # log(CPI) 변화 / 투입률 1표준편차
    se: float          # HC3 표준오차
    sd_x: float        # 투입률 표준편차(0~1)


def load_h1_estimate(path: Path = ROOT / "output" / "part1_results.md") -> H1Estimate:
    """1부 결과 파일에서 주모형의 투입률 계수·표준오차와 투입률 표준편차를 읽는다(손으로 옮기지 않기 위해)."""
    t = path.read_text(encoding="utf-8")
    m = re.search(r"\|\s*투입률\(z\)\s*\|\s*(-?[\d.]+)\s*\|\s*([\d.]+)\s*\|", t)
    sd = re.search(r"투입률 1표준편차\(([\d.]+)%p\)", t)
    if not (m and sd):
        raise ValueError("1부 결과 파일에서 주모형 계수나 표준편차를 찾지 못했다")
    return H1Estimate(beta=float(m.group(1)), se=float(m.group(2)), sd_x=float(sd.group(1)) / 100)


def cpi_change(delta_x: float, est: H1Estimate) -> dict:
    """투입률 변화(delta_x, 0~1)를 CPI 변화율(%)로 환산한다. 신뢰구간은 계수의 95% 구간만 반영한 것이다."""
    z = delta_x / est.sd_x
    f = lambda b: float(np.expm1(b * z) * 100)         # noqa: E731
    return dict(z=z, point=f(est.beta), lo=f(est.beta - 1.96 * est.se), hi=f(est.beta + 1.96 * est.se))


def run_backtest(data: rc.Data, weights_sets: dict | None = None, n_targets: int = N_TARGETS,
                 n_random: int = N_RANDOM, seed: int = SEED) -> dict:
    ws = weights_sets or WEIGHT_SETS
    targets = select_targets(data.projects, n_targets)
    out = {}
    for name, w in ws.items():
        rng = np.random.default_rng(seed)
        jobs, summ = [], []
        for _, p in targets.iterrows():
            j, s = run_project(data, p, w, rng, n_random)
            jobs.append(j)
            summ.append(s)
        out[name] = dict(jobs=pd.concat(jobs, ignore_index=True), projects=pd.DataFrame(summ))
    return dict(targets=targets, results=out)
