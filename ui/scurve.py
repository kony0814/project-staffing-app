"""예정 프로젝트 인력 투입 S-curve(누적 M/M)와 월별 투입 인원(직군별 쌓은 막대). Altair(Vega-Lite).

색: 직군 사업·설계·공사 = dataviz 기준 팔레트 1~3번(주황 #f47230·청록 #00b894·파랑 #257de0, 모든 쌍 검사 통과, 2026-12-09 사용자 요청으로 변경).
    면은 반투명, 경계는 같은 색 2px 선(큰 면이 진하게 뭉치지 않게). 주황·청록은 흰 바탕 대비가 낮아 범례·툴팁·공종별 소요 표로 보완.
S-curve 선: 계획 = 회색 점선(기준), 확보(확정 후속 배정 + 이번 선택) = 파랑 실선. 축은 하나(M/M)만 쓴다.
"""
from __future__ import annotations

import altair as alt
import pandas as pd

GROUP_COLORS = {"사업": "#f47230", "설계": "#00b894", "공사": "#257de0"}
PLAN, SECURED = "계획", "확보(확정+선택)"
LINE_COLORS = {PLAN: "#8a96ab", SECURED: "#2a73d0"}
AXIS = dict(labelColor="#5B6B82", titleColor="#5B6B82", labelFontSize=12, titleFontSize=12, domainColor="#DDE3EC",
            tickColor="#DDE3EC", gridColor="#EEF1F5")


