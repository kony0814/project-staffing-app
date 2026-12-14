r"""프로젝트 인력운영 시스템 (가상데이터, 기준월 2026-12).

실행: .venv\Scripts\streamlit.exe run app.py
메뉴(왼쪽): 인력 찾기(신규 프로젝트 추천 / 경험 조건 검색) / 현황판(프로젝트 / 인력 › 핵심 인력 · 장기 인력) / 수급·채용(인력 수급·채용 검토)
           / 분석(분석 결과) / 도움말(사용 설명서)
각 화면의 보기 조건은 왼쪽 메뉴 아래에 나온다.
추천은 의사결정 보조이며 최종 배치는 사람이 결정한다. 수요 예측·채용 계획은 하지 않는다.
색·글꼴 기본값은 .streamlit/config.toml(theme, theme.sidebar), 화면 조각 모양은 ui/common.py CSS.
"""
from pathlib import Path

import streamlit as st

HERE = Path(__file__).resolve().parent
st.set_page_config(page_title="프로젝트 인력운영 시스템", page_icon=str(HERE / "ui" / "logo_mark.svg"), layout="wide")
st.logo(str(HERE / "ui" / "logo.svg"), size="large", icon_image=str(HERE / "ui" / "logo_mark.svg"))

st.markdown("""
<style>
  /* ---- 왼쪽 메뉴(사이드바). 바탕·입력칸 색은 config.toml [theme.sidebar] */
  /* 사이드바 머리 = [로고 | 메뉴 숨기기 버튼] 한 줄(2026-12-10 사용자 요청: 로고를 양옆 여백 없이 크게, 메뉴 숨기기).
     머리를 사이드바 안쪽 여백(30px) 밖으로 넓혀 양옆 20px을 남기고, 로고(ui/logo.svg, 그림 폭 = 글자 끝)는 남는 폭에 꽉 채운다.
     (12px은 왼쪽 끝에 너무 붙어 보인다는 사용자 지적으로 20px. 예전 50px보다 로고가 크다)
     예전: 로고 그림(250px)이 머리 밖으로 삐져나와 접기 버튼을 덮어서, 마우스를 올려도 메뉴를 숨길 수 없었다. */
  [data-testid="stSidebarHeader"] {padding:1.1rem 0 .7rem 0; margin:0 -10px 12px -10px; height:auto; align-items:center; gap:8px;}
  [data-testid="stSidebarHeader"] > div:first-child, [data-testid="stSidebarHeader"] > div:first-child > div {flex:1 1 auto; min-width:0; margin:0;}
  [data-testid="stSidebarHeader"] img {width:100% !important; height:auto !important; max-width:none !important; max-height:none !important;}
  /* 메뉴 숨기기 버튼: Streamlit 기본은 마우스를 올릴 때만 보여서 있는 줄 몰랐다 → 항상 보이게, 올리면 '메뉴 숨기기' 말풍선 */
  [data-testid="stSidebarCollapseButton"], [data-testid="stSidebarCollapseButton"] * {visibility:visible !important;}
  [data-testid="stSidebarCollapseButton"] {position:relative; flex:0 0 auto; margin:0; padding:0;}
  [data-testid="stSidebarCollapseButton"] button {width:30px; height:30px; margin:0; border:1px solid #25426C; border-radius:8px;}
  [data-testid="stSidebarCollapseButton"] button:hover {background:rgba(255,255,255,.08); border-color:#3D6296;}
  [data-testid="stSidebarCollapseButton"] [data-testid="stIconMaterial"] {color:#9FB3D1;}
  [data-testid="stSidebarCollapseButton"] button:hover [data-testid="stIconMaterial"] {color:#fff;}
  [data-testid="stSidebarCollapseButton"]::after {content:"메뉴 숨기기"; position:absolute; top:calc(100% + 6px); right:0; z-index:10;
      white-space:nowrap; font-size:.72rem; font-weight:600; color:#fff; background:#132A4C; border:1px solid #25426C; border-radius:6px;
      padding:3px 8px; opacity:0; pointer-events:none; transition:opacity .15s;}
  [data-testid="stSidebarCollapseButton"]:hover::after {opacity:1;}
  /* 메뉴를 숨기면 왼쪽 위에 '메뉴 보기' 버튼(글자 포함, 눈에 띄게). 본문은 최대 폭 제한 없이 화면 전체로 넓힌다 */
  [data-testid="stExpandSidebarButton"] {width:auto !important; height:32px; padding:0 12px 0 6px; gap:2px; border:1px solid #C9D6EA;
      border-radius:8px; background:#fff; box-shadow:0 1px 2px rgba(15,27,45,.06);}
  [data-testid="stExpandSidebarButton"]:hover {background:#EEF4FF; border-color:#9DB8E8;}
  [data-testid="stExpandSidebarButton"] [data-testid="stIconMaterial"] {color:#1D4ED8;}
  [data-testid="stExpandSidebarButton"]::after {content:"메뉴 보기"; font-size:.8rem; font-weight:600; color:#1D4ED8;}
  body:has([data-testid="stSidebar"][data-collapsed="true"]) .block-container,
  body:has([data-testid="stSidebar"][data-collapsed="true"]) [data-testid="stMainBlockContainer"] {max-width:none;}
  [data-testid="stSidebarNav"] {padding-bottom:.6rem;}
  [data-testid="stNavSectionHeader"], [data-testid="stNavSectionHeader"] * {color:#8299BC !important; font-size:.72rem !important;
      font-weight:700 !important; letter-spacing:.08em;}
  [data-testid="stSidebarNavLink"] {border-radius:8px; padding-top:.42rem; padding-bottom:.42rem; margin:1px 0;}
  [data-testid="stSidebarNavLink"]:hover {background:rgba(255,255,255,.06);}
  [data-testid="stSidebarNavLink"] span {color:#C2CFE3;}
  [data-testid="stSidebarNavLink"][aria-current="page"] {background:rgba(91,155,255,.16); box-shadow:inset 3px 0 0 #5B9BFF;}
  [data-testid="stSidebarNavLink"][aria-current="page"] span {color:#fff; font-weight:600;}
  /* 인력 현황판의 하위 화면(핵심 인력·장기 인력, 2026-12-14 사용자 요청 '하위 폴더 개념'): 들여 쓰고 왼쪽에 이어진 세로 안내선.
     Streamlit 메뉴는 구역 › 화면 한 단계뿐이라 화면 순서(인력 현황판 바로 아래) + 모양으로 하위처럼 보이게 한다.
     같은 날 사용자 지적 "ㄴ자 연결선이 아마추어 같다" → 항목마다 ㄴ자 대신 부모 아이콘 중심 아래로 이어진 1px 선 하나(트리형 메뉴의
     일반 방식), 지금 화면인 하위 항목은 그 선 위에 파란 2px 표시(다른 항목의 왼쪽 막대 대신), 그때 부모 '인력 현황판' 글자도 밝게 */
  [data-testid="stSidebarNavLink"][href$="/key"], [data-testid="stSidebarNavLink"][href$="/long"] {
      position:relative; margin-left:24px; padding-top:.3rem; padding-bottom:.3rem;}
  [data-testid="stSidebarNavLink"][href$="/key"] span, [data-testid="stSidebarNavLink"][href$="/long"] span {font-size:.9rem;}
  [data-testid="stSidebarNavLink"][href$="/key"]::before, [data-testid="stSidebarNavLink"][href$="/long"]::before {
      content:""; position:absolute; left:-8px; top:-3px; bottom:-3px; width:1px; background:#2A4872; border-radius:1px;}
  [data-testid="stSidebarNavLink"][href$="/key"][aria-current="page"], [data-testid="stSidebarNavLink"][href$="/long"][aria-current="page"] {
      box-shadow:none;}
  [data-testid="stSidebarNavLink"][href$="/key"][aria-current="page"]::before, [data-testid="stSidebarNavLink"][href$="/long"][aria-current="page"]::before {
      left:-8.5px; top:4px; bottom:4px; width:2px; background:#5B9BFF;}
  [data-testid="stSidebarNav"]:has(a[href$="/key"][aria-current="page"], a[href$="/long"][aria-current="page"]) a[href$="/people"] span {
      color:#fff;}
  /* 메뉴 아래 '보기 조건' 상자: 메뉴와 구분되는 테두리 상자 + 작은 제목 */
  section[data-testid="stSidebar"] [class*="st-key-side_"] {background:rgba(255,255,255,.03); border:1px solid #1F3A62;
      border-radius:10px; padding:12px 14px 14px 14px; margin-top:.75rem; gap:.65rem;}
  .side-h {display:flex; align-items:center; gap:7px; font-size:.74rem; font-weight:700; letter-spacing:.06em; color:#8FA6C8;
      padding-bottom:9px; border-bottom:1px solid #1F3A62;}
  .side-h svg {flex-shrink:0;}
  section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"]:has(> .side-h) {margin-bottom:0;}
  section[data-testid="stSidebar"] [data-testid="stWidgetLabel"] * {color:#A9B9D3 !important; font-size:.8rem;}
  .side-foot {font-size:.72rem; color:#8299BC; line-height:1.65; margin-top:1.4rem; padding-top:.9rem; border-top:1px solid #1E3A60;}
  .side-foot b {color:#A9B9D3; font-weight:600;}
</style>
""", unsafe_allow_html=True)

