"""'분석 결과' 화면(2026-12-14): 결과 파일을 읽은 값이 보고한 숫자와 같은지, 화면이 오류 없이 그려지는지."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

import results_view as R  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402


class ResultsViewTest(unittest.TestCase):
    def test_part1_numbers_match_report(self):
        p1 = R.load_part1()
        x = p1.reg[p1.reg["변수"] == "투입률(z)"].iloc[0]
        self.assertAlmostEqual(x["계수"], 0.0175)
        self.assertAlmostEqual(x["SE"], 0.0097)
        self.assertAlmostEqual(x["t"], 1.7998)
        self.assertAlmostEqual(x["p"], 0.076, places=3)               # t분포 자유도 80 − 7 = 73
        self.assertEqual((p1.n, p1.df_resid), (80, 73))
        self.assertAlmostEqual(x["하한"], 0.0175 - 1.959964 * 0.0097, places=6)
        self.assertEqual((p1.r2, p1.sd_pp, p1.cpi_per_sd), (0.337, 20.3, 1.76))
        self.assertEqual(list(p1.models["모형"]), ["주모형(군집 통제)", "경력 제외", "군집 대신 금액·난이도", "통제 없음"])
        self.assertTrue((p1.models["계수"] > 0).all())
        self.assertEqual(len(p1.clusters), 3)
        self.assertIn("p = 0.057", p1.within_note)

    def test_sim_and_backtest_numbers(self):
        s = R.load_sim()
        self.assertEqual(s.sealed, "큰 효과")
        row = s.table[(s.table["시나리오"] == "큰 효과") & s.table["모형"].str.startswith("주모형")].iloc[0]
        self.assertEqual(row["유의 판정(%)"], 56.2)
        b = R.load_backtest()
        self.assertEqual(R.num(b.weights.iloc[0]["실제"]), 35.8)
        self.assertEqual(R.num(b.weights.iloc[0]["추천"]), 69.5)
        self.assertEqual((b.cpi_pct, b.cpi_lo, b.cpi_hi), (2.94, -0.25, 6.24))
        self.assertEqual(len(b.projects), 15)
        self.assertTrue((b.projects["delta"] > 0).all())

    def test_power_by_sample_size(self):
        """06 보충 모의 실험(12-14): 본 분석 80건은 그대로, n만 바꿔 검출률을 본다."""
        pw = R.load_power()
        t = pw.table.set_index("표본")
        self.assertEqual(list(t.index), [80, 135, 190, 300])
        self.assertEqual(pw.n80, 135)                                     # 큰 효과 80% 이상 검출되는 가장 작은 표본
        self.assertTrue(t["큰 효과 검출률(%)"].is_monotonic_increasing)
        self.assertTrue(t["효과 0 거짓 판정 · 통제 없음(%)"].is_monotonic_increasing)   # 데이터를 늘려도 혼동은 남는다
        self.assertTrue((t["효과 0 거짓 판정 · 주모형(%)"] < 2.5).all())               # 양(+) 방향 거짓 판정은 양측 5%의 절반 아래
        self.assertEqual((t.loc[135, "큰 효과 검출률(%)"], t.loc[190, "큰 효과 검출률(%)"]), (80.6, 93.5))

    def test_scatter_data_is_analysis_sample(self):
        d = R.scatter_data()
        self.assertEqual(len(d), 80)
        self.assertEqual(d.groupby("cluster").size().to_dict(), {1: 15, 2: 40, 3: 25})
        self.assertAlmostEqual(d["sim_rate"].std() * 100, 20.3, places=1)    # 표준화 단위(1SD = 20.3%p)와 같은 자료

    def test_page_renders_and_menu(self):
        at = AppTest.from_file(str(ROOT / "ui" / "page_results.py"), default_timeout=120).run()
        self.assertEqual([e.value for e in at.exception], [])
        md = " ".join(m.value for m in at.markdown)
        for s in ("+1.76", "0.0175", "56.2", "35.8 → 69.5", "+2.94", "기본 40·35·25", "동일 1/3씩", "80.6%", "약 7년 / 약 5년", "1.8배"):
            self.assertIn(s, md)
        self.assertIn('url_path="results"', (ROOT / "app.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