def _dt(m: int) -> pd.Timestamp:
    return pd.Timestamp(year=int(m) // 12, month=int(m) % 12 + 1, day=1)


def _x(domain, show_labels: bool = True) -> alt.X:
    """두 차트가 같은 시간축을 쓰도록 x 범위를 고정한다(월 첫날 기준)."""
    return alt.X("date:T", scale=alt.Scale(domain=domain),
                 axis=alt.Axis(format="%y.%m", title=None, grid=False, labels=show_labels, tickCount=8, **AXIS))


def s_curve(curve: pd.DataFrame, height: int = 210) -> alt.LayerChart:
    """누적 M/M S-curve. 마우스를 올리면 세로선과 그 달 값(계획·확보·확보율)을 보여 준다."""
    d = curve.assign(date=curve["month"].map(_dt))
    total = float(d["plan_cum"].iloc[-1]) or 1.0
    d["plan_pct"] = d["plan_cum"] / total
    d["sec_pct"] = d["secured_cum"] / d["plan_cum"].where(d["plan_cum"] > 0, 1)
    d["mm"] = d["plan_cum"]                       # 마우스 잡이용 보이지 않는 점(선과 같은 y 필드를 써야 축이 하나로 합쳐진다)
    domain = [_dt(d["month"].min()).isoformat(), _dt(d["month"].max()).isoformat()]
    long = pd.concat([d[["date", "plan_cum"]].rename(columns={"plan_cum": "mm"}).assign(series=PLAN),
                      d[["date", "secured_cum"]].rename(columns={"secured_cum": "mm"}).assign(series=SECURED)])
    # 범례는 차트 위 HTML 범례(legend_html)로 그린다: Streamlit 차트 테마의 범례가 자리를 많이 차지해 그림이 눌린다
    color = alt.Color("series:N", scale=alt.Scale(domain=list(LINE_COLORS), range=list(LINE_COLORS.values())), legend=None)
    dash = alt.StrokeDash("series:N", scale=alt.Scale(domain=list(LINE_COLORS), range=[[5, 3], [1, 0]]), legend=None)
    # 세로로 돌린 축 제목(누적 M/M)은 한글이 옆으로 누워 읽기 어렵다 → 축 제목은 빼고 차트 위 범례 줄 끝에 단위를 적는다
    y = alt.Y("mm:Q", title=None, axis=alt.Axis(format=",.0f", tickCount=4, **AXIS))
    base = alt.Chart(long).encode(x=_x(domain), y=y, color=color)
    lines = base.mark_line(strokeWidth=2).encode(strokeDash=dash)
    hover = alt.selection_point(fields=["date"], on="pointerover", empty=False, clear="pointerout")
    tips = [alt.Tooltip("date:T", title="월", format="%Y-%m"),
            alt.Tooltip("plan_cum:Q", title="계획 누적 M/M", format=",.0f"),
            alt.Tooltip("secured_cum:Q", title="확보 누적 M/M", format=",.0f"),
            alt.Tooltip("plan_pct:Q", title="계획 진도(누적)", format=".0%"),
            alt.Tooltip("sec_pct:Q", title="확보율(계획 대비)", format=".0%")]
    # 달마다 그림 전체 높이를 덮는 보이지 않는 띠(폭 = 한 달 칸 정도). 그림 어디에 마우스를 올려도 그 달이 잡히고 툴팁이 뜬다.
    band = max(6.0, 720.0 / max(1, len(d)))
    sel = (alt.Chart(d).mark_rule(strokeWidth=band, opacity=0.001)
           .encode(x=_x(domain), tooltip=tips).add_params(hover))
    rule = alt.Chart(d).mark_rule(color="#94A3B8", strokeWidth=1).encode(x=_x(domain), tooltip=tips).transform_filter(hover)
    pts = base.mark_point(size=60, filled=True, stroke="#fff", strokeWidth=2).encode(
        opacity=alt.condition(hover, alt.value(1), alt.value(0)))
    last = long[long["date"] == long["date"].max()].copy()
    last["label"] = [f"{s} {v:,.0f}" for s, v in zip(last["series"], last["mm"])]
    labels = (alt.Chart(last).mark_text(align="right", dx=-4, dy=-8, fontSize=11, fontWeight=600, color="#334155")
              .encode(x=_x(domain), y="mm:Q", text="label:N"))
    return (alt.layer(lines, sel, rule, pts, labels).properties(height=height, background="transparent")
            .configure_view(stroke=None))


def monthly_bars(monthly: pd.DataFrame, months: list[int], height: int = 120) -> alt.Chart:
    """월별 계획 투입 인원(직군별 쌓은 면적 = 인력 투입 히스토그램). 마우스를 올리면 그 달 직군별 인원."""
    d = monthly.assign(date=monthly["month"].map(_dt))
    # 쌓기 순서를 고정하고 빈 달은 0으로 채워 면적이 끊기지 않게 한다
    order = [g for g in GROUP_COLORS if g in set(d["group"])]
    full = pd.MultiIndex.from_product([sorted(set(months)), order], names=["month", "group"])
    d = (d.groupby(["month", "group"])["plan"].sum().reindex(full, fill_value=0.0).reset_index())
    d["date"] = d["month"].map(_dt)
    d["group_order"] = d["group"].map({g: i for i, g in enumerate(order)})
    domain = [_dt(min(months)).isoformat(), _dt(max(months)).isoformat()]
    color = alt.Color("group:N", scale=alt.Scale(domain=order, range=[GROUP_COLORS[g] for g in order]), legend=None)
    # 면은 옅게(dataviz: 면은 색 씻김 정도, 진한 덩어리 금지), 경계는 같은 색 2px 선이 직군을 구분한다
    return (alt.Chart(d).mark_area(fillOpacity=0.18, line={"strokeWidth": 2}, interpolate="monotone")
            .encode(x=_x(domain), y=alt.Y("plan:Q", stack="zero", title=None,
                                          axis=alt.Axis(tickCount=3, format=",.0f", **AXIS)),
                    color=color, order=alt.Order("group_order:Q"),
                    tooltip=[alt.Tooltip("date:T", title="월", format="%Y-%m"), alt.Tooltip("group:N", title="직군"),
                             alt.Tooltip("plan:Q", title="계획 인원", format=",.1f")])
            .properties(height=height, background="transparent").configure_view(stroke=None))


def legend_items_scurve() -> list[tuple[str, str]]:
    return [(LINE_COLORS[PLAN], "계획(점선)"), (LINE_COLORS[SECURED], "확보(확정+선택)")]


def legend_items_groups(groups) -> list[tuple[str, str]]:
    return [(GROUP_COLORS[g], g) for g in GROUP_COLORS if g in set(groups)]
