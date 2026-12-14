"""화면 공통: 데이터 로딩, 스타일, HTML 조각(페이지 머리·핵심 숫자·지표 카드·패널 제목·막대·간트)."""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import ops_views as ov  # noqa: E402
import person_profiles as PP  # noqa: E402
import recommender as rc  # noqa: E402

DATA_DIR = ROOT / "data_ops"
AS_OF = rc.to_month(2026, 12)
HORIZON = ov.HORIZON

# 직무 순서: 사업, 공사 총괄(공사팀장), 공사 공종(토목·건축·기계·배관·전기·제어), 설계 총괄(EM), 설계 공종(9).
# 총괄 직무는 공종이 없다: 공사팀장·EM은 프로젝트당 1명인 총괄 직책이다(2026-12-09 사용자 확정, src/ops_data.LEAD_JOB).
JOB_ORDER = (["사업", "공사 총괄"] + [f"공사-{x}" for x in ("토목", "건축", "기계", "배관", "전기", "제어")]
             + ["설계 총괄"] + [f"설계-{x}" for x in ("토목", "구조", "건축", "공정", "기계", "배관", "설비", "전기", "제어")])
GROUP_OF_JOB = {j: ("사업" if j == "사업" else j.replace(" ", "-").split("-")[0]) for j in JOB_ORDER}


def sort_jobs(df: pd.DataFrame, col: str = "job") -> pd.DataFrame:
    """직무 순서(JOB_ORDER)대로 정렬한다. 직무를 나열하는 표·목록은 이 순서로 고정한다(2026-12-11 사용자 요청:
    인력 현황판 직무별 가동, 수급 화면 직무표). 목록에 없는 직무는 맨 뒤."""
    o = {j: i for i, j in enumerate(JOB_ORDER)}
    return df.assign(_o=df[col].map(o).fillna(len(o))).sort_values(["_o", col], kind="stable").drop(columns="_o")
LEAD_JOBS = ("공사 총괄", "설계 총괄")
ROLE_ORDER = ["PM", "공무팀장", "FCE", "공사팀장", "SI", "SV", "EM", "LE", "AE"]
NAVY, BLUE, LBLUE, GRAY, RED, AMBER = "#1d3f73", "#2a73d0", "#6fa3e6", "#8a96ab", "#d94b45", "#d4a24a"
# 프로젝트 상태 색(간트): 진행 BLUE · 6개월 내 종료 AMBER · 예정 TEAL. dataviz 검사(모든 쌍, 흰 바탕) 통과.
# 예전 예정색(연파랑 #8fb3e8)은 종료 회색과 구분이 안 돼(일반 시력 ΔE 10.4 < 15) 바꿨다.
TEAL = "#00a888"
INK, INK2 = "#10233f", "#44546f"     # 진한 글자 / 보조 글자
# 기준선(간트의 기준월 등)은 중립색. 빨강은 부족·미충원 같은 경고에만 쓴다(dataviz: 상태색은 상태에만).
REF = "#334155"
INSIDE_AT = 60                       # 막대가 칸의 60% 이상일 때만 글자를 막대 안에 넣는다(좁으면 막대 끝 바깥)


@st.cache_resource(show_spinner="데이터를 읽는 중...")
def load_ops():
    data = rc.load_data(DATA_DIR)
    pos = pd.read_csv(DATA_DIR / "positions.csv")
    return data, pos


@st.cache_data(show_spinner=False)
def get_status(as_of: int, long_months: int) -> pd.DataFrame:
    data, _ = load_ops()
    return ov.person_status(data, as_of, long_months=long_months)


@st.cache_data(show_spinner=False)
def project_names() -> dict:
    data, _ = load_ops()
    return ov._names(data)


# 인력 가상 이름·사진(얼굴 일러스트) — 2026-12-14 사용자 요청. 표시 전용(추천·수급 계산에 쓰지 않음), src/person_profiles.py.
@st.cache_data(show_spinner=False)
def profiles() -> pd.DataFrame:
    data, _ = load_ops()
    pr = PP.load(DATA_DIR / "person_profiles.csv")
    p = data.people[["person_id", "group", "hire_month", "pre_career_years"]].merge(pr, on="person_id", how="left")
    p["name"] = p["name"].fillna("")
    p["look"] = p["look"].fillna("m")
    p["older"] = [PP.is_older(h, y) for h, y in zip(p["hire_month"], p["pre_career_years"])]
    return p.set_index("person_id")


@st.cache_data(show_spinner=False)
def succession_pool() -> pd.DataFrame:
    """승계 후보 풀(가상 연간 검증 통과자, src/succession_pool.py가 만든 data_ops/succession_pool.csv)."""
    return pd.read_csv(DATA_DIR / "succession_pool.csv", dtype={"person_id": str})


@st.cache_data(show_spinner=False)
def person_names() -> dict:
    return profiles()["name"].to_dict()


def person_label(pid) -> str:
    """'이름(사번)' — 안내 문구 등 글자로 사람을 적을 때."""
    nm = person_names().get(pid, "")
    return f"{nm}({pid})" if nm else str(pid)


def photo_uri(pid) -> str:
    """사번으로 정해지는 가상 얼굴 일러스트(data URI). 실제 인물 사진이 아니다."""
    pf = profiles()
    if pid not in pf.index:
        return ""
    r = pf.loc[pid]
    return PP.avatar_uri(str(pid), r["look"], r["group"], bool(r["older"]))


def month_label(m) -> str:
    return rc.month_label(m)


def short_month(m) -> str:
    """좁은 자리(그래프 축·간트 머리·막대 끝)의 짧은 월 표기: 2027-01 → '27.01'.
    2026-12-14 디자인 점검: 축마다 27-01·25-12·26.12·27.01로 섞여 있던 것을 수급표 머리글(사용자 요청 '27.01 착수') 방식으로 통일.
    표·상세의 날짜는 그대로 'YYYY-MM'(month_label)."""
    y, mo = month_label(m).split("-")
    return f"{y[2:]}.{mo}"


# 판정 기준 기본값(수급 화면 입력칸의 처음 값). 장기 인력 화면의 교대 여력 색도 같은 기준을 쓴다(2026-12-14 디자인 점검).
HIRE_AT, ROTATE_AT = 12, 5


def long_months_setting() -> int:
    return int(st.session_state.get("long_months", ov.LONG_RUN_MONTHS))


# ------------------------------------------------------------------ 스타일
# 2026-12-09 레이아웃 개편: 남색 띠 제목·이모지 카드 → 경로가 있는 페이지 머리, 흰 카드 패널, 핵심 숫자 1개(hero) + 보조 지표.
# 기본 색·글꼴(Pretendard)은 .streamlit/config.toml. 막대·간트 색은 위 상수(dataviz 검사 통과 값)를 그대로 쓴다.
# 2026-12-09 UX 검토: 작은 회색 글자(SOFT)를 흰 바탕 대비 4.5:1 이상으로 진하게(#6B7A90 4.4:1 → #5F6E84 5.2:1).
# 좁은 화면(1366px 노트북)에서 지표 이름이 '가…'처럼 잘리던 것 → 말줄임 대신 줄바꿈, 개요 줄·패널 줄은 폭에 따라 다시 배치.
LINE, SOFT, MUTED = "#E1E6EE", "#5F6E84", "#5B6B82"
PANEL_MIN = 320          # 같은 줄 패널의 최소 폭(px). 본문이 좁아 이보다 좁아지면 다음 줄로 내려간다
# 표(st.dataframe) 날짜 칸 폭: Pretendard 14px로 잰 가장 긴 값 + 칸 좌우 여백 16px.
# Pretendard 숫자는 글자마다 폭이 달라(0이 1보다 넓음) 실제 데이터의 최대값으로 정했다(2026-12-10).
PERIOD_W = 146           # 'YYYY-MM ~ YYYY-MM' 최대 '2026-03 ~ 2032-03' 129px
MONTH_W = 74             # 'YYYY-MM' 최대 57px


# 표 정렬(2026-12-10 사용자 요청 "가운데 정렬 우선"): 짧은 값(직무·직책·상태·날짜·숫자·배지)은 가운데,
# 길이가 제각각인 이름(프로젝트명 등)만 왼쪽(가운데면 줄마다 시작 위치가 달라 읽기 어렵다). HTML 표(mini_table·후보 표)도 같은 기준.
# st.dataframe은 머리글을 왼쪽에만 그릴 수 있어(Streamlit 1.68), 행 클릭·정렬이 필요 없는 표는 HTML 표(mini_table)로 바꿨다.
# st.dataframe으로 남은 것은 행을 클릭해 옆 상세를 보는 프로젝트 목록·인력 목록뿐이다(칸 값만 가운데, 머리글은 왼쪽).
def tcol(width: int | None = None, left: bool = False, **kw):
    """st.dataframe 글자 칸 설정. 기본 가운데 정렬, left=True면 왼쪽(긴 이름 칸)."""
    return st.column_config.TextColumn(width=width, alignment="left" if left else "center", **kw)


def ncol(width: int | None = None, **kw):
    """st.dataframe 숫자 칸 설정(가운데 정렬)."""
    return st.column_config.NumberColumn(width=width, alignment="center", **kw)


# 이름-값 칸(kv)의 12등분 격자 칸 수: n = 좁은 패널(기본 2칸 배치), w = 넓은 패널(640px 이상, 기본 4칸 배치)
KV_SPAN_N = " ".join(f".kv > div.n{i} {{grid-column:span {i};}}" for i in range(1, 13))
KV_SPAN_W = " ".join(f".kv > div.w{i} {{grid-column:span {i};}}" for i in range(1, 13))

