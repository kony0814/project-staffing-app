"""03 1부 시뮬레이션: 효과 시나리오 3개 × 1,000회.

실제 표본(80개)의 투입률·통제변수·군집을 고정하고 성과만 반복 생성해(fixed-X), 주모형이 참 효과를
얼마나 정확히 찾는지(편향·95% 신뢰구간 포함률·제1종 오류율·검출률)를 본다.
통제 없는 모형과 비교해 통제변수가 편향을 걸러내는지도 확인한다. 끝에서 봉인된 시나리오를 공개한다.
"""
import json

import numpy as np
import pandas as pd
from scipy import stats

from common import DATA, OUT, SCENARIOS, SD_LOG_CPI, ols_hc3, simulate_outcomes, zscore

REPS = 1000
SEED = 7


def design(s, spec):
    cols = [zscore(s.sim_rate)]
    if spec == "main":
        cols += [s.team_rating, s.team_tenure, s.start_year.astype(float)]
        cols += [(s.cluster == c).astype(float) for c in sorted(s.cluster.unique())[1:]]
    return np.column_stack(cols)


def main():
    p = pd.read_csv(DATA / "projects.csv")
    s = p[p.analysis_sample].merge(pd.read_csv(DATA / "project_clusters.csv"), on="project_id").reset_index(drop=True)
    X = {"주모형(통제 포함)": design(s, "main"), "통제 없음": design(s, "none")}
    high = (s.sim_rate >= s.groupby("cluster").sim_rate.transform("median")).to_numpy()
    rng = np.random.default_rng(SEED)
    rows, strat = [], []
    for name, b in SCENARIOS.items():
        true = b * SD_LOG_CPI
        est = {m: [] for m in X}
        strat_p = []
        for _ in range(REPS):
            log_cpi, *_ = simulate_outcomes(s, b, rng)
            for m, Xm in X.items():
                res, _ = ols_hc3(log_cpi, Xm, ["x"] + [f"c{i}" for i in range(Xm.shape[1] - 1)])
                est[m].append((res.loc["x", "계수"], res.loc["x", "표준오차(HC3)"], len(s) - Xm.shape[1] - 1))
            centered = log_cpi - pd.Series(log_cpi).groupby(s.cluster).transform("mean").to_numpy()
            strat_p.append(stats.ttest_ind(centered[high], centered[~high], equal_var=False).pvalue)
        strat.append({"시나리오": name, "유의 판정 비율": np.mean(np.array(strat_p) < 0.05)})
        for m, e in est.items():
            e = np.array(e)
            crit = stats.t.ppf(0.975, e[:, 2])
            reject = np.mean(np.abs(e[:, 0] / e[:, 1]) > crit)
            cover = np.mean(np.abs(e[:, 0] - true) <= crit * e[:, 1])
            rows.append({"시나리오": name, "모형": m, "참 효과(log)": true, "추정 평균": e[:, 0].mean(),
                         "편향": e[:, 0].mean() - true, "95% CI 포함률": cover,
                         "유의 판정 비율": reject, "MC 오차(±)": 1.96 * np.sqrt(reject * (1 - reject) / REPS)})
    res = pd.DataFrame(rows)

    sealed = json.loads((DATA / "sealed" / "scenario.json").read_text(encoding="utf-8"))
    lines = ["# 1부 시뮬레이션 결과 (시나리오 3개 × 1,000회, fixed-X)", "",
             "효과 단위: 투입률 1표준편차당 log CPI 변화. 효과 0에서는 '유의 판정 비율'이 제1종 오류율, "
             "효과가 있을 때는 검출률(검정력)이다.", "",
             "| 시나리오 | 모형 | 참 효과 | 추정 평균 | 편향 | 95% CI 포함률 | 유의 판정 비율 |",
             "|---|---|---|---|---|---|---|"]
    for _, r in res.iterrows():
        lines.append(f"| {r['시나리오']} | {r['모형']} | {r['참 효과(log)']:.4f} | {r['추정 평균']:.4f} | "
                     f"{r['편향']:+.4f} | {r['95% CI 포함률']:.1%} | {r['유의 판정 비율']:.1%} (±{r['MC 오차(±)']:.1%}) |")
    lines += ["", "## 군집 안 집단 비교(상위·하위 절반, 군집 중심화 Welch)의 유의 판정 비율", "",
              "| 시나리오 | 유의 판정 비율 |", "|---|---|"]
    lines += [f"| {r['시나리오']} | {r['유의 판정 비율']:.1%} |" for r in strat]
    lines += ["", "군집 안 비교는 군집 차이는 걸러내지만 과거평가·경력은 통제하지 않으므로, "
              "효과 0에서의 비율이 5%를 넘으면 그만큼 남은 혼동이 있다는 뜻이다."]
    lines += ["", "## 봉인된 시나리오 공개", "",
              f"본 분석 데이터에 넣은 시나리오: **{sealed['scenario']}** (표준화 β = {sealed['beta_std']}, "
              f"참 효과 {sealed['beta_true_log']:.4f}). 02 분석의 주모형 추정치와 비교한다."]
    (OUT / "part1_simulation.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
