"""'분석 결과' 화면용: 1부 분석(02·03 스크립트)과 2부 백테스트(05)가 만든 output/*.md·csv를 읽어 표로 돌려준다.

화면이 보고한 숫자와 같은 값을 보여 주도록 결과 파일을 그대로 읽는다(분석을 앱에서 다시 돌리지 않는다: 시뮬레이션 3,000회는 무겁다).
결과 파일은 src/02_part1_analysis.py·03_simulation.py·05_backtest.py·06_power_by_n.py가 만든 마크다운이며, 표 모양이 바뀌면 tests/test_results_view.py가 알린다.
2026-12-14 사용자 요청('결과는 웹앱에서 직접 볼 수 있게')으로 추가.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "output"
DATA = ROOT / "data"
Z95 = 1.959964

# 1부 군집 이름(화면용). 결과 파일의 이름은 1부 원래 상품 라벨(가스·LNG 등)을 쓰므로, 화면에서는 규모·지역·발주처 특징으로 부른다.
CLUSTER_NAMES = {1: "군집 1 · 해외 대형", 2: "군집 2 · 국내 민간 중형", 3: "군집 3 · 국내 공공 소형"}


def md_tables(text: str) -> list[tuple[str, pd.DataFrame]]:
    """마크다운의 표를 순서대로 (바로 위 제목, 표) 목록으로. 값은 글자 그대로(앞뒤 공백 제거)."""
    out, head, rows = [], "", []

    def flush():
        if len(rows) >= 2:
            cols = rows[0]
            body = [r for r in rows[2:]] if set("".join(rows[1])) <= set("-: ") else rows[1:]
            out.append((head, pd.DataFrame(body, columns=cols)))

    for line in text.splitlines():
        s = line.strip()
        if s.startswith("|"):
            rows.append([c.strip() for c in s.strip("|").split("|")])
            continue
        if rows:
            flush()
            rows = []
        if s.startswith("#"):
            head = s.lstrip("#").strip()
    if rows:
        flush()
    return out


def table(tables: list[tuple[str, pd.DataFrame]], heading_part: str, nth: int = 0) -> pd.DataFrame:
    """제목에 heading_part가 들어간 nth번째 표."""
    hits = [t for h, t in tables if heading_part in h]
    if len(hits) <= nth:
        raise KeyError(f"표를 찾지 못함: {heading_part} ({nth})")
    return hits[nth].copy()


def num(s) -> float:
    """'56.2% (±3.1%)', '+0.028', '-3.0596' → 숫자. %는 떼고 그대로(56.2)."""
    m = re.search(r"[-+]?\d[\d,]*\.?\d*", str(s))
    if not m:
        raise ValueError(f"숫자 없음: {s}")
    return float(m.group(0).replace(",", ""))


@dataclass
class Part1:
    desc: pd.DataFrame
    clusters: pd.DataFrame
    within: pd.DataFrame
    within_note: str
    reg: pd.DataFrame            # 변수·계수·SE·t·p·95% 하한·상한
    r2: float
    sd_pp: float                 # 투입률 1표준편차(%p)
    cpi_per_sd: float            # 1SD당 CPI 변화(%)
    vif: pd.DataFrame
    models: pd.DataFrame         # 모형·계수·SE·R²·하한·상한
    delay: pd.DataFrame
    tertile: pd.DataFrame
    keyrole: pd.DataFrame
    n: int = 80
    df_resid: int = 73


@dataclass
class Sim:
    table: pd.DataFrame
    within: pd.DataFrame
    sealed: str


@dataclass
class Power:
    table: pd.DataFrame          # 표본(건)·검출률·거짓 판정(문자 그대로) + 숫자 열(…(%))
    n80: int                     # 큰 효과를 80% 이상 검출하는 가장 작은 표본


@dataclass
class Backtest:
    weights: pd.DataFrame
    projects: pd.DataFrame
    jobs: pd.DataFrame
    cpi_text: str
    cpi_pct: float
    cpi_lo: float
    cpi_hi: float
    check_text: str
    cautions: list[str] = field(default_factory=list)


def load_part1(path: Path = OUT / "part1_results.md") -> Part1:
    text = path.read_text(encoding="utf-8")
    T = md_tables(text)
    reg = table(T, "통제 회귀").rename(columns={"": "변수", "표준오차(HC3)": "SE"})
    reg["계수"], reg["SE"], reg["t"] = reg["계수"].map(num), reg["SE"].map(num), reg["t"].map(num)
    n = int(num(re.search(r"n=(\d+)", text).group(1)))
    dfr = n - len(reg)
    reg["p"] = [2 * stats.t.sf(abs(t), dfr) for t in reg["t"]]
    reg["하한"], reg["상한"] = reg["계수"] - Z95 * reg["SE"], reg["계수"] + Z95 * reg["SE"]
    m = re.search(r"R² = ([\d.]+)\. 투입률 1표준편차\(([\d.]+)%p\)당 CPI 약 ([+-][\d.]+)% 변화", text)
    models = table(T, "모형 비교").rename(columns={"투입률(z) 계수": "계수", "표준오차": "SE"})
    for c in ("계수", "SE", "R²"):
        models[c] = models[c].map(num)
    models["하한"], models["상한"] = models["계수"] - Z95 * models["SE"], models["계수"] + Z95 * models["SE"]
    within_note = re.search(r"군집 크기로 가중한[^\n]+", text).group(0).strip()
    return Part1(desc=table(T, "기술통계").rename(columns={"": "변수"}), clusters=table(T, "프로젝트 군집화", 1),
                 within=table(T, "군집 안 집단 비교"), within_note=within_note, reg=reg,
                 r2=float(m.group(1)), sd_pp=float(m.group(2)), cpi_per_sd=float(m.group(3)),
                 vif=table(T, "VIF").rename(columns={"": "변수"}), models=models,
                 delay=table(T, "공기지연율").rename(columns={"": "변수"}), tertile=table(T, "구간 분석"),
                 keyrole=table(T, "핵심 직책 분석"), n=n, df_resid=dfr)


def load_sim(path: Path = OUT / "part1_simulation.md") -> Sim:
    text = path.read_text(encoding="utf-8")
    T = md_tables(text)
    sim = table(T, "시뮬레이션 결과")
    sim["유의 판정(%)"] = sim["유의 판정 비율"].map(num)
    sim["오차(±%p)"] = [num(re.search(r"±([\d.]+)", s).group(1)) if "±" in s else math.nan for s in sim["유의 판정 비율"]]
    sealed = re.search(r"본 분석 데이터에 넣은 시나리오: \*\*(.+?)\*\*", text).group(1)
    return Sim(table=sim, within=table(T, "군집 안 집단 비교"), sealed=sealed)


def load_power(path: Path = OUT / "part1_power_by_n.md") -> Power:
    """06 보충 시뮬레이션(표본 크기별 검출률). 본 분석 80건은 그대로 두고 n만 바꾼 모의 실험."""
    t = table(md_tables(path.read_text(encoding="utf-8")), "표본 크기별")
    for c in ("큰 효과 검출률", "작은 효과 검출률", "효과 0 거짓 판정 · 주모형", "효과 0 거짓 판정 · 통제 없음"):
        t[c + "(%)"] = t[c].map(num)
    t["표본"] = t["표본(건)"].map(lambda s: int(num(s)))
    hit = t[t["큰 효과 검출률(%)"] >= 80]
    return Power(table=t, n80=int(hit["표본"].min()) if len(hit) else 0)


def load_backtest(path: Path = OUT / "part2_backtest.md") -> Backtest:
    text = path.read_text(encoding="utf-8")
    T = md_tables(text)
    m = re.search(r"환산 CPI 변화 ([+-][\d.]+)% \(계수 95% 구간 ([+-]?[\d.]+)% ~ ([+-][\d.]+)%\)", text)
    pr = pd.read_csv(path.with_name("part2_backtest_projects.csv"))
    jb = pd.read_csv(path.with_name("part2_backtest_jobs.csv"))
    caut = text.split("## 7. 해석할 때 주의", 1)[1] if "## 7. 해석할 때 주의" in text else ""
    check = re.search(r"평균 절대 차이 [^\n]+", text)
    return Backtest(weights=table(T, "2. 결과"), projects=pr, jobs=jb, cpi_text=m.group(0),
                    cpi_pct=float(m.group(1)), cpi_lo=float(m.group(2)), cpi_hi=float(m.group(3)),
                    check_text=check.group(0) if check else "",
                    cautions=[ln.strip()[2:] for ln in caut.splitlines() if ln.strip().startswith("- ")])


def scatter_data() -> pd.DataFrame:
    """1부 분석 표본 80건: 유사경험 투입률·준공 CPI·군집(산점도용)."""
    p = pd.read_csv(DATA / "projects.csv")
    cl = pd.read_csv(DATA / "project_clusters.csv")
    s = p[p["analysis_sample"].astype(str) == "True"].merge(cl, on="project_id")
    s["cluster_name"] = s["cluster"].map(CLUSTER_NAMES)
    return s[["project_id", "start_month", "sim_rate", "cpi", "cluster", "cluster_name", "contract_eok", "overseas"]]


def pct_from_log(b: float) -> float:
    """log CPI 계수 → CPI 변화(%)."""
    return (math.exp(b) - 1) * 100