# 추천 '공종별 소요 인원' 표(table.jrt) 칸 몫(%), 표를 감싼 .jrtw 폭(px) 이상일 때. 칸 순서: 직군·공종·투입 기간·계획·확정·요청·
# 배치 예정·미충원·충원율·핵심직책. 0 = 기본(1366px, 표 약 570px: 핵심직책 칸 136px에 '공사팀장 [후보 선정]' 약 134px이라 여유 없음)
JRT_W = {0: [6, 7, 16, 7, 7, 7, 7, 7, 12, 24],
         650: [7, 8, 16.5, 7.5, 7.5, 7.5, 7.5, 7.5, 12, 19],       # 1600px(표 약 720px): 핵심직책 172 → 136px
         800: [7, 8.5, 17, 7.7, 7.7, 7.7, 7.7, 7.7, 12, 17]}       # 1920px(표 약 835px): 핵심직책 158 → 142px
assert all(abs(sum(w) - 100) < 1e-6 for w in JRT_W.values())


def _jrt_css() -> str:
    out = []
    for mw, ws in JRT_W.items():
        rules = " ".join(f"table.jrt th.c{i} {{width:{w}%;}}" for i, w in enumerate(ws))
        out.append(rules if mw == 0 else f"@container (min-width: {mw}px) {{ {rules} }}")
    return "\n  ".join(out)


JRT_W_CSS = _jrt_css()

