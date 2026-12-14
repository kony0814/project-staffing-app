"""02 1부 분석: 프로젝트 군집화 → 군집 안 집단 비교 → 통제 회귀 → 구간·핵심 직책 탐색.

봉인된 효과 시나리오(data/sealed)는 읽지 않는다.
"""
import matplotlib
import numpy as np
import pandas as pd
from scipy import stats
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform
from sklearn.metrics import adjusted_rand_score, silhouette_score

from common import DATA, FIG, OUT, gower_distance, ols_hc3, vif, zscore

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False


def md(df, digits=3):
    """DataFrame을 마크다운 표로 바꾼다."""
    df = df.copy()
    for c in df.columns:
        if pd.api.types.is_float_dtype(df[c]):
            df[c] = df[c].map(lambda v: f"{v:.{digits}f}")
    head = "| " + " | ".join([df.index.name or ""] + list(map(str, df.columns))) + " |"
    sep = "|" + "---|" * (len(df.columns) + 1)
    body = ["| " + " | ".join([str(i)] + list(map(str, r))) + " |" for i, r in zip(df.index, df.values)]
    return "\n".join([head, sep, *body])


def cluster_projects(s):
    """Gower 거리 + 계층적 군집. 군집 수 3~4개 중 실루엣이 가장 높고 군집당 12개 이상인 해를 고른다."""
    s = s.assign(log_amount=np.log(s.contract_eok))
    D = gower_distance(s, ["product", "client_type", "region"], ["log_amount", "difficulty"])
    cond = squareform(D, checks=False)
    trials = []
    for method in ["average", "complete"]:
        Z = linkage(cond, method=method)
        for k in [3, 4]:
            lab = fcluster(Z, k, criterion="maxclust")
            sizes = np.bincount(lab)[1:]
            trials.append(dict(method=method, k=k, silhouette=silhouette_score(D, lab, metric="precomputed"),
                               min_size=sizes.min(), labels=lab))
    ok = [t for t in trials if t["min_size"] >= 12] or trials
    best = max(ok, key=lambda t: t["silhouette"])
    table = pd.DataFrame([{k: v for k, v in t.items() if k != "labels"} for t in trials]).set_index("method")
    return best, table


def profile_clusters(s):
    rows = []
    for c, g in s.groupby("cluster"):
        rows.append({"군집": c, "프로젝트 수": len(g),
                     "주요 상품": g["product"].value_counts().index[0],
                     "주요 발주처 유형": g.client_type.value_counts().index[0],
                     "해외 비율": g.overseas.mean(),
                     "평균 계약금액(억)": g.contract_eok.mean(),
                     "평균 난이도": g.difficulty.mean(),
                     "평균 투입률": g.sim_rate.mean(),
                     "평균 CPI": g.cpi.mean()})
    prof = pd.DataFrame(rows).set_index("군집")
    prof["이름"] = [f"{r['주요 상품']} 중심·{r['주요 발주처 유형']}(평균 {r['평균 계약금액(억)']:,.0f}억)"
                  for _, r in prof.iterrows()]
    return prof


def within_cluster_comparison(s):
    rows, diffs, weights, centered = [], [], [], []
    for c, g in s.groupby("cluster"):
        high = g.sim_rate >= g.sim_rate.median()
        a, b = g.cpi[high], g.cpi[~high]
        t = stats.ttest_ind(a, b, equal_var=False)
        pooled = np.sqrt((a.var() + b.var()) / 2)
        rows.append({"군집": c, "상위 n": len(a), "하위 n": len(b), "상위 평균 CPI": a.mean(),
                     "하위 평균 CPI": b.mean(), "차이": a.mean() - b.mean(),
                     "Cohen d": (a.mean() - b.mean()) / pooled, "p값(Welch)": t.pvalue})
        diffs.append(a.mean() - b.mean())
        weights.append(len(g))
        centered.append(pd.DataFrame({"high": high, "cpi_c": g.cpi - g.cpi.mean()}))
    cc = pd.concat(centered)
    t = stats.ttest_ind(cc.cpi_c[cc.high], cc.cpi_c[~cc.high], equal_var=False)
    overall = {"층화 평균 차이": np.average(diffs, weights=weights), "p값(군집 중심화 Welch)": t.pvalue}
    return pd.DataFrame(rows).set_index("군집"), overall


