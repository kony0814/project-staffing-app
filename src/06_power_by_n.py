"""06 1부 보충 시뮬레이션: 표본 크기별 검출률(검정력)과 거짓 양성률.

본 분석(80건)은 그대로 두고, '몇 건이 쌓이면 판정할 수 있는가'를 시뮬레이션으로 답한다.
매 회 실제 분석 표본 80건의 프로젝트 특성(투입률·통제변수·군집)을 n건만큼 복원추출해 표본을 만들고,
03과 같은 생성 모형으로 성과만 새로 만든 뒤 주모형·통제 없는 모형으로 검정한다.
n = 80, 135, 190, 300 × 시나리오 3개 × 1,000회. 결과를 본 뒤 본 분석 데이터를 늘리는 대신 쓰는 방법이다.
"""
import numpy as np
import pandas as pd
from scipy import stats

from common import DATA, OUT, SCENARIOS, SD_LOG_CPI, ols_hc3, simulate_outcomes, zscore

REPS = 1000
SEED = 11
SIZES = [80, 135, 190, 300]
PER_YEAR_NOW = 8      # 최근 10년 준공 113건 중 기록 완비 80건 → 연 약 8건
PER_YEAR_FULL = 11    # 준공 프로젝트 기록을 모두 남기면 연 약 11건


def design(s, spec):
    cols = [zscore(s.sim_rate)]
    if spec == "main":
        cols += [s.team_rating, s.team_tenure, s.start_year.astype(float)]
        cols += [(s.cluster == c).astype(float) for c in sorted(s.cluster.unique())[1:]]
    return np.column_stack(cols)


def test(y, X):
    """양측 5% 검정. (양(+) 방향 유의, 음(-) 방향 유의)."""
    res, _ = ols_hc3(y, X, ["x"] + [f"c{i}" for i in range(X.shape[1] - 1)])
    t = res.loc["x", "계수"] / res.loc["x", "표준오차(HC3)"]
    c = stats.t.ppf(0.975, len(y) - X.shape[1] - 1)
    return t > c, t < -c


def main():
    p = pd.read_csv(DATA / "projects.csv")
    base = p[p.analysis_sample].merge(pd.read_csv(DATA / "project_clusters.csv"), on="project_id").reset_index(drop=True)
    rng = np.random.default_rng(SEED)
    rows = []
    for n in SIZES:
        for name, b in SCENARIOS.items():
            hits = {"main": [0, 0], "none": [0, 0]}
            for _ in range(REPS):
                s = base.iloc[rng.integers(0, len(base), n)].reset_index(drop=True)
                log_cpi, *_ = simulate_outcomes(s, b, rng)
                for m in hits:
                    pos, neg = test(log_cpi, design(s, m))
                    hits[m][0] += pos
                    hits[m][1] += neg
            for m, (pos, neg) in hits.items():
                r = pos / REPS
                rows.append({"표본": n, "시나리오": name, "모형": m, "참 효과(log)": b * SD_LOG_CPI,
                             "양(+) 방향 유의": r, "음(-) 방향 유의": neg / REPS, "양측 유의": (pos + neg) / REPS,
                             "MC 오차(±)": 1.96 * np.sqrt(r * (1 - r) / REPS)})
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "part1_power_by_n.csv", index=False, encoding="utf-8-sig")

    def cell(n, sc, m):
        r = res[(res.표본 == n) & (res.시나리오 == sc) & (res.모형 == m)].iloc[0]
        return f"{r['양(+) 방향 유의']:.1%}"

    lines = ["# 1부 보충 시뮬레이션: 표본 크기별 검출률 (복원추출 × 1,000회)", "",
             "본 분석(80건)은 바꾸지 않는다. 매 회 분석 표본 80건의 프로젝트 특성을 n건만큼 복원추출하고 "
             "03과 같은 모형으로 성과를 새로 만들어 검정했다(양측 5%). 표의 비율은 '양(+) 방향으로 유의'한 비율이다. "
             "효과가 있을 때는 검출률, 효과 0일 때는 '효과가 있다'는 거짓 판정률이다.", "",
             "| 표본(건) | 큰 효과 검출률 | 작은 효과 검출률 | 효과 0 거짓 판정 · 주모형 | 효과 0 거짓 판정 · 통제 없음 | 추가 필요(건) | 쌓이는 기간(연 8건 / 연 11건) |",
             "|---|---|---|---|---|---|---|"]
    for n in SIZES:
        add = n - 80
        period = "현재" if add == 0 else f"약 {add / PER_YEAR_NOW:.0f}년 / 약 {add / PER_YEAR_FULL:.0f}년"
        lines.append(f"| {n} | {cell(n, '큰 효과', 'main')} | {cell(n, '작은 효과', 'main')} | {cell(n, '효과 0', 'main')} | "
                     f"{cell(n, '효과 0', 'none')} | {add} | {period} |")
    z = res[(res.시나리오 == "효과 0") & (res.모형 == "main")]
    lines += ["", "검출률·거짓 판정률은 주모형(통제 포함) 기준, 마지막 거짓 판정 열만 통제 없는 모형이다. "
              "큰 효과 = 봉인 시나리오(참 효과 0.0210), 작은 효과 = 0.0105. "
              "80건 행은 복원추출 결과라 03의 고정 표본(fixed-X) 결과(큰 효과 56.2%)와 조금 다를 수 있다.",
              f"주모형의 효과 0 양측 유의 비율은 {z['양측 유의'].min():.1%}~{z['양측 유의'].max():.1%}이고 대부분 음(-) 방향"
              f"({z['음(-) 방향 유의'].min():.1%}~{z['음(-) 방향 유의'].max():.1%})이다. 주모형이 직접 넣지 않은 요인(난이도·계약금액·자재가 급등기)의 "
              "잔여 혼동으로 추정치가 0보다 약간 낮게(평균 약 -0.002) 치우치기 때문이며, 효과를 낮게 잡는 보수적 방향이다.",
              "쌓이는 기간: 최근 10년 준공 113건 중 기록이 완비된 80건(연 약 8건) 기준 / 준공 프로젝트 기록을 모두 남길 때(연 약 11건) 기준."]
    (OUT / "part1_power_by_n.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