CSS = f"""
<style>
  .block-container {{padding-top: 1.7rem; padding-bottom: 3rem; padding-left: 3rem; padding-right: 3rem; max-width: 1480px;}}
  header[data-testid="stHeader"] {{background: transparent;}}
  .stSkillsNudge {{display: none !important;}}
  /* 패널이 든 열(st.columns): 최소 폭을 둬서 본문이 좁으면 3열 → 2열 → 1열로 줄바꿈(Streamlit 열은 flex-wrap: wrap) */
  [data-testid="stColumn"]:has(> [data-testid="stVerticalBlock"] > [data-testid="stLayoutWrapper"] > [class*="st-key-panel"])
      {{min-width: min(100%, {PANEL_MIN}px);}}

  /* 페이지 머리: 경로 · 제목 · 설명 | 기준 칩 */
  .ph {{display:flex; align-items:flex-end; justify-content:space-between; gap:24px; padding:0 0 16px 0; margin-bottom:14px;
        border-bottom:1px solid {LINE};}}
  .ph .crumb {{font-size:.78rem; color:{SOFT}; margin-bottom:6px; display:flex; align-items:center; gap:6px;}}
  .ph .crumb b {{color:#334155; font-weight:600;}}
  .ph .ttl {{font-size:1.7rem; font-weight:700; letter-spacing:-.025em; color:{INK}; line-height:1.25;}}
  .ph .desc {{font-size:.86rem; color:{MUTED}; margin-top:5px;}}
  .ph .meta {{display:flex; gap:8px; flex-wrap:wrap; justify-content:flex-end; padding-bottom:2px; flex-shrink:0;}}
  .chip {{display:inline-flex; align-items:center; gap:7px; height:30px; padding:0 12px; border:1px solid #DDE3EC; border-radius:999px;
          background:#fff; font-size:.78rem; color:#334155; font-weight:500; white-space:nowrap;}}
  .chip i {{width:6px; height:6px; border-radius:50%; background:#2563EB; display:inline-block;}}
  /* 같은 화면 아래 패널로 바로 가는 칩(추천 화면 '후보 선택으로 이동', 2026-12-14 디자인 점검) */
  a.chip.go {{color:#1D4ED8; border-color:#BFD3F6; background:#EEF4FF; font-weight:600; text-decoration:none; gap:5px;}}
  a.chip.go:hover {{background:#E0EBFF; border-color:#8FB0EC;}}
  a.chip.go:focus-visible {{outline:2px solid #2563EB; outline-offset:2px;}}
  .pt[id] {{scroll-margin-top:34px;}}     /* 바로 가기로 왔을 때 패널 윗선까지 보이게 */
  .notice {{display:flex; gap:8px; align-items:center; font-size:.78rem; color:#7A5B00; background:#FFFAEB; border:1px solid #F3E1A6;
            border-radius:8px; padding:7px 12px; margin:0 0 16px 0; line-height:1.5;}}
  .notice svg {{flex-shrink:0;}}
  .defs {{font-size:.8rem; color:#334155; background:#fff; border:1px solid {LINE}; border-radius:10px; padding:10px 14px;
          margin:-4px 0 16px 0; line-height:1.75;}}
  .defs b {{color:{INK}; font-weight:600;}} .defs .sep {{color:#C3CCD9; margin:0 8px;}}

  /* 개요 줄: 핵심 숫자 1개(hero) + 보조 지표 6개(3x2) + 주요 현황. 개요 줄 폭(컨테이너 쿼리)에 따라 다시 배치한다:
     넓으면 한 줄 3칸, 좁으면(1366px 노트북 등) 핵심 숫자+지표 한 줄 / 주요 현황은 아래 전체 폭, 더 좁으면 한 칸씩 */
  .ovw {{container-type:inline-size; margin-bottom:14px;}}
  /* 핵심 숫자·지표 카드를 조금씩 줄이고 오른쪽 요약 상자를 넓혔다(2026-12-11 사용자 요청: 주목할 프로젝트 한 항목이 3줄 → 2줄 이내).
     측정(1500~1920px, 세 현황판): 요약 항목 모두 2줄 이내, 지표 카드 보조 줄은 1줄 유지(예전 1.25fr 3fr 1.2fr: 1500~1600px에서 3줄 항목) */
  .ov {{display:grid; grid-template-columns:minmax(220px,1.05fr) 2.6fr minmax(280px,1.55fr); gap:12px;}}
  .tiles {{display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:12px;}}
  @container (max-width: 1100px) {{
    .ov {{grid-template-columns:minmax(230px,1fr) 2.6fr;}}
    .ov .ins {{grid-column:1 / -1;}}
    .ov .ins ul {{columns:2; column-gap:28px;}}
    .ov .ins li {{break-inside:avoid;}}
  }}
  @container (max-width: 720px) {{
    .ov {{grid-template-columns:1fr;}}
    .tiles {{grid-template-columns:repeat(2,minmax(0,1fr));}}
    .ov .ins ul {{columns:1;}}
  }}
  .tile {{background:#fff; border:1px solid {LINE}; border-radius:12px; padding:13px 16px; box-shadow:0 1px 2px rgba(15,27,45,.04);
          position:relative; min-width:0;}}
  .tile .lb {{font-size:.78rem; color:{MUTED}; font-weight:500; line-height:1.35; word-break:keep-all;}}
  .tile.warn .lb {{padding-right:64px;}}
  .tile .v {{font-size:1.6rem; font-weight:700; color:{INK}; letter-spacing:-.02em; line-height:1.2; margin-top:5px; white-space:nowrap;}}
  .tile .v small {{font-size:.82rem; color:#64748B; font-weight:500; margin-left:2px; letter-spacing:0;}}
  .tile .sb {{font-size:.74rem; color:{SOFT}; margin-top:3px; line-height:1.4; word-break:keep-all;}}
  .tile.warn .v {{color:#C2362F;}}
  .badge {{display:inline-flex; align-items:center; gap:4px; font-size:.68rem; font-weight:700; padding:2px 8px 2px 6px; border-radius:999px;
           white-space:nowrap;}}
  .badge.warn {{background:#FDECEA; color:#B42318;}}
  .tile .badge {{position:absolute; top:11px; right:12px;}}
  .hero {{background:linear-gradient(140deg,#0E2A55 0%,#1B4C92 100%); color:#fff; border-radius:12px; padding:18px 20px;
          display:flex; flex-direction:column; justify-content:space-between; box-shadow:0 6px 18px rgba(14,42,85,.18); min-width:0;
          position:relative; text-align:center;}}
  /* 핵심 숫자 가운데 정렬(2026-12-11 사용자 제안): 카드가 옆 지표 2줄 높이라 왼쪽 위에 몰리면 아래가 비어 보였다.
     제목·숫자·보조 줄을 막대 위 남는 공간의 가로·세로 가운데에. 경고 배지는 오른쪽 위 모서리, 막대 양끝 설명은 막대 양끝 그대로 */
  .hero > div:first-child {{flex:1; display:flex; flex-direction:column; justify-content:center;}}
  .hero .lb {{font-size:.84rem; color:#C3D3EA; font-weight:600; display:flex; justify-content:center; align-items:center; gap:8px;}}
  .hero .lb .badge {{position:absolute; top:14px; right:14px;}}
  /* 경고 배지가 있는 카드는 제목을 배지 줄 아래에서 시작한다(2026-12-14 디자인 점검: 1366px 장기 인력에서 배지가 제목을 가렸다.
     배지는 사용자가 정한 오른쪽 위 모서리 그대로) */
  .hero.flagged > div:first-child {{padding-top:24px;}}
  .hero .v {{font-size:3.3rem; font-weight:700; letter-spacing:-.03em; line-height:1.05; margin-top:12px; white-space:nowrap;}}
  .hero .v small {{font-size:1.1rem; font-weight:600; color:#C3D3EA; margin-left:4px; letter-spacing:0;}}
  .hero .sb {{font-size:.8rem; color:#D5E1F2; margin-top:6px;}}
  .hero .meter {{height:6px; background:rgba(255,255,255,.18); border-radius:999px; overflow:hidden; margin-top:14px;}}
  .hero .meter i {{display:block; height:100%; background:#7FB2FF; border-radius:999px;}}
  .hero .ml {{display:flex; justify-content:space-between; font-size:.72rem; color:#C3D3EA; margin-top:6px;}}
  .ins {{background:#fff; border:1px solid {LINE}; border-radius:12px; padding:14px 16px; box-shadow:0 1px 2px rgba(15,27,45,.04); min-width:0;}}
  .ins h4 {{font-size:.86rem; font-weight:700; color:{INK}; margin:0 0 4px 0; padding:0;}}
  .ins ul {{list-style:none; margin:0; padding:0;}}
  .ins li {{font-size:.78rem; color:#334155; line-height:1.45; padding:6px 0 6px 13px; border-top:1px solid #F0F3F7; position:relative;}}
  .ins li:first-child {{border-top:0;}}
  .ins li:before {{content:""; position:absolute; left:1px; top:12px; width:5px; height:5px; border-radius:50%; background:#2563EB;}}

  /* 적용 조건 줄 */
  .fbar {{display:flex; align-items:center; flex-wrap:wrap; gap:6px; font-size:.78rem; color:{MUTED}; margin:0 0 12px 0;}}
  .fbar .fl {{font-weight:600; color:#334155; margin-right:2px;}}
  .fbar .fc {{background:#EEF4FF; color:#1D4ED8; border-radius:6px; padding:2px 8px; font-weight:600;}}
  .fbar .cnt {{margin-left:6px;}} .fbar .cnt b {{color:{INK}; font-weight:700;}}
  .fbar .fn {{margin-left:auto; color:{MUTED};}}

  /* 한 줄 요약 띠(후보 표 위): 항목 · 항목 | 묶음 */
  .cstrip {{display:flex; flex-wrap:wrap; align-items:center; gap:4px 14px; font-size:.8rem; color:{MUTED}; margin:0;
            padding:8px 12px; background:#F8FAFC; border:1px solid #E8EDF3; border-radius:8px;}}
  /* 아래 줄(상위 N명 표시·초기화 버튼)과 12px 띄움: 마크다운 -16px 여백 때문에 붙어 있었다(2026-12-14 사용자 지적) */
  .cstrip {{margin-bottom:12px;}}
  .cstrip b {{color:{INK}; font-weight:700;}}
  .cstrip .hd {{font-weight:700; color:{INK};}}
  .cstrip .sp {{width:1px; height:14px; background:#D5DCE6;}}
  .cstrip .ok {{color:#0F6B45; font-weight:700;}} .cstrip .short {{color:#B42318; font-weight:700;}}
  /* 좁은 패널용 작은 표: 긴 프로젝트명을 자르지 않고 줄바꿈한다(st.dataframe은 칸을 넘으면 말줄임·가로 스크롤) */
  .mtw {{border:1px solid {LINE}; border-radius:10px; overflow-x:auto; background:#fff;}}
  .mt {{width:100%; border-collapse:collapse; font-size:.8rem; color:#334155;}}
  /* 머리글·칸 모두 가운데 정렬(2026-12-10 사용자 요청). st.dataframe은 머리글을 왼쪽에만 그려서, 행 클릭이 필요 없는 표는 이 HTML 표로 바꿨다 */
  .mt th {{font-size:.72rem; color:{MUTED}; font-weight:600; text-align:center; padding:7px 9px; background:#F6F8FB;
           border-bottom:1px solid {LINE}; white-space:normal; word-break:keep-all; line-height:1.35;}}
  .mt th[title] {{cursor:help; text-decoration:underline dotted #9AA8BC; text-underline-offset:3px;}}
  .mt.big {{font-size:.875rem; color:{INK};}}
  .mt.big th {{font-size:.76rem; padding:8px 6px;}}
  .mt.big td {{padding:8px 6px; vertical-align:middle;}}
  /* 수급 화면 직무×소요처 교차표: 1366px에서도 패널 폭 안에 들게 글자·칸 여백을 조금 줄인다.
     2026-12-14: 예정 프로젝트 칸을 '대표 3건 + 그 외'로 줄여(칸 9 → 7) 글자 .78 → .82rem, 칸 여백 3 → 5px로 되돌림 */
  .xtab .mt.big {{font-size:.82rem;}}
  .xtab .mt.big th {{font-size:.72rem;}}
  .xtab .mt.big th, .xtab .mt.big td {{padding-left:5px; padding-right:5px;}}
  .xtab .mt .pl {{padding-left:6px; padding-right:6px;}}
  /* 예정 프로젝트 머리글: 짧은 이름(현장명, 넘치면 …, 전체 이름은 도움말) + 아래 착수 '27.01'. 칸 폭은 page_supply가 칸마다 %로 준다 */
  .stab th.pj {{vertical-align:bottom;}}
  /* 부족 ~ 그 외 N건 8칸 같은 폭(2026-12-14 사용자 요청): 고정 표 배치라 각 칸 = 머리글의 % 그대로(글자 길이에 따라 늘지 않음) */
  table.stab {{table-layout:fixed;}}
  .stab th.pj small.blank {{visibility:hidden;}}   /* '그 외' 칸 빈 둘째 줄(점선 밑줄도 안 보이게) */
  .stab th.pj .pn {{display:block; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; color:{INK2};}}
  .stab th.pj small {{display:block; font-size:.75rem; color:{SOFT}; font-weight:500; white-space:nowrap; margin-top:1px;}}
  /* 좁은 화면(개요 줄이 두 줄로 바뀌는 1100px 이하, 1366px 노트북 등)에서는 예전처럼 글자·칸 여백을 줄여 패널 폭 안에 든다 */
  @container (max-width: 1100px) {{
    .xtab .mt.big {{font-size:.78rem;}}
    .xtab .mt.big th, .xtab .mt.big td {{padding-left:3px; padding-right:3px;}}
    /* 8칸 같은 폭은 유지하고 직군·직무·판정을 줄여 8칸에 폭을 준다. 착수 글자 11.2px, 이름 자간을 살짝 줄여 'Dammam'까지 다 보이게 */
    table.stab th.c-g, table.stab th.c-j {{width:5% !important;}}
    table.stab th.c-v {{width:16% !important;}}
    table.stab th.eq {{width:9.25% !important;}}
    .xtab table.stab th.pj {{padding-left:2px; padding-right:2px;}}   /* .xtab .mt.big th(3px)보다 우선 */
    table.stab th.pj small {{font-size:.7rem;}}
    table.stab th.pj .pn {{letter-spacing:-.02em;}}
  }}
  /* 수급 화면 패널 줄(2026-12-14 사용자 제안): 오른쪽 패널 폭 = 위 '경영진 요약' 폭. 개요 줄(.ov)과 같은 격자·간격으로 바꾸고
     왼쪽 열이 앞 두 칸(핵심 숫자 + 지표 카드)에 걸친다. 개요 줄이 두 줄로 바뀌는 폭(1100px 이하)에서는 원래 2:1 열 */
  .st-key-sup_row {{container-type:inline-size;}}
  @container (min-width: 1101px) {{
    [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-panel_jobs) {{
      display:grid !important; grid-template-columns:minmax(220px,1.05fr) 2.6fr minmax(280px,1.55fr); gap:12px;}}
    [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-panel_jobs) > [data-testid="stColumn"] {{
      width:auto !important; min-width:0 !important; flex:none !important;}}
    [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-panel_jobs) > [data-testid="stColumn"]:first-child {{
      grid-column:1 / 3;}}
  }}
  /* 수급 화면 통합 직무 수급표(2026-12-11): 직군 띠(여러 행에 걸침) · 소계 줄 · 가용 아래 작은 글자(가용 인력+Demob) · 여유(+N) */
  .stab td.band {{background:#F3F6FA; color:{INK}; font-weight:700; text-align:center; vertical-align:middle; white-space:nowrap;
                 border-right:1px solid #E8EDF3; padding-left:8px; padding-right:8px;}}
  .stab tr.subt td {{background:#F8FAFC; color:{INK2}; font-weight:600;}}
  .stab td.av small, .stab td.jn small {{display:block; font-size:.75rem; color:{SOFT}; font-weight:500; line-height:1.15;}}
  .stab td.jn small.rq {{color:#1D4ED8; font-weight:700;}}
  .stab .spl {{color:#0F6B45; font-weight:600;}}
  .stab small.netn {{display:block; font-size:.75rem; color:{SOFT}; font-weight:500; line-height:1.25; white-space:normal;}}
  .stab small.netn .nw {{white-space:nowrap;}}
  .mt tbody tr:hover td {{background:#F8FAFC;}}
  .mt .mb {{display:inline-block; width:52px; height:6px; background:#EDF1F6; border-radius:999px; overflow:hidden;
            vertical-align:middle; margin-right:6px;}}
  .mt .mb i {{display:block; height:100%; background:#2563EB; border-radius:999px;}}
  .mt .mp {{display:inline-block; min-width:34px; text-align:right; font-variant-numeric:tabular-nums;}}
  .mt .pl {{display:inline-block; padding:1px 8px; border-radius:999px; white-space:nowrap;}}
  .mt td {{padding:7px 9px; border-bottom:1px solid #F0F3F7; vertical-align:top; line-height:1.4; word-break:keep-all;
           text-align:center;}}
  .mt tr:last-child td {{border-bottom:0;}}
  /* 긴 이름 칸만 왼쪽 정렬 + 어디서든 줄바꿈(좁은 패널). 다른 칸은 띄어쓰기에서만 접힌다('(20+3/4)'처럼 끊기지 않게) */
  .mt .l {{text-align:left;}} .mt td.l {{overflow-wrap:anywhere;}}
  .mt .n {{font-variant-numeric:tabular-nums; white-space:nowrap;}}
  .mt .nw {{white-space:nowrap;}}
  .mt td.s {{font-weight:700; color:{INK};}}
  .mt tr.tot td {{color:{MUTED}; background:#FAFBFD;}}
  /* 패널 안 작은 구역 제목(예: 추천 조건) */
  .sec {{font-size:.8rem; font-weight:700; color:#334155; margin:2px 0 4px 0; display:flex; align-items:center; gap:6px;}}
  .sec span {{font-weight:500; color:{SOFT};}}
  /* 경험 조건 검색(2026-12-10 사용자 요청): 찾고 싶은 경험 = 왼쪽 경험 조건 | 구분선 | 오른쪽 보기 조건,
     지표 카드 4개는 넓어서 가운데 정렬, 검색 결과 제목 줄 오른쪽에 '상위 N명 표시' */
  [data-testid="stColumn"]:has(.st-key-srch_opts) {{border-left:1px solid #E8EDF3; padding-left:18px;}}
  /* 카드 아래 여백: 카드(마크다운)가 칸 높이보다 길게 그려져 아래 검색 결과 패널에 붙어 보였다(약 2px) → 위쪽 간격과 같게(2026-12-10 사용자 지적) */
  .st-key-srch_kpis {{margin-bottom:1rem;}}
  /* 인력 현황판 직무별 가동(2026-12-11): 직군 띠(왼쪽, 여러 행에 걸침) | 공종 | 막대 | 값. 행은 패널 남는 높이를 고르게 나눠 갖는다(1fr) */
  .jlist {{display:grid; grid-template-columns:62px 34px minmax(0,1fr) 104px; grid-auto-rows:minmax(22px,1fr); column-gap:8px; row-gap:4px;
          align-items:center; height:100%; font-size:.8rem; color:#334155;}}
  .jlist .jgn {{grid-column:1; align-self:stretch; display:flex; flex-direction:column; justify-content:center; align-items:center; gap:3px;
               background:#F3F6FA; border-radius:8px; color:{INK}; text-align:center; line-height:1.2; padding:2px 0;}}
  .jlist .jgn b {{font-weight:700; font-size:.82rem;}}
  .jlist .jgn span {{font-size:.66rem; color:{SOFT}; font-weight:500; white-space:nowrap;}}
  .jlist .jt {{grid-column:2; text-align:center; font-weight:600; white-space:nowrap;}}
  .jlist .jb {{grid-column:3; height:14px; background:#EDF1F6; border-radius:4px; overflow:hidden; display:flex;}}
  .jlist .jb i {{display:block; height:100%;}}
  .jlist .jv {{grid-column:4; text-align:right; font-weight:600; font-size:.74rem; white-space:nowrap; font-variant-numeric:tabular-nums;}}
  /* 목록이 패널 남는 높이를 채우게: 목록을 담은 요소들을 세로로 늘린다 */
  .st-key-panel_job > [data-testid="stElementContainer"]:has(.jlist) {{flex:1 1 auto; display:flex; flex-direction:column;}}
  .st-key-panel_job [data-testid="stMarkdown"]:has(.jlist), .st-key-panel_job [data-testid="stMarkdown"]:has(.jlist) > div,
  .st-key-panel_job [data-testid="stMarkdownContainer"]:has(.jlist) {{flex:1 1 auto; display:flex; flex-direction:column;}}
  /* 마크다운 블록은 아래 여백이 -1rem이라 그만큼 패널 아래 여백을 침범한다 → 목록 아래에 1rem을 둬 패널 여백 안에서 끝나게 */
  /* + 아래 여백 10px(12-11 사용자 요청: 마지막 행이 패널 끝에 너무 붙어 보임) */
  .st-key-panel_job .jlist {{flex:1 1 auto; margin-bottom:calc(1rem + 10px);}}
  /* 수급 화면 시점별 소요 대비 가용(2026-12-11): 윗줄 막대(한 기준선) / 아랫줄 시점·부족. 막대 값은 막대 위 */
  .tchart {{display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); column-gap:10px; margin-top:6px;}}
  .tchart .tb {{display:flex; justify-content:center; align-items:flex-end; gap:6px; height:160px; border-bottom:1px solid #D5DCE6;}}
  .tchart .tbar {{display:flex; flex-direction:column; align-items:center; justify-content:flex-end;}}
  .tchart .tbar b {{font-size:.72rem; color:{INK}; font-weight:700; margin-bottom:3px; font-variant-numeric:tabular-nums;}}
  .tchart .tbar i {{display:block; width:26px; border-radius:4px 4px 0 0;}}
  .tchart .tl {{display:flex; flex-direction:column; align-items:center; gap:1px; padding-top:6px; font-size:.78rem; line-height:1.35;}}
  .tchart .tl b {{color:{INK}; font-weight:700;}}
  .tchart .tl span {{color:#B42318; font-weight:700;}}
  /* 패널 맨 아래라 Streamlit 마크다운 -16px 여백 때문에 '부족 N'이 패널 테두리에 붙었다(2026-12-14 사용자 지적) → 아래 여백 10px 남김 */
  .tchart {{padding-bottom:26px;}}
  /* 월별 가용 막대: 아래 월 표시가 패널 끝에 붙지 않게(마크다운 -1rem 보정 + 10px) */
  .st-key-panel_series .scols {{margin-bottom:calc(1rem + 10px);}}
  /* 프로젝트 현황판 윗줄 3패널(상태 현황 · 상품 분포 · 종료 성과, 2026-12-14 사용자 지적 '상태 현황·종료 성과는 아래 여백이 크고
     상품 분포는 아래 여백이 없다'): 세 패널 바닥 여백을 같게(마지막 줄 + 10px) 하고, 남는 높이는 막대 간격·성과 칸이 나눠 갖는다.
     맨 아래 요약 줄(.mini)·캡션은 패널 바닥에 붙여 같은 줄 패널끼리 높이가 맞는다. 측정(1366·1600·1920px): 세 패널 바닥 여백 모두 27px */
  .st-key-panel_state > [data-testid="stElementContainer"]:has(.mini),
  .st-key-panel_prod > [data-testid="stElementContainer"]:has(.mini),
  .st-key-panel_perf > [data-testid="stElementContainer"]:last-child {{margin-top:auto;}}
  .st-key-panel_state > [data-testid="stElementContainer"]:last-child,
  .st-key-panel_prod > [data-testid="stElementContainer"]:last-child,
  .st-key-panel_perf > [data-testid="stElementContainer"]:last-child {{margin-bottom:10px;}}
  .st-key-panel_state > [data-testid="stElementContainer"]:has(.frow),
  .st-key-panel_prod > [data-testid="stElementContainer"]:has(.frow),
  .st-key-panel_perf > [data-testid="stElementContainer"]:has(.kr),
  .st-key-panel_state [data-testid="stMarkdown"]:has(.frow), .st-key-panel_state [data-testid="stMarkdown"]:has(.frow) > div,
  .st-key-panel_state [data-testid="stMarkdownContainer"]:has(.frow),
  .st-key-panel_prod [data-testid="stMarkdown"]:has(.frow), .st-key-panel_prod [data-testid="stMarkdown"]:has(.frow) > div,
  .st-key-panel_prod [data-testid="stMarkdownContainer"]:has(.frow),
  .st-key-panel_perf [data-testid="stMarkdown"]:has(.kr), .st-key-panel_perf [data-testid="stMarkdown"]:has(.kr) > div,
  .st-key-panel_perf [data-testid="stMarkdownContainer"]:has(.kr) {{flex:1 1 auto; display:flex; flex-direction:column;}}
  /* 칩은 위에 그대로(옆 패널 칩과 같은 줄), 남는 높이는 막대 위아래·사이에 고르게(남는 높이가 없으면 예전 간격 그대로) */
  .st-key-panel_state .frow, .st-key-panel_prod .frow {{margin-top:auto;}}
  .st-key-panel_state .frow:last-child, .st-key-panel_prod .frow:last-child {{margin-bottom:auto;}}
  .st-key-panel_state .sub, .st-key-panel_prod .sub {{align-self:flex-start;}}      /* 칩은 글자 폭 그대로(늘어나지 않게) */
  .st-key-panel_perf .kr {{flex:1 1 auto; grid-auto-rows:1fr;}}
  .st-key-panel_perf .kr > div {{display:flex; flex-direction:column; justify-content:center;}}
  /* 인력 현황판 오른쪽 두 줄(월별 가용 / 6개월 내 종료): 왼쪽 직무 목록이 더 길면 남는 높이는 아래 표 패널이 받는다(막대 패널은 내용 높이) */
  [data-testid="stLayoutWrapper"]:has(> .st-key-panel_series), [data-testid="stLayoutWrapper"]:has(> .st-key-panel_time) {{flex:0 0 auto !important;}}
  /* 보기 조건(2026-12-11 사용자 요청): 제목은 왼쪽 위('경험 조건'과 같게), 두 라디오 묶음(일치 기준·가용 조건)은
     글자 폭만큼(auto)이고 남는 폭을 양옆·사이에 고르게(space-evenly). 라디오 목록 안은 왼쪽 정렬 그대로(동그라미가 한 줄로 맞게) */
  .st-key-srch_opts [data-testid="stHorizontalBlock"] {{justify-content:space-evenly; column-gap:.5rem;}}
  .st-key-srch_opts [data-testid="stColumn"] {{flex:0 0 auto !important; width:auto !important; min-width:0;}}
  /* 지표 카드 가운데 정렬: 검색 지표(2026-12-10) + 세 현황판 개요 줄(2026-12-11 사용자 제안). 경고 배지는 모서리에 두면 가운데 제목과
     겹쳐서 제목 바로 뒤에 붙여 함께 가운데(좁으면 다음 줄 가운데). 추천 화면 '선택 현황' 카드는 왼쪽 정렬 그대로 */
  /* 세로도 가운데(2026-12-14 사용자 요청: 수급 화면 개요 줄 카드 6개의 내용이 위로 붙어 있음). 카드는 같은 줄의 핵심 숫자·요약 상자
     높이에 맞춰 늘어나는데(1600px 수급 화면 129px), 내용은 위에 붙고 아래가 43px 비어 있었다 → 남는 높이를 위·아래에 고르게 */
  .ovw .tile, .st-key-srch_kpis .tile {{text-align:center; display:flex; flex-direction:column; justify-content:center;}}
  .ovw .tile .lb, .ovw .tile.warn .lb, .st-key-srch_kpis .tile .lb, .st-key-srch_kpis .tile.warn .lb {{
    display:flex; justify-content:center; align-items:center; flex-wrap:wrap; gap:3px 6px; padding:0;}}
  .ovw .tile .badge, .st-key-srch_kpis .tile .badge {{position:static;}}
  .st-key-res_head {{border-bottom:1px solid #EEF1F5; padding-bottom:8px; margin-bottom:6px;}}
  .st-key-res_head .pt {{border-bottom:none; padding-bottom:0; margin-bottom:0;}}

  /* 항목 표(이름-값 칸): 모든 값을 같은 크기로 보여 준다. 칸 사이 1px 선은 바탕색 + gap으로 그린다 */
  /* 12등분 격자: 칸마다 좁은 배치(n1~n12)·넓은 배치(w1~w12) 칸 수를 kv()가 붙인다. 2칸·4칸·3칸(한 줄 셋) 배치를 한 격자에서 섞는다
     (2026-12-14 사용자 요청: 추천 개요 '계획 인원 · 미충원 · 공종'을 한 줄에, '계획 M/M · 확보 M/M'을 한 줄에) */
  .kv {{display:grid; grid-template-columns:repeat(12, minmax(0, 1fr)); gap:1px; background:#E8EDF3; border:1px solid #E8EDF3;
        border-radius:10px; overflow:hidden; margin-top:2px;}}
  .kv > div {{background:#fff; padding:9px 12px; min-width:0;}}
  /* 넓은 패널(640px 이상, 1366px 추천 화면처럼 개요가 한 줄 전체를 쓸 때)에서는 4칸으로 펼쳐 높이를 줄인다(2026-12-14 디자인 점검:
     1366px에서 '후보 선택'이 맨 위에서 2,450px 아래였다). 한 줄 전체 칸은 2칸 차지. 좁은 패널은 그대로 2칸 */
  .kvw {{container-type:inline-size;}}
  .stg {{display:inline-flex; align-items:center; gap:4px; padding:1px 8px; border-radius:999px; font-size:.75rem; font-weight:600;
         white-space:nowrap; line-height:1.5;}}
  .stg i {{font-style:normal; font-size:.72rem;}}
  .stg.ok {{background:#E3F4EC; color:#0F6B45;}} .stg.sel {{background:#EAF1FF; color:#1D4ED8;}}
  .stg.delay {{background:#FFF1DB; color:#8A5300;}} .stg.review {{background:#FDECEA; color:#B42318;}}
  .stg.none, .stg.out {{background:#EEF2F7; color:#475569;}}
  .stgs {{display:flex; flex-wrap:wrap; gap:4px 6px; align-items:center;}}
  .stgs b {{font-weight:600; color:{INK}; font-size:.8rem; margin-right:2px;}}
  /* 후보 선택 패널 위 고정 요약(스크롤해도 패널 위쪽에 남는다, 2026-12-14 요구사항 7) */
  /* Streamlit이 컨테이너를 같은 높이의 래퍼(stLayoutWrapper)로 감싸므로 래퍼에 sticky를 준다(래퍼의 부모 = 긴 후보 선택 패널) */
  [data-testid="stLayoutWrapper"]:has(> .st-key-sticky_sum) {{position:sticky; top:0; z-index:999; background:#fff;}}
  /* 같은 날 사용자 지적 '틀고정이 아래 글자와 겹침, 올라갈 때 아래 여백 필요' → 위아래 여백을 늘리고 아래 경계선 + 옅은 그림자 */
  .st-key-sticky_sum {{background:#fff; padding:10px 0 14px 0; margin:0 0 6px 0; border-bottom:1px solid #E1E6EE;
                       box-shadow:0 8px 10px -10px rgba(15,27,45,.30);}}
  /* Streamlit 마크다운 상자의 아래 -16px 여백이 위 아래 여백(14px)을 지워 글자가 경계선에 붙었다(2026-12-14 사용자 지적 '띠글 위아래 여백') */
  .st-key-sticky_sum [data-testid="stMarkdownContainer"] {{margin-bottom:0;}}
  .ssum {{display:flex; flex-wrap:wrap; gap:6px 14px; align-items:center; font-size:.8rem; color:{MUTED};}}
  .ssum span b {{color:{INK}; font-size:.95rem; font-weight:700; margin-left:3px;}}
  .ssum .sep {{width:1px; height:16px; background:#E1E6EE;}}
  .rnote {{display:flex; gap:8px; align-items:flex-start; font-size:.8rem; color:#334155; background:#F6F8FB; border:1px solid #E1E6EE;
           border-radius:8px; padding:8px 12px; line-height:1.5;}}
  .rnote.warn {{background:#FFF8EC; border-color:#F3DDB0; color:#7A4B00;}}
  .rnote.err {{background:#FDF2F1; border-color:#F5C9C4; color:#9F1F14;}}
  /* 확정·요청·선택 같은 여러 값: 조각마다 옅은 음영(값 글자는 다른 칸과 같은 크기). '.kv span'(이름 글자) 규칙을 덮어쓴다 */
  .kv .seg {{display:flex; flex-wrap:wrap; align-items:center; gap:6px; margin:1px 0 0 0; font-size:.9rem; font-weight:600; color:{INK};}}
  .kv .seg i {{font-style:normal; display:inline-flex; align-items:baseline; gap:4px; background:#EEF2F7; border-radius:6px; padding:1px 6px;}}
  /* 좁은 개요(2칸)에서는 조각 안 이름을 숨겨 한 줄에 든다(순서는 위 이름 '확정 · 요청 · 선택') */
  @container (max-width: 639px) {{ .kv .seg small {{display:none;}} }}
  .kv .seg i small {{font-size:.72rem; color:{SOFT}; font-weight:500;}}
  .kv .seg em {{font-style:normal; font-size:.8rem; color:{SOFT}; font-weight:500;}}
  .kv {{grid-auto-flow:row dense;}}                       /* 한 줄 전체 칸 앞에 생기는 빈자리를 뒤 칸이 메운다 */
  {KV_SPAN_N}
  @container (min-width: 640px) {{ {KV_SPAN_W} }}
  /* 여러 값 칸(kv_parts): 이름(위)과 옅은 음영 값(아래)을 같은 열에 */
  .kv .segg {{display:grid; gap:2px 6px; margin:0; font-size:.9rem; font-weight:600; color:{INK};}}
  .kv .segg .sl {{display:block; margin:0; font-size:.72rem; font-weight:500; color:{SOFT}; text-align:center;}}
  .kv .segg i {{font-style:normal; text-align:center; background:#EEF2F7; border-radius:6px; padding:2px 4px; white-space:nowrap;}}
  .kv .segg i em {{font-style:normal; font-size:.75rem; font-weight:500; color:{SOFT}; margin-left:1px;}}
  /* 공종별 소요 인원 표의 핵심직책: 직책마다 한 줄, 이름 | 상태 배지 두 열로 맞춤 */
  .krg {{display:grid; grid-template-columns:auto auto; gap:3px 6px; align-items:center; justify-content:start; text-align:left;}}
  .krg b {{font-weight:600; color:{INK}; font-size:.8rem;}}
  .krg .stg {{white-space:normal;}}           /* 좁은 칸에서는 '일정 조정 필요'가 배지 안에서 접힌다 */
  table.jrt td {{vertical-align:middle;}}
  /* 공종별 소요 인원 칸 폭(2026-12-14 사용자 요청 '핵심직책 칸은 여유가 있으니 줄이고 왼쪽 칸을 넓게'): 표 폭에 따라 3단계.
     핵심직책 칸은 '공사팀장 [후보 선정]'(약 134px)이 한 줄에 드는 만큼만 남긴다. 좁은 표(1366px, 약 570px)는 여유가 없어 그대로 */
  .jrtw {{container-type:inline-size;}}
  {JRT_W_CSS}
  table.jrt th, table.jrt td {{padding-left:4px; padding-right:4px;}}
  table.jrt th {{font-size:.72rem; white-space:nowrap; overflow-wrap:normal; padding-left:2px; padding-right:2px;}}   /* '미충원'이 '미충/원'으로 갈라지지 않게('배치 예정'만 <br>로 두 줄) */
  table.jrt td.pd {{font-size:.82rem;}}
  table.jrt .mb {{width:24px;}} table.jrt .mp {{min-width:30px;}}
  table.jrt td.jn small {{display:block; font-size:.72rem; color:#8A5300; font-weight:600;}}
  .kv span {{display:block; font-size:.72rem; color:{SOFT}; margin-bottom:2px;}}
  .kv b {{display:block; font-size:.9rem; font-weight:600; color:{INK}; line-height:1.4; word-break:keep-all; overflow-wrap:anywhere;}}

  /* 패널(흰 카드) */
  [class*="st-key-panel"] {{background:#fff; border:1px solid {LINE} !important; border-radius:12px; padding:16px 18px;
                           box-shadow:0 1px 2px rgba(15,27,45,.04);}}
  /* 같은 줄(st.columns)에 놓인 패널은 높이를 맞춘다 */
  [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stLayoutWrapper"]:has(> [class*="st-key-panel"]) {{flex:1 1 auto;}}
  [data-testid="stLayoutWrapper"] > [class*="st-key-panel"] {{height:100%;}}
  /* 목록 → 옆 상세 패널(프로젝트·인력 현황판): 목록 패널은 줄 높이를 정하지 않고(contain:size) 옆 상세 패널 높이를 따르며,
     표(st.dataframe height="stretch")가 남는 높이를 채운다(2026-12-14 사용자 요청: 목록과 상세 높이를 맞추고 표를 더 보이게).
     상세가 짧은 경우(종료 프로젝트 등)·한 줄로 쌓일 때를 위해 최소 높이를 둔다 */
  .st-key-panel_table, .st-key-panel_list {{contain:size; min-height:520px;}}
  /* 추천 '선택 현황': 지표 카드 묶음 아래 간격 = 카드 사이 간격(12px). 마크다운 -16px 여백 때문에 아래 점검 결과 상자가 붙어 있었다(2026-12-14 사용자 지적) */
  .st-key-panel_status .tiles {{padding-bottom:12px;}}
  .pt {{display:flex; align-items:baseline; gap:8px; font-size:1rem; font-weight:700; color:{INK}; letter-spacing:-.01em;
        padding-bottom:10px; margin-bottom:6px; border-bottom:1px solid #EEF1F5;}}
  .pt small {{font-size:.75rem; font-weight:500; color:{SOFT}; margin-left:auto; letter-spacing:0;}}
  .sub {{background:#EEF4FF; color:#1D4ED8; font-weight:600; padding:2px 8px; border-radius:6px; display:inline-block;
         margin-bottom:8px; font-size:.75rem;}}

  /* 막대·범례·간트 */
  .frow {{display:flex; align-items:center; gap:8px; margin-bottom:7px; font-size:.8rem; color:#334155;}}
  .frow .n {{width:96px; font-weight:600;}} .frow .c {{width:92px; text-align:right; font-weight:600; font-variant-numeric:tabular-nums;}}
  .frow .bar {{flex:1; height:18px; background:#EDF1F6; border-radius:4px; overflow:hidden; display:flex;}}
  .frow .bar i {{display:flex; align-items:center; justify-content:flex-end; padding-right:6px; color:#fff;
                font-size:.7rem; font-weight:700; min-width:2px;}}
  .hb {{flex:1; height:16px; background:#EDF1F6; border-radius:4px; position:relative;}}
  .hb i {{position:absolute; left:0; top:0; bottom:0; border-radius:4px; min-width:2px;}}
  .hb span {{position:absolute; top:0; bottom:0; display:flex; align-items:center; font-size:.7rem; font-weight:700; white-space:nowrap;}}
  .lg {{display:flex; flex-wrap:wrap; gap:4px 14px; font-size:.75rem; color:{INK2}; margin:2px 0 8px 0;}}
  .lg i {{display:inline-block; width:10px; height:10px; border-radius:2px; margin-right:5px; vertical-align:-1px;}}
  .lg b {{display:inline-block; width:2px; height:11px; margin-right:5px; vertical-align:-1px;}}
  .lg em {{font-style:normal; color:{SOFT};}}
  .gn {{width:230px; font-size:.75rem; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; padding-right:6px; color:#334155;}}
  .grow {{display:flex; align-items:center; height:24px; border-bottom:1px solid #F0F3F7;}}
  .gt {{position:relative; flex:1; height:24px;}}
  .gb {{position:absolute; top:5px; height:14px; border-radius:7px;}}
  .gh {{display:flex; font-size:.75rem; color:{MUTED}; height:18px;}} .gh div {{flex:1; border-left:1px solid #E6EAF0; padding-left:3px;}}
  .grow:hover {{background:#F8FAFC;}}
  .gb.more {{border-top-right-radius:0; border-bottom-right-radius:0;}}
  .tdy {{position:absolute; top:0; bottom:0; width:2px; background:{REF};}}

  /* 패널 안 작은 숫자 */
  .mini {{display:flex; gap:8px; border-top:1px solid #EEF1F5; padding-top:10px; margin-top:8px;}}
  .mini div {{flex:1; text-align:center; font-size:.74rem; color:{SOFT};}}
  .mini b {{display:block; font-size:1.2rem; color:{INK}; font-weight:700; margin-top:2px;}}
  .kr {{display:grid; grid-template-columns:1fr 1fr; gap:8px;}}
  .kr div {{background:#F8FAFC; border:1px solid #E8EDF3; border-radius:8px; padding:9px 11px;}}
  .kr b {{font-size:1.15rem; color:{INK}; font-weight:700;}} .kr span {{font-size:.74rem; color:{SOFT}; display:block;}}
  /* 카드 안 여러 값(예: 설계·공사·사업 현재 투입): 이름(위)과 음영 값(아래)을 같은 열에(2026-12-14 사용자 요청, 추천 개요 kv_parts와 같은 모양) */
  .kr b.kseg {{display:grid; gap:2px 6px; margin-top:2px; font-size:1.05rem;}}
  .kr b.kseg span.sl {{font-size:.72rem; font-weight:500; color:{SOFT}; text-align:center;}}
  .kr b.kseg i {{font-style:normal; text-align:center; background:#E8EDF4; border-radius:6px; padding:1px 4px; white-space:nowrap;}}
  .kr b.kseg i em {{font-style:normal; font-size:.72rem; font-weight:500; color:{SOFT}; margin-left:1px;}}
  /* 패널 안 작은 제목(표 위): 위 상자와는 띄우고 아래 표와는 붙인다(2026-12-14 사용자 요청). 표와 한 마크다운에 함께 그린다 */
  .subt {{padding-top:14px; margin-bottom:6px; font-size:.8rem; font-weight:600; color:{MUTED}; line-height:1.4;}}
  .subtw {{padding-bottom:16px;}}
  .pill {{display:inline-block; padding:1px 8px; border-radius:10px; font-size:.72rem; font-weight:700;}}
  .cols {{display:flex; align-items:flex-end; gap:8px; height:150px;}}
  .col {{flex:1; display:flex; flex-direction:column; align-items:center; justify-content:flex-end; height:100%;
        font-size:.68rem; color:{INK2}; text-align:center;}}
</style>
"""