# 인력 찾기 두 모드는 같은 화면 파일을 쓰고, 선택한 하위 메뉴로 모드를 정한다.
find_rec = st.Page("ui/page_find.py", title="신규 프로젝트 추천", icon=":material/person_search:", default=True)   # 기본 화면(주소 /)
find_exp = st.Page("ui/page_find.py", title="경험 조건 검색", icon=":material/manage_search:", url_path="search")
pages = {
    "인력 찾기": [find_rec, find_exp],
    "현황판": [st.Page("ui/page_projects.py", title="프로젝트 현황판", icon=":material/space_dashboard:", url_path="projects"),
              st.Page("ui/page_people.py", title="인력 현황판", icon=":material/groups:", url_path="people"),
              # 2026-12-14 사용자 요청: 인력 현황판의 하위 화면(메뉴에서 들여 씀, 아래 CSS). 처음엔 '장기·핵심 인력' 한 화면이었으나
              # "섞여 있어 관리가 안 된다" → 핵심 인력(현황·승계)과 장기 인력(순환)으로 분리
              st.Page("ui/page_key.py", title="핵심 인력", icon=":material/workspace_premium:", url_path="key"),
              st.Page("ui/page_long.py", title="장기 인력", icon=":material/autorenew:", url_path="long")],
    "수급·채용": [st.Page("ui/page_supply.py", title="인력 수급·채용 검토", icon=":material/balance:", url_path="supply")],
    # 2026-12-14 사용자 요청: 결과를 웹앱에서 직접 보게(1부 가설 검증·검출력 모의 실험·2부 추천 백테스트)
    "분석": [st.Page("ui/page_results.py", title="분석 결과", icon=":material/insights:", url_path="results")],
    # 2026-12-14 사용자 요청: 상세 사용 설명서는 웹앱 안에(제출 문서 6장 웹앱 설명서는 화면별 설계 이유)
    "도움말": [st.Page("ui/page_guide.py", title="사용 설명서", icon=":material/menu_book:", url_path="guide")],
}
st.session_state["nav_pages"] = {p.url_path: p for sec in pages.values() for p in sec}     # 사용 설명서의 '화면 열기' 링크용
nav = st.navigation(pages, expanded=True)
st.session_state["find_mode"] = "경험 조건 검색" if nav.url_path == "search" else "신규 프로젝트 추천"
nav.run()

with st.sidebar:
    st.markdown('<div class="side-foot"><b>가상데이터 · 기준월 2026-12</b><br>'
                '본부 인사담당자·경영진용<br>'          # 12-14 사용자 요청: 용도와 안내 문장을 줄을 나눠 표시
                '추천은 의사결정 보조, 최종 배치는 사람이 결정<br>'   # 메뉴 폭(240px)에 한 줄로 들어가게 줄임(209px)
                '사용법은 <b>도움말 › 사용 설명서</b>에 있습니다.</div>', unsafe_allow_html=True)
