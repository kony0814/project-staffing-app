"""추천 백테스트 실행: output/part2_backtest.md, part2_backtest_projects.csv, part2_backtest_jobs.csv 생성.

실행: .venv\\Scripts\\python.exe src\\05_backtest.py
1부 분석 데이터(data/)와 1부 결과(output/part1_results.md)를 읽기만 하고 바꾸지 않는다.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backtest as bt  # noqa: E402
import recommender as rc  # noqa: E402

OUT = bt.ROOT / "output"


def big_effect_power() -> str:
    """1부 시뮬레이션의 '큰 효과·주모형' 검출률(output/part1_simulation.md). 1부를 다시 만들면 값이 바뀌므로 글자로 고정하지 않는다."""
    import re
    t = (OUT / "part1_simulation.md").read_text(encoding="utf-8")
    m = re.search(r"\| 큰 효과 \| 주모형\(통제 포함\) \|.*\| ([\d.]+%) \(", t)
    return m.group(1) if m else "?"


def pct(x, d=1):
    return f"{x * 100:.{d}f}%"


def pp(x, d=1):
    return f"{x * 100:+.{d}f}%p"


def main():
    data = rc.load_data()
    est = bt.load_h1_estimate()
    r = bt.run_backtest(data)
    targets = r["targets"]
    base = r["results"][bt.BASE]
    bp, bj = base["projects"], base["jobs"]

    lines = ["# 2부 추천 백테스트 (가상데이터)", ""]
    lines += ["이 결과는 가상데이터에서 추천 로직이 의도대로 동작하는지 본 모의 실험이다. 실제 성과 개선의 증거가 아니다.", ""]
    lines += ["## 1. 설계", "",
              f"- **대상:** 1부 분석 표본 중 가장 최근에 착수한 {len(targets)}개 프로젝트({rc.month_label(targets['start_month'].min())} ~ "
              f"{rc.month_label(targets['start_month'].max())} 착수). 가장 최근 착수 연도(2023)는 표본이 2건뿐이라 연도를 거슬러 올라가 채웠다.",
              "- **의사결정 시점:** 프로젝트 착수월. 그 달 이전에 시작한 투입만 경험·가용 계산에 쓴다. 대상 프로젝트 자신과 이후 프로젝트의 이력은 숨긴다.",
              "- **추천:** 직무별로 실제 투입 인원 수만큼, 요청 기간(실제 최초 투입월부터 실제 평균 참여 개월) 내내 비어 있는 후보 중 점수 상위를 뽑는다.",
              "- **비교:** (a) 실제 팀, (b) 추천 상위 후보 팀, (c) 같은 가용 후보 중 무작위 구성(200회 평균). 지표는 유사경험 투입률(인월 기준, 유사경험자는 세 기준 중 2개 이상 일치).",
              "- **미충원 처리:** 후보가 모자라면 미충원으로 두고 투입률 분모에는 넣는다(추천 쪽에 불리한 보수적 처리).",
              f"- **CPI 환산:** 1부 주모형 계수 {est.beta:.4f}(HC3 표준오차 {est.se:.4f}) / 투입률 1표준편차({est.sd_x * 100:.1f}%p)로 환산. 계수는 5% 수준에서 유의하지 않았다.", ""]

    lines += ["## 2. 결과", "",
              "| 가중치 | 실제 | 추천 | 무작위 가용 | 추천−실제(평균) | 95% 구간(부트스트랩) | 개선 프로젝트 | 충원율 | 실제 팀 재현율 |",
              "|---|---|---|---|---|---|---|---|---|"]
    stats = {}
    for name, res in r["results"].items():
        p = res["projects"]
        lo, hi = bt.bootstrap_ci(p["delta"].to_numpy())
        stats[name] = (p["delta"].mean(), lo, hi)
        lines.append(f"| {name} | {pct(p['x_actual'].mean())} | {pct(p['x_rec'].mean())} | {pct(p['x_rand'].mean())} | "
                     f"{pp(p['delta'].mean())} | {pp(lo)} ~ {pp(hi)} | {int((p['delta'] > 0).sum())}/{len(p)} | "
                     f"{pct(p['fill'].mean(), 0)} | {pct(p['hit'].mean(), 0)} |")
    lines += ["", "- 충원율 = 추천 후보로 채운 인원 / 실제 인원. 재현율 = 추천 후보 중 실제 팀에 있던 사람의 비율(실제 팀 구성원 대비).", ""]

    d = bp["delta"].mean()
    c = bt.cpi_change(d, est)
    lines += ["## 3. CPI 환산 (기본 가중치)", "",
              f"- 평균 투입률 변화 {pp(d)} → 1표준편차의 {c['z']:.2f}배.",
              f"- 환산 CPI 변화 {c['point']:+.2f}% (계수 95% 구간 {c['lo']:+.2f}% ~ {c['hi']:+.2f}%). **구간이 0을 포함한다.** "
              f"1부 시뮬레이션에서 효과가 있어도 검출률이 {big_effect_power()}에 그쳤으므로 이 값은 크기를 단정할 수 없는 참고치다.",
              "- 투입률 변화에 대한 불확실성(프로젝트 15개 표본)은 이 구간에 반영되지 않았다. 위 표의 95% 구간을 함께 본다.", ""]

    lines += ["## 4. 프로젝트별 (기본 가중치)", "",
              "| 프로젝트 | 착수 | 상품·발주처·지역 | 팀 | 실제 | 추천 | 무작위 | 변화 | 충원율 | 재현율 |", "|---|---|---|---|---|---|---|---|---|---|"]
    for q in bp.itertuples():
        lines.append(f"| {q.project_id} | {rc.month_label(q.start_month)} | {q.product}·{q.client}·{q.region} | {q.team} | "
                     f"{pct(q.x_actual, 0)} | {pct(q.x_rec, 0)} | {pct(q.x_rand, 0)} | {pp(q.delta, 0)} | {pct(q.fill, 0)} | {pct(q.hit, 0)} |")
    lines += [""]

    chk = bp[["x_actual_true", "x_sim_rate_part1"]].dropna()
    lines += ["## 5. 점검: 1부 투입률과의 일치", "",
              f"- 이 코드로 다시 계산한 실제 팀의 투입률(개인별 실제 인월)과 1부 파일의 투입률의 평균 절대 차이 "
              f"{(chk['x_actual_true'] - chk['x_sim_rate_part1']).abs().mean() * 100:.2f}%p, 상관 {chk['x_actual_true'].corr(chk['x_sim_rate_part1']):.3f}. "
              "1부와 2부가 같은 유사경험 판정·인월 집계 규칙을 쓰는지 확인하는 값이다.", ""]

    jb = bj.groupby("job").agg(n=("n", "sum"), sim_a=("sim_actual", "sum"), sim_r=("sim_rec", "sum"), short=("shortfall", "sum")).reset_index()
    lines += ["## 6. 직무별 (기본 가중치, 15개 프로젝트 합계)", "", "| 직무 | 실제 인원 | 실제 유사경험자 | 추천 유사경험자 | 미충원 |", "|---|---|---|---|---|"]
    for q in jb.itertuples():
        lines.append(f"| {q.job} | {q.n} | {q.sim_a} | {q.sim_r} | {q.short} |")
    lines += ["", "## 7. 해석할 때 주의", "",
              "- 추천은 유사경험 점수가 높은 사람을 고르므로 유사경험 투입률이 실제보다 높게 나오는 것은 설계상 당연하다. 이 실험이 보여 주는 것은 "
              "크기가 아니라 로직이 의도대로 동작하고, 무작위 가용 구성보다도 높다는 점이다.",
              "- 실제 팀 구성은 이 가상데이터에서 '기억·인맥 기반'을 흉내 내 확률적으로 만든 것이라, 실제 조직의 배치 품질과 비교한 것이 아니다.",
              "- 유사경험 투입률이 높아져도 성과가 좋아진다는 근거는 1부의 비유의한 추정치뿐이다. CPI 환산값은 참고치로만 읽는다.",
              "- 가용은 착수 시점에 확정된 투입만으로 본 것이다. 이후 생긴 투입은 알 수 없었으므로, 실제로는 추천 후보가 이미 다른 곳에 배정됐을 수 있다.",
              "- 추천이 같은 소수 인력에 몰릴 수 있다. 유사경험이 적은 인력의 새 경험 기회는 별도로 검토해야 한다."]
    OUT.mkdir(exist_ok=True)
    (OUT / "part2_backtest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    bp.to_csv(OUT / "part2_backtest_projects.csv", index=False, encoding="utf-8-sig")
    bj.to_csv(OUT / "part2_backtest_jobs.csv", index=False, encoding="utf-8-sig")
    print("saved", OUT / "part2_backtest.md")


if __name__ == "__main__":
    main()