_I_WARN = ('<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" '
           'stroke-linecap="round" stroke-linejoin="round"><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>'
           '<path d="M12 9v4"/><path d="M12 17h.01"/></svg>')
_I_INFO = ('<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round">'
           '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/></svg>')
_I_TUNE = ('<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round">'
           '<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/>'
           '<circle cx="18" cy="18" r="2"/></svg>')
_I_DOWN = ('<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" '
           'stroke-linejoin="round" aria-hidden="true"><path d="M12 5v14M6 13l6 6 6-6"/></svg>')
_NUM = re.compile(r"^\s*(?:\d+\.|[①-⑳])\s*")
# 2026-12-10: 실명 프로젝트·발주처를 모두 가상 이름으로 바꿨다(사용자 결정). 안내는 이 한 줄로 한다.
NOTICE = ("가상 데이터입니다. 프로젝트명·발주처·인력·투입·일정·규모·성과는 모두 만든 값이며 "
          "실제 기업·프로젝트와 무관합니다.")


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def header(title: str, meta: list[str], section: str = "", desc: str = "", jump: tuple[str, str] | None = None) -> None:
    """페이지 머리: 경로(구역 › 화면) · 제목 · 한 줄 설명 | 오른쪽 기준 칩. 아래에 가상데이터 안내 한 줄.
    jump = (글자, 앵커 id): 같은 화면 아래 패널로 바로 가는 칩(panel_title(anchor=...)과 짝)."""
    crumb = (f'<div class="crumb">{html.escape(section)} <span>›</span> <b>{html.escape(title)}</b></div>' if section else "")
    chips = "".join(f'<span class="chip">{"<i></i>" if i == 0 else ""}{html.escape(x)}</span>' for i, x in enumerate(meta))
    if jump:
        chips = (f'<a class="chip go" href="#{html.escape(jump[1])}" target="_self">{html.escape(jump[0])}{_I_DOWN}</a>') + chips
    d = f'<div class="desc">{html.escape(desc)}</div>' if desc else ""
    st.markdown(f'<div class="ph"><div>{crumb}<div class="ttl">{html.escape(title)}</div>{d}</div><div class="meta">{chips}</div></div>'
                f'<div class="notice">{_I_INFO}<span>{html.escape(NOTICE)}</span></div>', unsafe_allow_html=True)


