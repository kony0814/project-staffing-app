"""'사용 설명서' 화면(도움말 › 사용 설명서, 2026-12-14 사용자 요청: 상세 사용법은 웹앱 안에)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from streamlit.testing.v1 import AppTest  # noqa: E402


class GuideTest(unittest.TestCase):
    def test_guide_page_renders_with_tab_per_screen(self):
        at = AppTest.from_file(str(ROOT / "ui" / "page_guide.py"), default_timeout=120).run()
        self.assertEqual([e.value for e in at.exception], [])
        self.assertEqual(len(at.tabs), 8)                         # 메뉴의 업무 화면 8개마다 탭 하나
        labels = [t.label for t in at.tabs]
        self.assertEqual(labels, ["신규 프로젝트 추천", "경험 조건 검색", "프로젝트 현황판", "인력 현황판", "핵심 인력", "장기 인력",
                                  "인력 수급·채용 검토", "분석 결과"])
        md = " ".join(m.value for m in at.markdown)
        for s in ("표에 보일 범위만", "먼저 고른 배치가 우선", "직무별 max(0, 소요 − 가용)의 합", "번아웃 판정이 아닙니다", "CSV로 내려받아"):
            self.assertIn(s, md)
        self.assertNotIn("**'", md)                               # 따옴표 안 굵게는 마크다운에서 깨진다
        # 화면 구성 장표(12-14 사용자 요청): 탭마다 번호 캡처 + 같은 수의 번호 설명
        from ui.guide_regions import REGIONS, SHOT
        self.assertEqual(md.count('class="gl-n"'), sum(len(r) for r in REGIONS.values()))
        for path, regs in REGIONS.items():
            self.assertTrue((ROOT / "ui" / "guide_img" / f"anno_{SHOT[path]}.png").exists(), path)
            self.assertGreaterEqual(len(regs), 4, path)
            for _, title, _ in regs:
                self.assertIn(title.split(" (")[0], md)

    def test_guide_in_menu_and_images_exist(self):
        src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn('url_path="guide"', src)
        self.assertIn('"도움말"', src)
        self.assertIn('st.session_state["nav_pages"]', src)       # '화면 열기' 링크가 같은 세션으로 이동
        for f in ("m1_jobreq_status_after.png", "m1_cand.png", "m3_list_detail.png", "m4_list_detail.png", "m7_jobs.png"):
            self.assertTrue((ROOT / "ui" / "guide_img" / f).exists(), f)
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
        self.assertEqual([e.value for e in at.exception], [])


if __name__ == "__main__":
    unittest.main()
