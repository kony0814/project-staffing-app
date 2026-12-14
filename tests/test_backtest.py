r"""추천 백테스트 검증: 정보 누출 차단, 가용 처리, 미충원 처리, CPI 환산 공식, 1부 결과 일치.

실행: .venv\Scripts\python.exe -m unittest discover -s tests -v
"""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import backtest as bt  # noqa: E402
import recommender as rc  # noqa: E402

JOB = "공사-배관"
W = (0.40, 0.35, 0.25)


def toy():
    """손으로 답을 아는 작은 자료. T(대상, 착수 100)는 X·C·R. 후보 E1~E5(전원 공사-배관, 입사 0)."""
    people = pd.DataFrame({"person_id": [f"E{i}" for i in range(1, 6)], "group": "공사", "job": JOB,
                           "hire_month": 0, "rating": 3.0})
    projects = pd.DataFrame([
        ("H1", "X", "C", "R", 0, 50), ("H2", "X", "C2", "R2", 0, 50), ("H3", "Y", "C3", "R3", 60, 140),
        ("L", "X", "C", "R", 120, 160), ("T", "X", "C", "R", 100, 111)],
        columns=["project_id", "product", "client", "region", "start_month", "end_month"])
    projects["months"] = projects["end_month"] - projects["start_month"] + 1
    projects["analysis_sample"] = projects["project_id"] == "T"
    rows = [("H1", "E2", 0, 50), ("H1", "E3", 0, 50), ("H3", "E3", 60, 140), ("H2", "E4", 0, 50),
            ("L", "E1", 120, 160)]                                  # L은 착수 이후 프로젝트(누출되면 E1이 만점 후보가 된다)
    team = [("T", "E4", 100, 111)]
    a = pd.DataFrame([(p, e, "공사", JOB, s, en, en - s + 1) for p, e, s, en in rows + team],
                     columns=["project_id", "person_id", "group", "job", "start_month", "end_month", "man_months"])
    return rc.build_data(people, projects, a), projects.set_index("project_id").loc["T"].rename("T").reset_index() \
        .set_index("index")["T"].to_dict()


def proj_series(data, pid):
    return data.projects[data.projects["project_id"] == pid].iloc[0]


class Leakage(unittest.TestCase):
    def test_known_view_hides_target_and_later_projects(self):
        data, _ = toy()
        kd = bt.known_view(data, 100)
        self.assertEqual(set(kd.assignments["project_id"]), {"H1", "H2", "H3"})   # T(100~)·L(120~)는 숨김
        self.assertTrue((kd.assignments["start_month"] < 100).all())

    def test_later_full_match_does_not_raise_score(self):
        data, _ = toy()
        req = rc.Request(product="X", client="C", region="R", group="공사", job=JOB, start_month=100, months=12,
                         headcount=1, weights=W, decision_month=100, flex_months=0)
        t = rc.recommend(req, bt.known_view(data, 100), "전체").set_index("person_id")
        self.assertEqual(t.loc["E1", "score"], 0.0)          # L의 완전 일치 경험이 보이지 않아야 한다
        self.assertEqual(t.loc["E2", "score"], 100.0)

    def test_target_own_history_not_counted_as_experience(self):
        data, _ = toy()
        req = rc.Request(product="X", client="C", region="R", group="공사", job=JOB, start_month=100, months=12,
                         headcount=1, weights=W, decision_month=100, flex_months=0)
        t = rc.experience_scores(req, bt.known_view(data, 100)).set_index("person_id")
        self.assertFalse(t.loc["E4", "similar"])             # E4의 경험은 H2(상품만 일치)뿐, T는 보이지 않는다


class RunProject(unittest.TestCase):
    def test_hand_case_one_slot(self):
        data, _ = toy()
        jobs, s = bt.run_project(data, proj_series(data, "T"), W, np.random.default_rng(1), n_random=20)
        self.assertEqual(int(jobs.loc[0, "n"]), 1)
        self.assertEqual(int(jobs.loc[0, "n_rec"]), 1)
        self.assertAlmostEqual(s["x_actual"], 0.0)           # 실제 팀 E4는 유사경험자가 아니다
        self.assertAlmostEqual(s["x_rec"], 1.0)              # 추천 E2는 완전 일치(유사경험자)
        self.assertAlmostEqual(s["delta"], 1.0)
        self.assertEqual(s["hit"], 0.0)
        self.assertEqual(s["shortfall"], 0)

    def test_busy_candidate_excluded_and_shortfall_counted_conservatively(self):
        data, _ = toy()
        a = data.assignments
        extra = pd.DataFrame([("T", e, "공사", JOB, 100, 111, 12) for e in ("E1", "E2", "E3", "E5")],
                             columns=["project_id", "person_id", "group", "job", "start_month", "end_month", "man_months"])
        extra["rate"] = 1.0
        extra["key_role"] = np.nan
        for c in ("product", "client", "region"):
            extra[c] = "X" if c == "product" else ("C" if c == "client" else "R")
        data2 = rc.Data(data.people, data.projects, pd.concat([a, extra], ignore_index=True))
        jobs, s = bt.run_project(data2, proj_series(data2, "T"), W, np.random.default_rng(1), n_random=20)
        row = jobs.iloc[0]
        self.assertEqual(int(row["n"]), 5)
        self.assertEqual(int(row["pool"]), 4)                # E3은 H3 때문에 요청 기간에 비어 있지 않다
        self.assertEqual(int(row["shortfall"]), 1)
        self.assertEqual(int(row["sim_rec"]), 1)             # 유사경험자는 E2뿐
        self.assertAlmostEqual(s["x_rec"], 1 * 12 / (5 * 12))    # 미충원도 분모에 넣는다
        self.assertAlmostEqual(s["x_actual"], 2 / 5)         # 실제 팀: E2·E3가 유사경험자
        self.assertLess(s["delta"], 0)

    def test_same_seed_same_random_baseline(self):
        data, _ = toy()
        s1 = bt.run_project(data, proj_series(data, "T"), W, np.random.default_rng(7), n_random=50)[1]
        s2 = bt.run_project(data, proj_series(data, "T"), W, np.random.default_rng(7), n_random=50)[1]
        self.assertEqual(s1["x_rand"], s2["x_rand"])