def note(inner_html: str) -> None:
    """화면 용어 정의 등 한 줄 설명 상자(HTML 그대로 넣음). 항목 구분은 <span class="sep">|</span>."""
    st.markdown(f'<div class="defs">{inner_html}</div>', unsafe_allow_html=True)


def side_panel(title: str, key: str):
    """왼쪽 메뉴 아래 '화면 조건' 상자. 메뉴와 구분되도록 제목이 있는 별도 테두리 상자에 담는다(모양은 app.py CSS).
    사용: with C.side_panel("보기 조건", "projects"): ...위젯..."""
    box = st.sidebar.container(key=f"side_{key}")
    box.markdown(f'<div class="side-h">{_I_TUNE}{html.escape(title)}</div>', unsafe_allow_html=True)
    return box


def panel_title(text: str, right: str = "", anchor: str = "") -> None:
    """패널 제목. 앞의 번호('1.', '①')는 떼고 보여 준다. right는 제목 줄 오른쪽 작은 설명. anchor = header(jump=)가 가리키는 id."""
    r = f"<small>{html.escape(right)}</small>" if right else ""
    a = f' id="{html.escape(anchor)}"' if anchor else ""
    st.markdown(f'<div class="pt"{a}>{html.escape(_NUM.sub("", text))}{r}</div>', unsafe_allow_html=True)


