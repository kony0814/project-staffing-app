"""'분석 결과' 화면 차트(Altair, S-curve와 같은 축 모양). dataviz 규칙:
- 군집 3색 = 기준 팔레트 범주 1~3번(파랑 #257de0 · 주황 #f47230 · 청록 #00b894), validate_palette.js 전 쌍 통과
  (대비 경고 → 모양(원·네모·세모)을 함께 쓰고 범례·군집 표를 둔다).
- 한 계열 강조 차트(계수·백테스트)는 강조 하나만 파랑, 나머지는 회색. 축 하나, 실선 기준선, 세로 축 제목 없음(범례 줄에 단위).
- 점에는 보이지 않는 큰 점을 겹쳐 마우스를 올리기 쉽게 한다(작은 점을 정확히 맞추지 않아도 툴팁).
"""
from __future__ import annotations

import altair as alt
import pandas as pd

from ui.scurve import AXIS

CL_COLORS = {"군집 1 · 해외 대형": "#257de0", "군집 2 · 국내 민간 중형": "#f47230", "군집 3 · 국내 공공 소형": "#00b894"}
CL_SHAPES = ["circle", "square", "triangle-up"]
EMPH, MUTE, LIGHT, REFC = "#257de0", "#5B6B82", "#AEB8C7", "#94A3B8"
BT_COLORS = {"무작위 가용": LIGHT, "실제 팀": MUTE, "추천 팀": EMPH}


def _cfg(ch, height: int):
    return ch.properties(height=height, background="transparent").configure_view(stroke=None)


def scatter(d: pd.DataFrame, height: int = 300):
    """유사경험 투입률(%) × 준공 CPI, 군집별 색·모양 + 군집 안 단순 추세선 + CPI 1.0 기준선."""
    d = d.assign(rate=d["sim_rate"] * 100)
    names = list(CL_COLORS)
    color = alt.Color("cluster_name:N", scale=alt.Scale(domain=names, range=list(CL_COLORS.values())), legend=None)
    shape = alt.Shape("cluster_name:N", scale=alt.Scale(domain=names, range=CL_SHAPES), legend=None)
    x = alt.X("rate:Q", title="유사경험 투입률(%)", scale=alt.Scale(domain=[0, 100]), axis=alt.Axis(tickCount=6, **AXIS))
    y = alt.Y("cpi:Q", title=None, scale=alt.Scale(domain=[0.80, 1.16], zero=False), axis=alt.Axis(format=".2f", tickCount=5, **AXIS))
    tips = [alt.Tooltip("name:N", title="프로젝트"), alt.Tooltip("cluster_name:N", title="군집"),
            alt.Tooltip("rate:Q", title="유사경험 투입률(%)", format=".0f"), alt.Tooltip("cpi:Q", title="준공 CPI", format=".3f"),
            alt.Tooltip("contract_eok:Q", title="계약금액(억)", format=",.0f")]
    base = alt.Chart(d).encode(x=x, y=y)
    ref = alt.Chart(pd.DataFrame({"cpi": [1.0]})).mark_rule(color=REFC, strokeWidth=1).encode(y="cpi:Q")
    ref_t = (alt.Chart(pd.DataFrame({"cpi": [1.0], "rate": [100], "t": ["CPI 1.0 = 예산대로"]}))
             .mark_text(align="right", dy=-6, fontSize=11, color="#5B6B82").encode(x="rate:Q", y="cpi:Q", text="t:N"))
    trend = (alt.Chart(d).transform_regression("rate", "cpi", groupby=["cluster_name"], extent=[0, 95])
             .mark_line(strokeWidth=2, opacity=0.85).encode(x="rate:Q", y="cpi:Q", color=color))
    pts = base.mark_point(filled=True, size=70, opacity=0.9, stroke="#fff", strokeWidth=1.5).encode(color=color, shape=shape)
    hit = base.mark_point(size=500, opacity=0.001).encode(tooltip=tips)
    return _cfg(alt.layer(ref, ref_t, trend, pts, hit), height)


