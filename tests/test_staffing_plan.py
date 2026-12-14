"""인력 확보 산정 모듈(src/staffing_plan.py) 단위 시험 — 2026-12-14 정합성 개선 요구사항의 TC를 계산 단위에서 확인.

실행: .venv\\Scripts\\python.exe -m unittest discover -s tests
"""
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src import staffing_plan as SP  # noqa: E402

S = 2027 * 12          # 프로젝트 착수 2027-01
M = 12                 # 12개월


def flat_job(job="공사 총괄", ws=2, we=11, booked=0, open_=1, rate=1.0) -> SP.JobPlan:
    """구간(프로젝트 월 ws~we) 안 요청 투입률이 일정한 공종."""
    shape = np.zeros(M)
    shape[ws:we + 1] = rate
    return SP.JobPlan(job, S, M, S + ws, S + we, booked, open_, shape)


def pick(pid, state=SP.AVAILABLE, start=None, similar=False, seq=0, reserved=False, duplicate=False):
    return SP.Pick(pid, state, start, similar, seq, reserved, duplicate)


class AvailState(unittest.TestCase):
    def test_mapping_keeps_recommender_values(self):
        self.assertEqual(SP.avail_state("즉시 가용", S), SP.AVAILABLE)
        self.assertEqual(SP.avail_state("4개월 후 가용", S + 4), SP.DELAYED)
        self.assertEqual(SP.avail_state("불가", np.nan), SP.CONFLICT)
        self.assertEqual(SP.avail_state(None), SP.UNKNOWN)
        self.assertEqual(SP.avail_state("4개월 후 가용", np.nan), SP.UNKNOWN)     # 시작월 모름


class StaffingTC(unittest.TestCase):
    def setUp(self):
        self.jp = flat_job()                       # 2027-03 ~ 2027-12, 10개월, 요청 1명
        self.base = SP.compute([self.jp], {})

    def test_tc01_available_adds_heads_and_mm(self):
        r = SP.compute([self.jp], {"공사 총괄": [pick("A")]})
        self.assertEqual((r.placed_ok, r.unfilled), (1, 0))
        self.assertAlmostEqual(r.secured_mm - self.base.secured_mm, 10.0)
        self.assertEqual(r.fill_rate, 1.0)

    def test_tc02_delayed_counts_only_available_months(self):
        """4개월 늦게(2027-07) 투입 가능 → 시작일 기준 충원 없음, 일정 조정 1명, 확보 6 M/M(예전 10)."""
        r = SP.compute([self.jp], {"공사 총괄": [pick("B", SP.DELAYED, S + 6)]})
        self.assertEqual((r.placed_ok, r.placed_delayed, r.unfilled), (0, 1, 1))
        self.assertAlmostEqual(r.secured_mm, 6.0)
        p = r.people[0]
        self.assertEqual((p.actual_start, p.actual_end, p.delay), (S + 6, S + 11, 4))

    def test_tc03_conflict_is_review_only(self):
        r = SP.compute([self.jp], {"공사 총괄": [pick("C", SP.CONFLICT)]})
        self.assertEqual((r.placed_ok, r.review, r.unfilled), (0, 1, 1))
        self.assertAlmostEqual(r.secured_mm, 0.0)
        self.assertEqual(r.people[0].pick, SP.REVIEW)

    def test_tc04_unknown_is_review_only(self):
        r = SP.compute([self.jp], {"공사 총괄": [pick("U", SP.UNKNOWN)]})
        self.assertEqual((r.review, r.placed_ok), (1, 0))
        self.assertAlmostEqual(r.secured_mm, 0.0)
        self.assertIn("정보 부족", r.people[0].reason)

    def test_tc05_overflow_becomes_reserve(self):
        r = SP.compute([self.jp], {"공사 총괄": [pick("A", seq=1), pick("B", seq=2)]})
        self.assertEqual((r.placed_ok, r.reserve), (1, 1))
        self.assertEqual(r.newly_reserved, {"공사 총괄": ["B"]})
        self.assertLessEqual(r.fill_rate, 1.0)
        self.assertAlmostEqual(r.secured_mm, 10.0)                      # 예비는 확보에 없음

    def test_tc06_swap_reserve_and_placed(self):
        """A 배치 예정·B 예비 → 교체(A 예비, B 해제) 뒤 B가 배치 예정, 지표 다시 계산."""
        jp = flat_job()
        before = SP.compute([jp], {"공사 총괄": [pick("A", seq=1, similar=True), pick("B", SP.DELAYED, S + 6, seq=2, reserved=True)]})
        after = SP.compute([jp], {"공사 총괄": [pick("A", seq=1, similar=True, reserved=True), pick("B", SP.DELAYED, S + 6, seq=2)]})
        self.assertEqual({p.person_id: p.pick for p in after.people}, {"A": SP.RESERVE, "B": SP.PLACED})
        self.assertAlmostEqual(before.secured_mm, 10.0)
        self.assertAlmostEqual(after.secured_mm, 6.0)
        self.assertEqual(before.similar_rate, 1.0)
        self.assertEqual(after.similar_rate, 0.0)                       # B는 유사경험 아님 → 0%(분모 6 M/M)

    def test_no_auto_promotion_when_placed_removed(self):
        """배치 예정자를 해제해도 예비는 그대로(예비 표시가 남아 있으면)."""
        r = SP.compute([self.jp], {"공사 총괄": [pick("B", seq=2, reserved=True)]})
        self.assertEqual(r.people[0].pick, SP.RESERVE)
        self.assertEqual(r.unfilled, 1)

    def test_tc11_overlap_excess_excluded(self):
        """다른 프로젝트에 먼저 50% 배치 예정 → 이 프로젝트 확보는 남은 50%만."""
        load = np.zeros(M)
        load[2:12] = 0.5
        r = SP.compute([self.jp], {"공사 총괄": [pick("A")]}, loads={"A": load})
        self.assertAlmostEqual(r.secured_mm, 5.0)
        self.assertIn("겹친", r.people[0].reason)

    def test_tc12_similar_rate_zero_denominator(self):
        self.assertIsNone(self.base.similar_rate)
        r = SP.compute([self.jp], {"공사 총괄": [pick("C", SP.CONFLICT, similar=True)]})
        self.assertIsNone(r.similar_rate)

    def test_tc13_start_after_window_end_is_zero(self):
        r = SP.compute([self.jp], {"공사 총괄": [pick("L", SP.DELAYED, S + 14)]})
        self.assertAlmostEqual(r.secured_mm, 0.0)
        self.assertIsNone(r.people[0].actual_start)

    def test_tc17_unselect_restores(self):
        r = SP.compute([self.jp], {"공사 총괄": []})
        for k in ("placed_ok", "unfilled", "secured_mm", "fill_rate", "mm_rate"):
            self.assertEqual(getattr(r, k), getattr(self.base, k), k)

    def test_tc18_zero_request_and_empty(self):
        jp0 = flat_job(open_=0, booked=0)
        r = SP.compute([jp0], {"공사 총괄": [pick("A")]})
        self.assertEqual((r.unfilled, r.placed_ok, r.reserve), (0, 0, 1))
        self.assertIsNone(r.fill_rate)
        self.assertIsNone(r.mm_rate)
        self.assertEqual(SP.compute([], {}).plan_heads, 0)

    def test_tc19_partial_rate(self):
        """요청 투입률 60%, 기존 투입 70%인 달은 잔여 30%만."""
        jp = flat_job(rate=0.6)
        load = np.zeros(M)
        load[2:7] = 0.7
        r = SP.compute([jp], {"공사 총괄": [pick("A")]}, loads={"A": load})
        self.assertAlmostEqual(r.secured_mm, 5 * 0.3 + 5 * 0.6)

    def test_rates_never_exceed_100_and_unfilled_never_negative(self):
        jp = flat_job(booked=1, open_=1)
        r = SP.compute([jp], {"공사 총괄": [pick("A", seq=1), pick("B", seq=2), pick("C", seq=3)]})
        self.assertLessEqual(r.fill_rate, 1.0)
        self.assertLessEqual(r.mm_rate, 1.0)
        self.assertGreaterEqual(r.unfilled, 0)
        self.assertEqual(r.notes, [])

    def test_surplus_job_does_not_cover_other_job(self):
        a, b = flat_job("공사-배관", open_=1), flat_job("공사-전기", open_=2)
        r = SP.compute([a, b], {"공사-배관": [pick("A", seq=1), pick("B", seq=2)], "공사-전기": [pick("C", seq=3)]})
        self.assertEqual(r.unfilled, 1)         # 배관 예비 1명이 전기 부족 1명을 메우지 않음