class Stats(unittest.TestCase):
    EST = bt.H1Estimate(beta=0.0148, se=0.0099, sd_x=0.169)

    def test_cpi_change_formula(self):
        c = bt.cpi_change(0.169, self.EST)                    # 투입률 1표준편차 상승
        self.assertAlmostEqual(c["z"], 1.0)
        self.assertAlmostEqual(c["point"], (np.exp(0.0148) - 1) * 100, places=6)
        self.assertAlmostEqual(c["lo"], (np.exp(0.0148 - 1.96 * 0.0099) - 1) * 100, places=6)
        self.assertLess(c["lo"], 0)                           # 구간이 0을 포함(비유의)
        self.assertEqual(bt.cpi_change(0.0, self.EST)["point"], 0.0)
        self.assertAlmostEqual(bt.cpi_change(0.338, self.EST)["z"], 2.0)

    def test_load_h1_estimate_from_part1_results(self):
        e = bt.load_h1_estimate()
        # 2026-12-10 1부 재생성(인력 투입 규모 규칙) 후 값. 예전 0.0148 / 0.0099 / 0.169
        self.assertAlmostEqual(e.beta, 0.0175)
        self.assertAlmostEqual(e.se, 0.0097)
        self.assertAlmostEqual(e.sd_x, 0.203)

    def test_bootstrap_ci(self):
        lo, hi = bt.bootstrap_ci(np.array([0.2, 0.2, 0.2]))
        self.assertAlmostEqual(lo, 0.2)
        self.assertAlmostEqual(hi, 0.2)
        lo, hi = bt.bootstrap_ci(np.array([1.0, 2.0, 3.0, 4.0]))
        self.assertTrue(1.0 <= lo <= 2.5 <= hi <= 4.0)


class RealData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = rc.load_data()

    def test_select_targets_latest_started_sample(self):
        t = bt.select_targets(self.data.projects)
        self.assertEqual(len(t), bt.N_TARGETS)
        self.assertTrue((t["analysis_sample"] == True).all())             # noqa: E712
        self.assertTrue(t["start_month"].is_monotonic_increasing)
        s = self.data.projects[self.data.projects["analysis_sample"] == True]   # noqa: E712
        cutoff = t["start_month"].min()
        self.assertTrue((s[~s["project_id"].isin(t["project_id"])]["start_month"] <= cutoff).all())   # 더 늦게 착수한 표본이 빠지지 않았다

    def test_recomputed_actual_rate_matches_part1(self):
        for pid in ("P145", "P144"):
            p = proj_series(self.data, pid)
            _, s = bt.run_project(self.data, p, W, np.random.default_rng(1), n_random=5)
            self.assertAlmostEqual(s["x_actual_true"], float(p["sim_rate"]), places=6, msg=pid)   # 1부·2부 규칙 일치

    def test_no_double_booking_in_recommended_pool(self):
        """추천 후보는 요청 기간 내내 비어 있고, 요청 시작 전에 시작한 투입만 본다."""
        p = proj_series(self.data, "P145")
        ref = int(p["start_month"])
        kd = bt.known_view(self.data, ref)
        a = self.data.assignments[self.data.assignments["project_id"] == "P145"]
        job = a["job"].iloc[0]
        g = a[a["job"] == job]
        req = rc.Request(product=p["product"], client=p["client"], region=p["region"], group=g["group"].iloc[0], job=job,
                         start_month=int(g["start_month"].min()), months=int(round(g["man_months"].mean())),
                         headcount=len(g), weights=W, decision_month=ref, flex_months=0)
        pool = rc.recommend(req, kd, "즉시 가용")
        ld = rc.monthly_load(kd.assignments[kd.assignments["person_id"].isin(pool["person_id"])], req.start_month, req.end_month)
        self.assertEqual(len(ld), 0)                         # 즉시 가용 후보는 요청 기간에 기존 투입이 아예 없다(투입률 100% 단위)


if __name__ == "__main__":
    unittest.main()