def ci_rows(d: pd.DataFrame, label: str, est: str, lo: str, hi: str, emph: str | None = None,
            fmt: str = "+.1f", unit: str = "%", zero: float | None = 0.0, height: int | None = None, text_fmt=None):
    """행마다 점(추정값) + 가로 구간(95%). emph 행만 파랑, 나머지 회색. zero = 기준선(없으면 None)."""
    d = d.copy()
    d["_c"] = ["강조" if (emph is not None and r == emph) else "기타" for r in d[label]]
    d["_t"] = [text_fmt(r) if text_fmt else f"{r[est]:{fmt}}{unit}  [{r[lo]:{fmt}}, {r[hi]:{fmt}}]" for _, r in d.iterrows()]
    order = list(d[label])
    y = alt.Y(f"{label}:N", sort=order, title=None, axis=alt.Axis(labelLimit=180, ticks=False, domain=False, **{k: v for k, v in AXIS.items() if k not in ("domainColor", "tickColor")}))
    lo_v = min(d[lo].min(), zero) if zero is not None else d[lo].min()
    hi_v = max(d[hi].max(), zero) if zero is not None else d[hi].max()
    w = hi_v - lo_v
    xs = alt.Scale(domain=[lo_v - w * 0.08, hi_v + w * 0.6], nice=False)          # 오른쪽 여백 = 구간 옆 글자 자리
    ax = alt.Axis(tickCount=5, **AXIS)
    color = alt.Color("_c:N", scale=alt.Scale(domain=["강조", "기타"], range=[EMPH, MUTE]), legend=None)
    f = fmt.lstrip("+")
    tips = [alt.Tooltip(f"{label}:N", title="항목"), alt.Tooltip(f"{est}:Q", title="추정", format=f),
            alt.Tooltip(f"{lo}:Q", title="95% 하한", format=f), alt.Tooltip(f"{hi}:Q", title="95% 상한", format=f)]
    base = alt.Chart(d).encode(y=y)
    layers = []
    if zero is not None:
        layers.append(alt.Chart(pd.DataFrame({"z": [zero]})).mark_rule(color=REFC, strokeWidth=1)
                      .encode(x=alt.X("z:Q", scale=xs, title=None, axis=ax)))
    layers += [base.mark_rule(strokeWidth=2).encode(x=alt.X(f"{lo}:Q", scale=xs, title=None, axis=ax), x2=f"{hi}:Q", color=color),
               base.mark_point(filled=True, size=80, stroke="#fff", strokeWidth=2, opacity=1)
               .encode(x=alt.X(f"{est}:Q", scale=xs, title=None, axis=ax), color=color),
               base.mark_text(align="left", dx=8, fontSize=11.5, color="#334155")
               .encode(x=alt.X(f"{hi}:Q", scale=xs, title=None, axis=ax), text="_t:N"),
               base.mark_rule(strokeWidth=22, opacity=0.001)
               .encode(x=alt.X(f"{lo}:Q", scale=xs, title=None, axis=ax), x2=f"{hi}:Q", tooltip=tips)]
    return _cfg(alt.layer(*layers), height or max(110, 38 * len(d) + 30))


def dumbbell(d: pd.DataFrame, height: int | None = None):
    """프로젝트별 유사경험 투입률(%): 무작위 가용(옅은 회색) · 실제 팀(회색) → 추천 팀(파랑), 실제~추천을 선으로 잇는다."""
    d = d.copy()
    order = list(d["name"])
    long = pd.concat([d[["name", c]].rename(columns={c: "v"}).assign(series=s)
                      for c, s in (("x_rand", "무작위 가용"), ("x_actual", "실제 팀"), ("x_rec", "추천 팀"))])
    long["v"] = long["v"] * 100
    y = alt.Y("name:N", sort=order, title=None, axis=alt.Axis(labelLimit=200, ticks=False, domain=False,
                                                               **{k: v for k, v in AXIS.items() if k not in ("domainColor", "tickColor")}))
    x = alt.X("v:Q", title="유사경험 투입률(%)", scale=alt.Scale(domain=[0, 100]), axis=alt.Axis(tickCount=6, **AXIS))
    color = alt.Color("series:N", scale=alt.Scale(domain=list(BT_COLORS), range=list(BT_COLORS.values())), legend=None)
    link = (alt.Chart(d.assign(a=d["x_actual"] * 100, r=d["x_rec"] * 100))
            .mark_rule(color="#C9D2DF", strokeWidth=2).encode(y=y, x=alt.X("a:Q", scale=alt.Scale(domain=[0, 100])), x2="r:Q"))
    pts = alt.Chart(long).mark_point(filled=True, size=75, stroke="#fff", strokeWidth=2, opacity=1).encode(y=y, x=x, color=color)
    tip_d = d.assign(a=d["x_actual"] * 100, r=d["x_rec"] * 100, q=d["x_rand"] * 100, dl=d["delta"] * 100)
    tips = [alt.Tooltip("name:N", title="프로젝트"), alt.Tooltip("start:N", title="착수"), alt.Tooltip("team:Q", title="팀 인원"),
            alt.Tooltip("a:Q", title="실제 팀(%)", format=".0f"), alt.Tooltip("r:Q", title="추천 팀(%)", format=".0f"),
            alt.Tooltip("q:Q", title="무작위 가용(%)", format=".0f"), alt.Tooltip("dl:Q", title="추천−실제(%p)", format="+.0f")]
    hit = alt.Chart(tip_d).mark_rule(strokeWidth=24, opacity=0.001).encode(
        y=y, x=alt.X("q:Q", scale=alt.Scale(domain=[0, 100])), x2="r:Q", tooltip=tips)
    return _cfg(alt.layer(link, pts, hit), height or 26 * len(d) + 40)