def empty(text: str) -> None:
    """빈 결과·처음 안내 한 줄(2026-12-14 디자인 점검: 큰 파란 st.info 상자가 주변 글자보다 크고 무거워, 회색 안내 줄 하나로 통일).
    오류·경고·완료(st.error/warning/success)는 그대로 쓴다."""
    st.caption(f":material/info: {text}")


def kpi(title: str, value, unit: str = "", sub: str = "", tone: str = "", flag: str = "") -> str:
    """보조 지표 카드. tone="warn"이면 값이 빨간색이고 경고 표시(아이콘+글자, 색만으로 알리지 않음).
    경고 배지는 제목 줄 안에 둔다: 왼쪽 정렬 카드에서는 오른쪽 위 모서리, 가운데 정렬 카드(개요 줄·검색 지표)에서는 제목 바로 뒤."""
    badge = f'<span class="badge warn">{_I_WARN}{html.escape(flag or "주의")}</span>' if tone == "warn" else ""
    s = f'<div class="sb">{html.escape(sub)}</div>' if sub else ""
    return (f'<div class="tile {tone}"><div class="lb"><span>{html.escape(title)}</span>{badge}</div>'
            f'<div class="v">{html.escape(str(value))}<small>{html.escape(unit)}</small></div>{s}</div>')


