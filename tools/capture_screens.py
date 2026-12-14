r"""앱 화면 캡처(보고서용·점검용). 앱이 http://localhost:8501 에서 돌고 있어야 한다.

Playwright는 프로젝트 .venv가 아니라 별도 환경에 설치해 쓴다(브라우저는 설치된 Edge 사용):
    python -m venv %TEMP%\pwenv
    %TEMP%\pwenv\Scripts\python.exe -m pip install playwright
    %TEMP%\pwenv\Scripts\python.exe tools\capture_screens.py screenshots            # 첫 화면(1600x1000) 8장
    %TEMP%\pwenv\Scripts\python.exe tools\capture_screens.py screenshots\full --full  # 8장 전체 길이
    --scale 2 를 붙이면 2배 해상도(보고서 PDF에 넣을 때 글자가 선명하다)

2026-12-14: 화면 7개(핵심 인력 /key, 장기 인력 /long 추가), --scale 추가, --full은 모두. 같은 날 분석 결과(/results) 추가 → 8개, 사용 설명서(/guide) 추가 → 9개.
"""
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://localhost:8501"
PAGES = [("1_인력찾기_신규프로젝트추천", ""), ("2_인력찾기_경험조건검색", "search"), ("3_현황판_프로젝트", "projects"),
         ("4_현황판_인력", "people"), ("5_현황판_인력_핵심인력", "key"), ("6_현황판_인력_장기인력", "long"),
         ("7_수급채용_인력수급채용검토", "supply"), ("8_분석_분석결과", "results"),
         ("9_도움말_사용설명서", "guide")]
W, H = 1600, 1000


def main(out: Path, full: bool, scale: float) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge")
        for name, path in PAGES:
            pg = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=scale)
            pg.goto(f"{BASE}/{path}")
            pg.wait_for_selector('[data-testid="stSidebarNav"]', timeout=60000)
            pg.wait_for_timeout(1500)
            pg.wait_for_function("() => !document.querySelector('[data-testid=\"stStatusWidget\"]')", timeout=180000)
            if path in ("", "search"):     # 인력 찾기는 계산이 끝나야 위 지표 카드가 채워진다
                pg.wait_for_selector(".tile", timeout=180000)
            pg.wait_for_timeout(3000)
            if full:     # 본문 전체 높이로 늘려 한 장에 담는다(Streamlit 본문은 안쪽 스크롤이라 창 높이를 늘린다)
                h = pg.evaluate("() => document.querySelector('[data-testid=\"stMain\"]').scrollHeight")
                pg.set_viewport_size({"width": W, "height": min(int(h) + 50, 6000)})
                pg.wait_for_timeout(3000)
            pg.screenshot(path=str(out / f"{name}.png"))
            print("saved", out / f"{name}.png")
            pg.close()
        b.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?", default="screenshots")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--scale", type=float, default=1.0)
    a = ap.parse_args()
    main(Path(a.out), a.full, a.scale)