class KeyRoles(unittest.TestCase):
    def test_status_and_one_person_one_role(self):
        plans = [flat_job("사업", 0, 11, open_=2), flat_job("공사 총괄"), flat_job("설계 총괄", 0, 5)]
        r = SP.compute(plans, {"사업": [pick("P1", seq=1), pick("P2", seq=2)],
                               "공사 총괄": [pick("K1", SP.DELAYED, S + 5, seq=3)]})
        vac = [("PM", "사업"), ("공무팀장", "사업"), ("공사팀장", "공사 총괄"), ("EM", "설계 총괄")]
        st = SP.key_role_status(vac, set(), {"PM": "P1", "공무팀장": "P1", "공사팀장": "K1"}, r)
        self.assertEqual(st, {"PM": SP.KR_PICKED, "공무팀장": SP.KR_REVIEW, "공사팀장": SP.KR_DELAY, "EM": SP.KR_NONE})
        self.assertEqual(SP.key_role_status(vac, {"EM"}, {}, r)["EM"], SP.KR_BOOKED)


class Overlaps(unittest.TestCase):
    def test_tc20_same_person_two_projects(self):
        a = SP.Placement("P1", "사업", "X", 1, {S + i: 1.0 for i in range(0, 6)})
        b = SP.Placement("P2", "사업", "X", 2, {S + i: 1.0 for i in range(3, 9)})
        ov = SP.overlaps([a, b])
        self.assertEqual(len(ov), 1)
        o = ov[0]
        self.assertEqual((o["projects"], o["period"], o["months"]), (["P1", "P2"], (S + 3, S + 5), 3))
        self.assertAlmostEqual(o["total"], 2.0)
        self.assertAlmostEqual(o["excess"], 1.0)
        # 먼저 잡은 P1이 우선: P2 확보 계산에는 P1 투입이 기존 투입으로 들어간다
        pl = SP.prior_load([a, b], "P2", "X", 2, S, M)
        self.assertEqual(pl[3:6].tolist(), [1.0, 1.0, 1.0])
        self.assertEqual(SP.prior_load([a, b], "P1", "X", 1, S, M).sum(), 0)

    def test_no_overlap_when_under_100(self):
        a = SP.Placement("P1", "사업", "X", 1, {S: 0.5})
        b = SP.Placement("P2", "사업", "X", 2, {S: 0.5})
        self.assertEqual(SP.overlaps([a, b]), [])


if __name__ == "__main__":
    unittest.main()
