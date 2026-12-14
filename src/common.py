"""공통 상수와 함수: 직무 체계, 유사경험 판정, Gower 거리, OLS(HC3), VIF."""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "output"
FIG = OUT / "figures"

JOBS = {
    "사업": ["사업"],
    "공사": ["토목", "건축", "기계", "배관", "전기", "제어"],
    "설계": ["토목", "건축", "구조", "공정", "기계", "배관", "설비", "전기", "제어"],
}
# 인력(사람) 직군 구성. 2026-12-10: 소규모 현장의 사업 비중을 25%까지 높이면서(group_shares) 사업 인력이 모자라 충원율이 73%로
# 떨어져, 사업 16 → 21%, 공사 56 → 51%로 바꿨다(합 1,700명 그대로; 사람마다 뽑는 난수 수가 같아 프로젝트 속성은 바뀌지 않는다).
GROUP_SHARE = {"사업": 0.21, "공사": 0.51, "설계": 0.28}
HEADCOUNT = 1700

PRODUCTS = ["석유화학", "정유", "가스·LNG", "발전", "산업설비", "인프라"]
DOMESTIC = ["수도권", "충청권", "호남권", "영남권", "강원·제주"]
OVERSEAS = ["사우디", "UAE", "카타르", "베트남", "인도네시아"]
KEY_ROLES = ["PM", "공무팀장", "공사팀장", "EM"]

# 인력 투입 규모 규칙(계획 인원·직군 비중·투입 구간)은 src/staffing_rule.py (1부 생성기와 2부 운영 데이터가 같이 쓴다)

SD_LOG_CPI = 0.07          # 시나리오 효과의 단위: 투입률 1표준편차당 log CPI 표준편차 배수
SCENARIOS = {"효과 0": 0.0, "작은 효과": 0.15, "큰 효과": 0.30}
ANALYSIS_N = 80            # 최근 10년 준공 프로젝트 수
END_MONTH = 2025 * 12 + 11  # 2025년 12월 (월 인덱스 = 연도*12 + 월-1)


def month_to_year(m):
    return m // 12


def match_count(a, b):
    """두 프로젝트의 상품·발주처·지역 일치 개수 (0~3)."""
    return int(a["product"] == b["product"]) + int(a["client"] == b["client"]) + int(a["region"] == b["region"])


def gower_distance(df, cat_cols, num_cols):
    """범주형·수치형이 섞인 자료의 Gower 거리 행렬 (Gower, 1971)."""
    n = len(df)
    total = np.zeros((n, n))
    for c in cat_cols:
        v = df[c].to_numpy()
        total += (v[:, None] != v[None, :]).astype(float)
    for c in num_cols:
        v = df[c].to_numpy(dtype=float)
        rng = v.max() - v.min()
        total += np.abs(v[:, None] - v[None, :]) / (rng if rng > 0 else 1.0)
    return total / (len(cat_cols) + len(num_cols))


def ols_hc3(y, X, names):
    """절편 포함 OLS와 HC3 강건 표준오차. X는 절편 없는 설명변수 행렬."""
    X = np.column_stack([np.ones(len(y)), X])
    names = ["절편"] + list(names)
    XtX_inv = np.linalg.inv(X.T @ X)
    beta = XtX_inv @ X.T @ y
    resid = y - X @ beta
    h = np.einsum("ij,jk,ik->i", X, XtX_inv, X)
    meat = X.T @ (X * (resid / (1 - h))[:, None] ** 2)
    se = np.sqrt(np.diag(XtX_inv @ meat @ XtX_inv))
    r2 = 1 - resid.var() / y.var()
    return pd.DataFrame({"계수": beta, "표준오차(HC3)": se, "t": beta / se}, index=names), r2


def vif(X, names):
    out = {}
    for i, name in enumerate(names):
        others = np.delete(X, i, axis=1)
        A = np.column_stack([np.ones(len(X)), others])
        coef, *_ = np.linalg.lstsq(A, X[:, i], rcond=None)
        r2 = 1 - ((X[:, i] - A @ coef) ** 2).sum() / ((X[:, i] - X[:, i].mean()) ** 2).sum()
        out[name] = 1 / (1 - r2) if r2 < 1 else np.inf
    return pd.Series(out, name="VIF")


def zscore(v):
    v = np.asarray(v, dtype=float)
    return (v - v.mean()) / v.std()


def simulate_outcomes(p, beta_std, rng):
    """분석 표본(준공 프로젝트)의 준공 CPI와 공기지연율을 생성한다.

    beta_std는 투입률 1표준편차당 log CPI 변화를 SD_LOG_CPI 단위로 나타낸 참 효과다.
    과거 평가·경력·난이도·규모·해외 여부·자재가 급등기(2020~2021 착수)도 성과에 영향을 준다.
    """
    signal = (
        beta_std * zscore(p["sim_rate"])
        + 0.30 * zscore(p["team_rating"])
        + 0.15 * zscore(p["team_tenure"])
        - 0.20 * zscore(p["difficulty"])
        - 0.15 * zscore(np.log(p["contract_eok"]))
        - 0.30 * p["overseas"].to_numpy(dtype=float)
        - 0.50 * p["start_year"].isin([2020, 2021]).to_numpy(dtype=float)
    )
    noise = rng.normal(0, 0.85, len(p))
    log_cpi = np.log(0.98) + SD_LOG_CPI * (signal + noise)
    delay = np.clip(8 - 4 * (signal + noise) + rng.normal(0, 6, len(p)), -5, None)
    return log_cpi, np.exp(log_cpi), delay