def hero(title: str, value, unit: str = "", sub: str = "", meter: float | None = None,
         meter_labels: tuple[str, str] = ("", ""), flag: str = "") -> str:
    """화면마다 하나뿐인 핵심 숫자. meter(0~1)를 주면 아래에 진행 막대(같은 계열의 밝은 바탕 위)를 그린다."""
    badge = f'<span class="badge warn">{_I_WARN}{html.escape(flag)}</span>' if flag else ""
    s = f'<div class="sb">{html.escape(sub)}</div>' if sub else ""
    m = ""
    if meter is not None:
        w = max(0.0, min(1.0, float(meter))) * 100
        m = (f'<div><div class="meter"><i style="width:{w:.1f}%"></i></div>'
             f'<div class="ml"><span>{html.escape(meter_labels[0])}</span><span>{html.escape(meter_labels[1])}</span></div></div>')
    return (f'<div class="hero{" flagged" if flag else ""}"><div><div class="lb"><span>{html.escape(title)}</span>{badge}</div>'
            f'<div class="v">{html.escape(str(value))}<small>{html.escape(unit)}</small></div>{s}</div>{m}</div>')


class RawHTML(str):
    """kv 값으로 HTML을 그대로 넣을 때 쓰는 표시(이스케이프하지 않음)."""


def kv_parts(parts: list[tuple[str, int]], unit: str = "") -> "RawHTML":
    """한 칸에 값 여러 개(예: 확정·요청·선택)를 옅은 음영 조각으로 나눠 보여 준다(2026-12-14 사용자 요청: '38 · 37 · 0명'이
    점만 있어 붙어 보인다 → 조각마다 작은 이름 + 숫자)."""
    # 같은 날 사용자 지적 '확정·요청·배치 예정 글자와 아래 음영 정렬이 맞지 않음' → 이름과 값을 같은 열 격자에 두어 이름이 값 바로 위에
    labs = "".join(f'<span class="sl">{html.escape(k)}</span>' for k, _ in parts)
    u = f"<em>{html.escape(unit)}</em>" if unit else ""
    vals = "".join(f"<i>{int(v):,}{u}</i>" for _, v in parts)
    return RawHTML(f'<span class="segg" style="grid-template-columns:repeat({len(parts)},minmax(0,1fr))">{labs}{vals}</span>')


THIRD = (4, 4)   # kv 폭: 좁은·넓은 배치 모두 한 줄을 셋으로 나눈 칸


def kv(items: list[tuple[str, str, bool | tuple[int, int]]]) -> str:
    """이름-값 칸 표. items = [(이름, 값, 폭)]. 값이 RawHTML이면 그대로, 이름이 ""이면 이름 줄을 그리지 않는다
    (값 HTML이 이름을 함께 가진 칸, 예: kv_parts).
    폭: False = 한 칸(좁은 패널 2칸 배치의 1칸, 넓은 패널 4칸 배치의 1칸), True = 한 줄 전체(넓은 패널에서는 2칸),
    (n, w) = 12등분 격자에서 좁은·넓은 배치의 칸 수(예: THIRD = 두 배치 모두 한 줄의 1/3).
    마지막 칸은 두 배치 모두 마지막 줄 빈자리를 채우도록 넓힌다."""
    def span(full, wide: bool) -> int:
        if isinstance(full, tuple):
            return full[1] if wide else full[0]
        return (6 if wide else 12) if full else (3 if wide else 6)

    rest = {wide: (12 - sum(span(f, wide) for _, _, f in items) % 12) % 12 for wide in (False, True)}
    cells = ""
    for i, (k, v, full) in enumerate(items):
        n, w = span(full, False), span(full, True)
        if i == len(items) - 1:
            n, w = n + rest[False], w + rest[True]
        lab = f"<span>{html.escape(str(k))}</span>" if k != "" else ""
        cells += f'<div class="n{n} w{w}">{lab}<b>{v if isinstance(v, RawHTML) else html.escape(str(v))}</b></div>'
    return f'<div class="kvw"><div class="kv">{cells}</div></div>'


def overview(hero_html: str, tiles: list[str], summary_title: str, summary: list[str]) -> None:
    """개요 줄: 왼쪽 핵심 숫자, 가운데 보조 지표(3열), 오른쪽 주요 현황 목록.
    주요 현황에는 옆 지표 카드에 이미 있는 숫자를 되풀이하지 않고, 카드에 없는 '어디가·무엇이'(직무·프로젝트 이름)를 적는다."""
    lis = "".join(f"<li>{html.escape(s)}</li>" for s in summary)
    st.markdown(f'<div class="ovw"><div class="ov">{hero_html}<div class="tiles">{"".join(tiles)}</div>'
                f'<div class="ins"><h4>{html.escape(summary_title)}</h4><ul>{lis}</ul></div></div></div>', unsafe_allow_html=True)


def mini_table(headers: list[str], rows: list[list], num: tuple[int, ...] = (), strong: tuple[int, ...] = (),
               nowrap: tuple[int, ...] = (), total_last: bool = False, left: tuple[int, ...] = (0,),
               bars: tuple[int, ...] = (), pills: dict | None = None, styles: dict | None = None,
               titles: dict | None = None, big: bool = False, widths: dict | None = None) -> str:
    """HTML 표(st.dataframe 대신 쓰는 표). 머리글·칸은 가운데 정렬이 기본이고 left(기본: 첫 칸 = 프로젝트명)만 왼쪽 정렬.
    num = 숫자 칸 번호(자릿수 맞춤·줄바꿈 안 함), strong = 굵게(핵심 열), nowrap = 줄바꿈 안 함.
    bars = 0~100 값을 작은 막대 + '%'로 그리는 칸, pills = {칸: 값→CSS} 값을 색 배지로(예: 판정),
    styles = {칸: 값→CSS} 칸 글자 꾸밈(예: 음수 빨강), titles = {칸: 머리글 도움말}, big = 본문 표 크기(14px).
    widths = {칸: 표 폭의 %} 칸 폭 고정(table-layout:fixed, 적지 않은 칸이 남는 폭을 나눠 가짐; 2026-12-14 사용자 요청 '숫자 칸 넓이 균등').
    total_last면 마지막 행을 합계 줄('외 N건')로 흐리게 그린다. 값은 escape한다."""
    pills, styles, titles = pills or {}, styles or {}, titles or {}

    def cls(i: int, td: bool) -> str:
        # 줄바꿈 금지(nw)는 값 칸에만: 머리글은 좁은 화면에서 두 줄로 접혀 표가 패널 폭 안에 들게 한다
        c = ((["l"] if i in left else []) + (["n"] if (td and i in num) else [])
             + (["nw"] if (td and (i in nowrap or i in bars)) else []) + (["s"] if (td and i in strong) else []))
        return f' class="{" ".join(c)}"' if c else ""

    def cell(i: int, v) -> str:
        s = "" if v is None else str(v)
        if i in bars and s != "":
            w = max(0.0, min(100.0, float(v)))
            inner = f'<span class="mb"><i style="width:{w:.0f}%"></i></span><span class="mp">{w:.0f}%</span>'
        elif isinstance(v, RawHTML):          # 상태 배지 등 미리 만든 HTML(2026-12-14)
            inner = str(v)
        elif i in pills and s and pills[i](v):
            inner = f'<span class="pl" style="{html.escape(pills[i](v))}">{html.escape(s)}</span>'
        else:
            inner = html.escape(s)
        sty = styles[i](v) if i in styles else ""
        attr = f' style="{html.escape(sty)}"' if sty else ""
        return f"<td{cls(i, True)}{attr}>{inner}</td>"

    def th(i: int, h) -> str:
        tip = f' title="{html.escape(titles[i])}"' if i in titles else ""
        # 머리글에 '​'(보이지 않는 줄바꿈 자리)가 있으면 그 자리에서만 접는다(예: '소요 / (진행+예정)')
        parts = str(h).split("​")
        text = ("​".join(f'<span class="nw">{html.escape(p)}</span>' for p in parts) if len(parts) > 1
                else html.escape(str(h)))
        return f"<th{cls(i, False)}{tip}>{text}</th>"

    head = "".join(th(i, h) for i, h in enumerate(headers))
    body = ""
    for k_, r in enumerate(rows):
        tot = total_last and k_ == len(rows) - 1
        body += ('<tr class="tot">' if tot else "<tr>") + "".join(cell(i, v) for i, v in enumerate(r)) + "</tr>"
    cg, tstyle = "", ""
    if widths:
        cg = "<colgroup>" + "".join(f'<col style="width:{widths[i]}%">' if i in widths else "<col>"
                                    for i in range(len(headers))) + "</colgroup>"
        tstyle = ' style="table-layout:fixed"'
    return (f'<div class="mtw"><table class="mt{" big" if big else ""}"{tstyle}>{cg}<thead><tr>{head}</tr></thead>'
            f'<tbody>{body}</tbody></table></div>')


def equal_widths(first: int, last: int, share: float) -> dict:
    """mini_table widths: first~last 칸을 같은 폭(합 share %)으로. 나머지 칸이 남는 폭을 나눠 가진다."""
    n = last - first + 1
    return {i: round(share / n, 3) for i in range(first, last + 1)}


def sub_title(text: str) -> str:
    """패널 안 작은 제목(표 위). 표와 같은 마크다운에 붙여 그린다: 위 상자와는 띄우고 아래 표와는 붙인다."""
    return f'<div class="subt">{html.escape(text)}</div>'


def titled(text: str, inner_html: str) -> str:
    """작은 제목 + 표를 한 덩어리로. 아래 16px은 Streamlit 마크다운의 -16px 여백을 메워, 패널 맨 아래에 와도 표가 패널 안쪽 여백에 붙지 않게 한다."""
    return f'<div class="subtw">{sub_title(text)}{inner_html}</div>'