def regression(s, y, spec):
    zx = zscore(s.sim_rate)
    cols = {"투입률(z)": zx}
    if "rating" in spec:
        cols["팀 평균 과거평가"] = s.team_rating.to_numpy()
    if "tenure" in spec:
        cols["팀 평균 경력연수"] = s.team_tenure.to_numpy()
    if "year" in spec:
        cols["착수연도"] = s.start_year.to_numpy(dtype=float)
    if "cluster" in spec:
        for c in sorted(s.cluster.unique())[1:]:
            cols[f"군집{c}"] = (s.cluster == c).to_numpy(dtype=float)
    if "size" in spec:
        cols["계약금액(log)"] = np.log(s.contract_eok.to_numpy())
        cols["난이도"] = s.difficulty.to_numpy(dtype=float)
    X = np.column_stack(list(cols.values()))
    res, r2 = ols_hc3(y, X, list(cols))
    return res, r2, X, list(cols)


def main():
    FIG.mkdir(parents=True, exist_ok=True)
    p = pd.read_csv(DATA / "projects.csv")
    s = p[p.analysis_sample].reset_index(drop=True)
    lines = ["# 1부 분석 결과 (가상데이터, 효과 시나리오 봉인 상태)", ""]

    # 1) 기술통계
    desc = s[["sim_rate", "cpi", "delay_pct", "team_rating", "team_tenure", "contract_eok", "difficulty"]].describe().T
    desc.index = ["유사경험 투입률", "준공 CPI", "공기지연율(%)", "팀 평균 과거평가", "팀 평균 경력연수", "계약금액(억)", "난이도"]
    lines += ["## 1. 기술통계 (n=80)", "", md(desc[["mean", "std", "min", "max"]].rename(
        columns={"mean": "평균", "std": "표준편차", "min": "최소", "max": "최대"})), ""]

    # 2) 프로젝트 군집화
    best, trials = cluster_projects(s)
    s["cluster"] = best["labels"]
    prof = profile_clusters(s)
    ari = adjusted_rand_score(s.latent_type, s.cluster)
    lines += ["## 2. 프로젝트 군집화 (Gower 거리 + 계층적 군집)", "",
              "군집 변수: 상품군·발주처 유형·지역(범주), 계약금액(log)·난이도(수치). 성과와 투입률은 넣지 않았다.", "",
              md(trials.drop(columns=[]), 3), "",
              f"선택: {best['method']} 연결, {best['k']}개 군집 (실루엣 {best['silhouette']:.3f}, 최소 군집 {best['min_size']}개). "
              f"생성 시 넣은 잠재 유형과의 일치도(ARI) {ari:.2f}.", "",
              md(prof[["이름", "프로젝트 수", "해외 비율", "평균 계약금액(억)", "평균 난이도", "평균 투입률", "평균 CPI"]], 2), ""]
    s[["project_id", "cluster"]].to_csv(DATA / "project_clusters.csv", index=False, encoding="utf-8-sig")

    # 3) 군집 안 집단 비교
    comp, overall = within_cluster_comparison(s)
    lines += ["## 3. 군집 안 집단 비교 (투입률 상위 절반 vs 하위 절반)", "", md(comp, 3), "",
              f"군집 크기로 가중한 평균 차이 {overall['층화 평균 차이']:+.3f}, "
              f"군집 평균을 뺀 CPI로 본 Welch 검정 p = {overall['p값(군집 중심화 Welch)']:.3f}", ""]

    # 4) 통제 회귀
    y = np.log(s.cpi.to_numpy())
    main_res, r2, X, names = regression(s, y, {"rating", "tenure", "year", "cluster"})
    no_ten, r2b, *_ = regression(s, y, {"rating", "year", "cluster"})
    old, r2c, *_ = regression(s, y, {"rating", "tenure", "year", "size"})
    naive, r2d, *_ = regression(s, y, set())
    dres, r2e, *_ = regression(s, s.delay_pct.to_numpy(), {"rating", "tenure", "year", "cluster"})
    sd_x = s.sim_rate.std() * 100
    lines += ["## 4. 통제 회귀: log(CPI) ~ 투입률(z) + 과거평가 + 경력 + 착수연도 + 프로젝트 군집 (HC3)", "",
              md(main_res, 4), "", f"R² = {r2:.3f}. 투입률 1표준편차({sd_x:.1f}%p)당 CPI 약 "
              f"{(np.exp(main_res.loc['투입률(z)', '계수']) - 1) * 100:+.2f}% 변화.", "",
              "### VIF", "", md(vif(X, names).to_frame(), 2), ""]
    comp_tbl = pd.DataFrame({
        "투입률(z) 계수": [m.loc["투입률(z)", "계수"] for m in (main_res, no_ten, old, naive)],
        "표준오차": [m.loc["투입률(z)", "표준오차(HC3)"] for m in (main_res, no_ten, old, naive)],
        "R²": [r2, r2b, r2c, r2d]},
        index=pd.Index(["주모형(군집 통제)", "경력 제외", "군집 대신 금액·난이도", "통제 없음"], name="모형"))
    lines += ["### 모형 비교", "", md(comp_tbl, 4), "",
              "### 보조결과: 공기지연율(%) 회귀", "", md(dres.loc[["투입률(z)"]], 3), ""]

    # 5) 구간 분석 (투입률 삼분위)
    s["구간"] = pd.qcut(s.sim_rate, 3, labels=["하위 1/3", "중위 1/3", "상위 1/3"])
    rows = []
    for b, g in s.groupby("구간", observed=True):
        m, se = g.cpi.mean(), g.cpi.std() / np.sqrt(len(g))
        h = stats.t.ppf(0.975, len(g) - 1) * se
        rows.append({"구간": b, "n": len(g), "투입률 범위": f"{g.sim_rate.min():.0%}~{g.sim_rate.max():.0%}",
                     "평균 CPI": m, "95% CI 하한": m - h, "95% CI 상한": m + h})
    bins = pd.DataFrame(rows).set_index("구간")
    lines += ["## 5. 구간 분석 (탐색 1, 투입률 삼분위)", "", md(bins, 3), ""]

    # 6) 핵심 직책 분석
    s["핵심직책 유사경험"] = pd.cut(s.key_sim_count, [-1, 1, 2, 4], labels=["0~1명", "2명", "3~4명"])
    key = s.groupby("핵심직책 유사경험", observed=True).agg(n=("cpi", "size"), 평균CPI=("cpi", "mean"))
    lines += ["## 6. 핵심 직책 분석 (탐색 2)", "", md(key, 3), ""]

    # 그림
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
    for c, g in s.groupby("cluster"):
        ax[0].scatter(g.sim_rate * 100, g.cpi, label=f"군집{c}: {prof.loc[c, '이름']}", s=28, alpha=0.8)
    ax[0].set_xlabel("유사경험 투입률(%, 인월 기준)")
    ax[0].set_ylabel("준공 CPI")
    ax[0].legend(fontsize=7)
    ax[0].set_title("투입률과 준공 CPI (군집별)")
    ax[1].errorbar(range(3), bins["평균 CPI"], yerr=bins["평균 CPI"] - bins["95% CI 하한"], fmt="o", capsize=5)
    ax[1].set_xticks(range(3), [f"{i}\n{r}" for i, r in zip(bins.index, bins["투입률 범위"])])
    ax[1].set_ylabel("평균 준공 CPI (95% CI)")
    ax[1].set_title("투입률 삼분위별 평균 CPI")
    fig.tight_layout()
    fig.savefig(FIG / "part1_overview.png", dpi=160)

    (OUT / "part1_results.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