def kr_parts(title: str, parts: list[tuple[str, int]], unit: str = "") -> str:
    """.kr 카드 하나에 값 여러 개: 위 카드 이름, 아래 '이름(위) + 음영 값' 조각(예: 설계 · 공사 · 사업 현재 투입)."""
    u = f"<em>{html.escape(unit)}</em>" if unit else ""
    labs = "".join(f'<span class="sl">{html.escape(k)}</span>' for k, _ in parts)
    vals = "".join(f"<i>{int(v):,}{u}</i>" for _, v in parts)
    return (f'<div><span>{html.escape(title)}</span><b class="kseg" style="grid-template-columns:repeat({len(parts)},minmax(0,1fr))">'
            f"{labs}{vals}</b></div>")


def tiles_grid(tiles: list[str], cols: int = 2) -> str:
    """지표 카드 묶음(패널 안 등). cols열 격자."""
    return f'<div class="tiles" style="grid-template-columns:repeat({cols},minmax(0,1fr))">{"".join(tiles)}</div>'


# 선정·가용·핵심직책 상태 배지(2026-12-14 정합성 개선). 색만으로 알리지 않게 기호 + 글자를 함께 쓴다.
# 정상·확정 = 초록, 선택·진행 = 파랑, 일정 조정 = 황색, 충돌·오류 = 빨강, 예비·정보 부족·미선정 = 회색
STATE_ICON = {"ok": "✓", "sel": "●", "delay": "◷", "review": "!", "none": "○", "out": "⊘"}


def state_tag(text: str, tone: str) -> str:
    return f'<span class="stg {tone}"><i aria-hidden="true">{STATE_ICON.get(tone, "")}</i>{html.escape(text)}</span>'


def stat_strip(parts: list[str]) -> str:
    """한 줄 요약 띠. parts는 HTML 조각(이미 escape된 값), '|'는 구분선."""
    inner = "".join('<span class="sp"></span>' if p == "|" else f"<span>{p}</span>" for p in parts)
    return f'<div class="cstrip">{inner}</div>'


def esc(s) -> str:
    return html.escape(str(s))


def amount_label(eok) -> str:
    """도급액 표시: '7,103억 원', 1조 이상은 '1조 8,690억 원'.
    (2026-12-10: 모든 데이터가 가상이라고 화면 머리에서 밝히므로 금액마다 '(가상)'을 붙이지 않는다 — 사용자 요청)"""
    if pd.isna(eok):
        return "-"
    e = int(round(float(eok)))
    jo, rest = divmod(e, 10000)
    return (f"{jo}조 {rest:,}억 원" if rest else f"{jo}조 원") if jo else f"{e:,}억 원"


def region_label(region) -> str:
    """지역 선택지 표시: '국내 · 경인', '해외 · 사우디'(국내 권역과 해외 국가를 구분해 보이게)."""
    return f"{ov.region_area(region)} · {region}" if isinstance(region, str) else str(region)


def area_regions(values, area: str = "전체") -> list[str]:
    """지역 선택지: 국내(권역) → 해외(국가) 순. area가 '국내'·'해외'면 그 구분만."""
    regs = ov.sort_regions(values)
    return regs if area == "전체" else [r for r in regs if ov.region_area(r) == area]


# 표(st.dataframe) 판정 칸 색: 글자와 함께 쓰므로 색만으로 알리지 않는다. 배경 대비 4.5:1 이상.
VERDICT_CSS = {"경력 채용 검토": "background-color:#FDECEA;color:#B42318;font-weight:600",
               "내부 재배치": "background-color:#FFF4E0;color:#8A5300;font-weight:600",
               "자체 충원": "color:#44546F"}


def red_if_negative(v) -> str:
    try:
        return "color:#B42318;font-weight:600" if float(v) < 0 else ""
    except (TypeError, ValueError):
        return ""


def filter_bar(conds: list[str], shown: int, total: int, unit: str, note_text: str = "") -> None:
    """왼쪽 메뉴에서 고른 조건과 결과 건수를 한 줄로 보여 준다."""
    chips = "".join(f'<span class="fc">{html.escape(c)}</span>' for c in conds)
    n = f'<span class="fn">{html.escape(note_text)}</span>' if note_text else ""
    st.markdown(f'<div class="fbar"><span class="fl">적용 조건</span>{chips}<span class="cnt"><b>{shown:,}</b>{html.escape(unit)} / 전체 '
                f'{total:,}{html.escape(unit)}</span>{n}</div>', unsafe_allow_html=True)


def _luminance(hex_color: str) -> float:
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def ink_on(fill: str) -> str:
    """막대 안 글자색. 흰 글자가 4.5:1 이상 나오는 진한 막대는 흰색, 밝은 막대(연파랑·황색·청록·회색)는 진한 남색."""
    return "#ffffff" if 1.05 / (_luminance(fill) + 0.05) >= 4.5 else INK


def hbar(label: str, value: float, total: float, color: str, text: str, count: str, label_w: int = 96, count_w: int = 92) -> str:
    """가로 막대 한 줄. text는 막대가 칸의 INSIDE_AT% 이상이면 막대 안(글자색은 ink_on), 아니면 막대 끝 바로 바깥에 둔다.
    글자를 막대 폭에 맞춰 자르지 않는다(예전에는 16%가 '6%'로 잘려 보였다). 빈 text면 표시하지 않는다."""
    w = 0 if not total else max(0.0, min(100.0, value / total * 100))
    tag = ""
    if text:
        if w >= INSIDE_AT:
            tag = f'<span style="right:{100 - w:.1f}%;padding-right:6px;color:{ink_on(color)}">{html.escape(text)}</span>'
        else:
            tag = f'<span style="left:calc({w:.1f}% + 5px);color:{INK2}">{html.escape(text)}</span>'
    return (f'<div class="frow"><div class="n" style="width:{label_w}px">{html.escape(label)}</div>'
            f'<div class="hb"><i style="width:{w:.1f}%;background:{color}"></i>{tag}</div>'
            f'<div class="c" style="width:{count_w}px;white-space:nowrap">{html.escape(count)}</div></div>')


def legend(items: list[tuple[str, str]], line: tuple[str, str] | None = None, tail: str = "") -> str:
    """색 견본 범례. items=[(색, 이름)], line=(색, 이름)은 기준선처럼 세로선으로 표시. tail은 끝에 붙는 회색 설명(예: 정렬 기준)."""
    out = "".join(f'<span><i style="background:{c}"></i>{html.escape(n)}</span>' for c, n in items)
    if line:
        out += f'<span><b style="background:{line[0]}"></b>{html.escape(line[1])}</span>'
    if tail:
        out += f'<em>{html.escape(tail)}</em>'
    return f'<div class="lg">{out}</div>'


def stacked_bar(label: str, parts: list[tuple[float, str]], total: float, tail: str, label_w: int = 80) -> str:
    segs = "".join(f'<i style="width:{(v / total * 100) if total else 0:.1f}%;background:{c}"></i>' for v, c in parts)
    return (f'<div class="frow" style="margin-bottom:4px"><div class="n" style="width:{label_w}px">{html.escape(label)}</div>'
            f'<div class="bar" style="height:14px">{segs}</div><div class="c" style="width:120px;font-size:.72rem;'
            f'white-space:nowrap">{html.escape(tail)}</div></div>')


def gantt(rows: list[dict], start_m: int, months: int, today_m: int, label_w: int = 230) -> str:
    """rows: name, start, end, color[, note]. start_m부터 months개월 창. 행에 마우스를 올리면 이름·기간(·note)이 뜬다.
    창 밖으로 이어지는 막대는 그 쪽 끝을 각지게 그리고 기간 글자로 알린다. label_w = 왼쪽 프로젝트명 칸 폭(px)."""
    ticks = range(start_m, start_m + months, max(1, months // 8))
    head = "".join(f"<div style='flex:0 0 {100 * max(1, months // 8) / months:.2f}%'>{short_month(m)}</div>" for m in ticks)
    gn = f'class="gn" style="width:{label_w}px"'
    out = (f'<div class="grow" style="height:20px;border:0"><div {gn}></div>'
           f'<div class="gt" style="height:20px"><div class="gh">{head}</div></div></div>')
    last = start_m + months - 1
    for r in rows:
        s = (max(r["start"], start_m) - start_m) / months * 100
        e = (min(r["end"], last) - start_m + 1) / months * 100
        w = max(e - s, 0.8)
        more = r["end"] > last
        tip = f'{r["name"]} · {month_label(r["start"])} ~ {month_label(r["end"])}' + (f' · {r["note"]}' if r.get("note") else "")
        tail = ""
        if more:   # 창 밖으로 이어짐: 막대가 넓으면 막대 끝 안쪽(막대 밝기에 맞춘 글자색), 좁으면 막대 시작 바로 앞에 종료월
            # 2026-12-14 디자인 점검: 글자 10px → 12px(막대 12 → 14px), 표기는 축과 같은 짧은 월('~30.06')
            lab = f"~{short_month(r['end'])}"
            if w >= 12:
                tail = (f'<span style="position:absolute;right:6px;top:5px;height:14px;line-height:14px;font-size:.75rem;font-weight:700;'
                        f'color:{ink_on(r["color"])}">{lab}</span>')
            else:
                tail = (f'<span style="position:absolute;right:calc({100 - s:.2f}% + 4px);top:5px;height:14px;line-height:14px;'
                        f'font-size:.75rem;color:{INK2}">{lab}</span>')
        out += (f'<div class="grow" title="{html.escape(tip)}"><div {gn}>{html.escape(r["name"])}</div><div class="gt">'
                f'<div class="gb{" more" if more else ""}" style="left:{s:.2f}%;width:{w:.2f}%;background:{r["color"]}"></div>{tail}'
                f'<div class="tdy" style="left:{(today_m - start_m) / months * 100:.2f}%"></div></div></div>')
    return f'<div>{out}</div>'


def pill(text: str, tone: str) -> str:
    tones = {"hire": ("#fde3e1", "#b3302a"), "rotate": ("#fff0d6", "#a96400"), "ok": ("#dcebff", "#17407f"),
             "gray": ("#e8ebf0", "#5b6b86")}
    bg, fg = tones[tone]
    return f'<span class="pill" style="background:{bg};color:{fg}">{html.escape(text)}</span>'
