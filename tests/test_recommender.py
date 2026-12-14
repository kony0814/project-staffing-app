"""2부 추천 로직 검증 (계획서 4.4): 사례 20건 이상, 그중 점수·인월 수기 계산 대조 10건.

실행: .venv\\Scripts\\python.exe -m unittest discover -s tests -v
"""
import math
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import recommender as rc  # noqa: E402

M = rc.to_month
START = M(2026, 1)

# 신규 요청: 석유화학 · 민간01 · 충청권, 공사 배관, 2026-01부터 12개월
REQ = rc.Request(product="석유화학", client="민간01", region="충청권",
                 group="공사", job="배관", start_month=START, months=12)

PROJECTS = pd.DataFrame([
    # id, 상품, 발주처, 지역            신규 요청과의 일치
    ("P1", "석유화학", "민간01", "충청권"),   # 3개 (상품·발주처·지역)
    ("P2", "석유화학", "민간01", "호남권"),   # 2개 (상품·발주처)
    ("P3", "석유화학", "공공01", "호남권"),   # 1개 (상품)
    ("P4", "발전", "공공02", "영남권"),       # 0개
    ("P5", "정유", "민간01", "충청권"),       # 2개 (발주처·지역)
    ("PX", "석유화학", "민간01", None),       # 지역 정보 누락
], columns=["project_id", "product", "client", "region"])


def person(pid, group="공사", job="배관", hire=M(2010, 1)):
    return dict(person_id=pid, group=group, job=job, hire_month=hire)


def asg(pid, proj, s, e, group="공사", job="배관", rate=None, role=None):
    d = dict(project_id=proj, person_id=pid, group=group, job=job, start_month=s, end_month=e)
    if rate is not None:
        d["rate"] = rate
    if role is not None:
        d["key_role"] = role
    return d


def build(people, assigns):
    a = pd.DataFrame(assigns)
    if "rate" in a.columns:
        a["rate"] = a["rate"].fillna(1.0)
    return rc.build_data(pd.DataFrame(people), PROJECTS, a)


def row(table, pid):
    return table[table["person_id"] == pid].iloc[0]


class ScoreHandCalc(unittest.TestCase):
    """수기 계산 대조 (가중치 1/3씩 또는 지정값)."""

    def setUp(self):
        old = (M(2020, 1), M(2020, 12))
        self.data = build(
            [person("A"), person("B"), person("C"), person("D"), person("E")],
            [asg("A", "P1", *old),                       # 3개 일치
             asg("B", "P2", *old),                       # 상품+발주처
             asg("C", "P3", *old),                       # 상품만
             asg("D", "P2", *old), asg("D", "P3", *old),  # 두 건: 최댓값을 써야 함
             asg("E", "P5", *old)])                      # 발주처+지역

    def test_01_세기준_모두_일치는_100점(self):
        self.assertEqual(row(rc.experience_scores(REQ, self.data), "A")["score"], 100.0)

    def test_02_두기준_일치_균등가중치는_66점7(self):
        self.assertEqual(row(rc.experience_scores(REQ, self.data), "B")["score"], 66.7)

    def test_03_한기준_일치는_33점3(self):
        self.assertEqual(row(rc.experience_scores(REQ, self.data), "C")["score"], 33.3)

    def test_04_여러_프로젝트는_합이_아니라_최댓값(self):
        # 66.7 + 33.3 = 100 이 아니라 max(66.7, 33.3) = 66.7
        self.assertEqual(row(rc.experience_scores(REQ, self.data), "D")["score"], 66.7)

    def test_05_가중치_0_5_0_3_0_2_수기값(self):
        r = rc.Request(**{**REQ.__dict__, "weights": (0.5, 0.3, 0.2)})
        t = rc.experience_scores(r, self.data)
        self.assertEqual(row(t, "B")["score"], 80.0)   # 상품 0.5 + 발주처 0.3
        self.assertEqual(row(t, "C")["score"], 50.0)   # 상품 0.5
        self.assertEqual(row(t, "E")["score"], 50.0)   # 발주처 0.3 + 지역 0.2

    def test_06_가중치_0_2_0_5_0_3_수기값(self):
        r = rc.Request(**{**REQ.__dict__, "weights": (0.2, 0.5, 0.3)})
        t = rc.experience_scores(r, self.data)
        self.assertEqual(row(t, "C")["score"], 20.0)
        self.assertEqual(row(t, "E")["score"], 80.0)
        self.assertEqual(row(t, "B")["score"], 70.0)

    def test_07_유사경험자_판정은_가중치와_무관(self):
        for w in [(1 / 3, 1 / 3, 1 / 3), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.2, 0.5, 0.3)]:
            r = rc.Request(**{**REQ.__dict__, "weights": w})
            t = rc.experience_scores(r, self.data)
            self.assertTrue(row(t, "B")["similar"], w)    # 2개 일치
            self.assertTrue(row(t, "E")["similar"], w)    # 2개 일치
            self.assertFalse(row(t, "C")["similar"], w)   # 1개 일치

    def test_08_발주처_지역만_일치하면_점수는_0이어도_유사경험자(self):
        r = rc.Request(**{**REQ.__dict__, "weights": (1.0, 0.0, 0.0)})
        e = row(rc.experience_scores(r, self.data), "E")
        self.assertEqual(e["score"], 0.0)
        self.assertTrue(e["similar"])

    def test_09_근거_프로젝트와_일치_기준_표시(self):
        t = rc.experience_scores(REQ, self.data)
        b = row(t, "B")
        self.assertEqual(b["evidence_project"], "P2")
        self.assertEqual(b["evidence_match"], "상품·발주처")
        self.assertEqual(b["evidence_period"], "2020-01 ~ 2020-12")

    def test_10_인월_계산_수기_대조(self):
        # 공사 배관 12개월 2명(1명 유사) + 설계 구조 6개월 1명(비유사) = 12 + 12 + 6 = 30인월, 유사 12인월 -> 0.4
        sel = pd.DataFrame({"person_id": ["A", "B", "Z"], "job": ["배관", "배관", "구조"],
                            "similar": [True, False, False]})
        s = rc.plan_summary(sel, {"배관": 2, "구조": 1}, {"배관": 12, "구조": 6})
        self.assertEqual(s["planned_mm"], 12 + 12 + 6)
        self.assertEqual(s["similar_mm"], 12)
        self.assertAlmostEqual(s["similar_rate"], 0.4)


class ExperienceRules(unittest.TestCase):
    def test_11_이력_없음은_0점과_관련_이력_없음(self):
        t = rc.experience_scores(REQ, build([person("N")], [asg("Q", "P1", 1, 2)]))
        r = row(t, "N")
        self.assertEqual((r["score"], r["exp_status"]), (0.0, "관련 이력 없음"))

    def test_12_정보_누락은_확인_필요(self):
        d = build([person("N")], [asg("N", "PX", M(2020, 1), M(2020, 12))])
        r = row(rc.experience_scores(REQ, d), "N")
        self.assertEqual(r["exp_status"], "확인 필요")
        self.assertEqual(r["score"], 0.0)

    def test_13_다른_세부_직무_이력은_인정_안함(self):
        d = build([person("N")], [asg("N", "P1", M(2020, 1), M(2020, 12), job="전기")])
        self.assertEqual(row(rc.experience_scores(REQ, d), "N")["score"], 0.0)

    def test_14_같은_직무명이라도_다른_직군이면_인정_안함(self):
        d = build([person("N")], [asg("N", "P1", M(2020, 1), M(2020, 12), group="설계")])
        self.assertEqual(row(rc.experience_scores(REQ, d), "N")["score"], 0.0)

    def test_15_기준일_이후_시작한_예정_배치는_경험이_아님(self):
        d = build([person("N")], [asg("N", "P1", M(2026, 3), M(2027, 3))])
        self.assertEqual(row(rc.experience_scores(REQ, d), "N")["score"], 0.0)

    def test_16_기준일_경계월(self):
        # 기준일 2026-01: 2025-12 시작은 1개월 수행 -> 인정, 2026-01 시작은 0개월 -> 불인정
        d = build([person("A"), person("B")],
                  [asg("A", "P1", M(2025, 12), M(2027, 1)), asg("B", "P1", M(2026, 1), M(2027, 1))])
        t = rc.experience_scores(REQ, d)
        self.assertEqual(row(t, "A")["score"], 100.0)
        self.assertEqual(row(t, "B")["score"], 0.0)

    def test_17_진행중_경험은_기준일까지만_인정(self):
        d = build([person("A")], [asg("A", "P1", M(2025, 6), M(2026, 12))])
        self.assertEqual(row(rc.experience_scores(REQ, d), "A")["evidence_period"], "2025-06 ~ 2025-12")

    def test_18_기준일_이후_입사자는_후보에서_제외(self):
        d = build([person("A"), person("B", hire=M(2026, 2))], [asg("A", "P1", 1, 2)])
        self.assertEqual(list(rc.experience_scores(REQ, d)["person_id"]), ["A"])

    def test_19_동점_근거는_참여가_긴_것(self):
        d = build([person("A")], [asg("A", "P2", M(2019, 1), M(2019, 3)), asg("A", "P2", M(2020, 1), M(2020, 12))])
        self.assertEqual(row(rc.experience_scores(REQ, d), "A")["evidence_period"], "2020-01 ~ 2020-12")

    def test_20_가중치_검증(self):
        for w in [(0.5, 0.5, 0.5), (1.2, -0.2, 0.0), (0.2, 0.2, 0.2)]:
            with self.assertRaises(ValueError):
                rc.Request(**{**REQ.__dict__, "weights": w}).validate()


class Availability(unittest.TestCase):
    def avail(self, assigns, flex=0, need=1.0, pid="A"):
        d = build([person(pid)], assigns)
        r = rc.Request(**{**REQ.__dict__, "flex_months": flex, "rate": need})
        return row(rc.availability(r, d, [pid]), pid)

    def test_21_겹치는_투입이_없으면_즉시_가용(self):
        r = self.avail([asg("A", "P4", M(2024, 1), M(2025, 6))])
        self.assertEqual((r["avail"], r["avail_start"]), ("즉시 가용", START))

    def test_22_종료월이_요청_전월이면_즉시_가용_시작월과_같으면_1개월_후(self):
        self.assertEqual(self.avail([asg("A", "P4", M(2024, 1), M(2025, 12))])["avail"], "즉시 가용")
        r = self.avail([asg("A", "P4", M(2024, 1), M(2026, 1))], flex=3)
        self.assertEqual((r["avail"], r["gap_months"], r["avail_start"]), ("1개월 후 가용", 1, M(2026, 2)))

    def test_23_N개월_후_가용_공백기간과_시작일(self):
        r = self.avail([asg("A", "P4", M(2025, 1), M(2026, 3))], flex=3)
        self.assertEqual((r["avail"], r["gap_months"], r["avail_start"]), ("3개월 후 가용", 3, M(2026, 4)))

    def test_24_허용_개월을_넘으면_불가(self):
        self.assertEqual(self.avail([asg("A", "P4", M(2025, 1), M(2026, 3))], flex=2)["avail"], "불가")

    def test_25_기간_중간의_예정_투입도_검사(self):
        a = [asg("A", "P4", M(2026, 5), M(2026, 6))]   # 5~6월 점유
        self.assertEqual(self.avail(a, flex=5)["avail"], "불가")
        r = self.avail(a, flex=6)
        self.assertEqual((r["avail"], r["avail_start"]), ("6개월 후 가용", M(2026, 7)))

    def test_26_기간_끝에_걸친_예정_투입이면_시작을_늦춰도_불가(self):
        self.assertEqual(self.avail([asg("A", "P4", M(2026, 10), M(2027, 6))], flex=11)["avail"], "불가")

    def test_27_부분_투입_합계가_100퍼센트_이하면_즉시_가용(self):
        a = [asg("A", "P4", M(2025, 1), M(2026, 12), rate=0.5)]
        self.assertEqual(self.avail(a, need=0.5)["avail"], "즉시 가용")
        self.assertEqual(self.avail(a, need=0.6)["avail"], "불가")

    def test_28_월별_합계가_100퍼센트를_넘으면_즉시_가용이_아님(self):
        a = [asg("A", "P4", M(2025, 1), M(2026, 12), rate=0.5), asg("A", "P3", M(2026, 1), M(2026, 12), rate=0.5)]
        self.assertEqual(self.avail(a, need=0.5)["avail"], "불가")

    def test_29_동시_두_건_전일_투입은_불가(self):
        a = [asg("A", "P4", M(2025, 1), M(2026, 12)), asg("A", "P3", M(2025, 6), M(2026, 6))]
        self.assertEqual(self.avail(a)["avail"], "불가")


class RecommendFlow(unittest.TestCase):
    def setUp(self):
        old = (M(2020, 1), M(2020, 12))
        busy = asg("C", "P4", M(2025, 1), M(2026, 2))      # 2026-02까지 점유
        self.data = build(
            [person("A"), person("B"), person("C"), person("D")],
            [asg("A", "P1", *old),                          # 100점, 즉시
             asg("B", "P1", *old),                          # 100점, 즉시 (동점 -> ID순)
             asg("C", "P1", *old), busy,                    # 100점, 2개월 후
             asg("D", "P2", *old)])                         # 66.7점, 즉시
        self.req = rc.Request(**{**REQ.__dict__, "flex_months": 3})

    def test_30_정렬_점수_가용시작일_직원ID(self):
        t = rc.recommend(self.req, self.data)
        self.assertEqual(list(t["person_id"]), ["A", "B", "C", "D"])
        # 가용 시작일이 빠른 순: C는 점수가 같아도 2개월 늦어 B 뒤
        self.assertEqual(row(t, "C")["avail"], "2개월 후 가용")

    def test_31_즉시_가용_필터는_N개월_후_후보를_합산하지_않음(self):
        t = rc.recommend(self.req, self.data, avail_filter="즉시 가용")
        self.assertEqual(list(t["person_id"]), ["A", "B", "D"])
        self.assertTrue((t["avail"] == "즉시 가용").all())

    def test_32_가용_후보_필터(self):
        t = rc.recommend(self.req, self.data, avail_filter="가용 후보")
        self.assertEqual(len(t), 4)
        t0 = rc.recommend(rc.Request(**{**REQ.__dict__, "flex_months": 0}), self.data, avail_filter="가용 후보")
        self.assertEqual(list(t0["person_id"]), ["A", "B", "D"])

    def test_33_미충원_인원과_인월(self):
        sel = pd.DataFrame({"person_id": ["A", "B"], "job": ["배관", "배관"], "similar": [True, True]})
        s = rc.plan_summary(sel, {"배관": 5}, {"배관": 12})
        self.assertEqual(s["shortfall_heads"], {"배관": 3})
        self.assertEqual(s["shortfall_mm"], 36)

    def test_38_필터는_표시만_정하고_가용_구분을_바꾸지_않음(self):
        # 같은 후보 C(2개월 후 가용)가 필터 값에 따라 '불가'로 바뀌면 안 된다
        wide = rc.Request(**{**REQ.__dict__, "flex_months": 12})
        full = rc.recommend(wide, self.data)
        self.assertEqual(row(full, "C")["avail"], "2개월 후 가용")
        self.assertEqual(set(rc.filter_available(full, "즉시 가용")["person_id"]), {"A", "B", "D"})
        self.assertEqual(set(rc.filter_available(full, "가용 후보", 1)["person_id"]), {"A", "B", "D"})
        self.assertEqual(set(rc.filter_available(full, "가용 후보", 2)["person_id"]), {"A", "B", "C", "D"})
        self.assertEqual(len(rc.filter_available(full, "전체")), 4)

    def test_34_가중치를_바꿔도_유사경험자_집합은_같음(self):
        base = set(rc.recommend(self.req, self.data).query("similar")["person_id"])
        for w in [(1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.1, 0.1, 0.8)]:
            r = rc.Request(**{**self.req.__dict__, "weights": w})
            self.assertEqual(set(rc.recommend(r, self.data).query("similar")["person_id"]), base)

    def test_35_즉시_가용으로_분류된_후보의_월별_투입률_합은_100퍼센트_이하(self):
        a = [asg("A", "P4", M(2025, 1), M(2026, 12), rate=0.4), asg("A", "P3", M(2026, 6), M(2026, 8), rate=0.5)]
        d = build([person("A")], a)
        r = rc.Request(**{**REQ.__dict__, "rate": 0.5})
        t = rc.availability(r, d, ["A"])
        self.assertEqual(t.iloc[0]["avail"], "불가")          # 6~8월 0.4+0.5+0.5 = 1.4
        load = rc.monthly_load(d.assignments, r.start_month, r.end_month)
        self.assertTrue((load["load"] + r.rate > 1.0).any())


class RealDataSmoke(unittest.TestCase):
    """생성된 가상데이터에서 규칙이 깨지지 않는지 확인한다."""

    @classmethod
    def setUpClass(cls):
        cls.data = rc.load_data()

    REAL = dict(product="석유화학", client="민간01", region="충청권", group="공사", job="공사-배관",
                start_month=M(2027, 1), months=12, headcount=10, flex_months=3, decision_month=M(2026, 10))

    def test_37_가상데이터_점수를_원자료에서_독립적으로_다시_계산해_대조(self):
        r = rc.Request(**self.REAL)
        t = rc.recommend(r, self.data)
        self.assertGreater(len(t), 100)                 # 후보가 비어 있으면 아래 검사가 의미 없다
        self.assertGreater(int(t["similar"].sum()), 0)
        a, pj = self.data.assignments, self.data.projects.set_index("project_id")
        for pid in list(t["person_id"][:5]) + list(t["person_id"][-3:]) + list(t["person_id"][300:303]):
            best, sim = 0.0, False
            for _, x in a[(a["person_id"] == pid) & (a["job"] == "공사-배관")].iterrows():
                if x["start_month"] >= r.ref_month:
                    continue
                p = pj.loc[x["project_id"]]
                m = [p["product"] == r.product, p["client"] == r.client, p["region"] == r.region]
                best = max(best, sum(w for w, f in zip(r.weights, m) if f))
                sim = sim or sum(m) >= 2
            got = t[t["person_id"] == pid].iloc[0]
            self.assertEqual(got["score"], round(best * 100, 1), pid)
            self.assertEqual(bool(got["similar"]), sim, pid)

    def test_36_가상데이터_추천이_계획서_정렬과_구성을_지킴(self):
        r = rc.Request(**self.REAL)
        t = rc.recommend(r, self.data)
        self.assertGreater(len(t), 100)
        self.assertGreater(int((t["avail"] == "즉시 가용").sum()), 0)
        self.assertTrue(t["person_id"].is_unique)
        self.assertTrue(t["score"].between(0, 100).all())
        key = t.assign(_s=t["avail_start"].fillna(np.inf))[["score", "_s", "person_id"]]
        ordered = key.sort_values(["score", "_s", "person_id"], ascending=[False, True, True])
        self.assertTrue(key.index.equals(ordered.index))
        im = t[t["avail"] == "즉시 가용"]
        load = rc.monthly_load(self.data.assignments[self.data.assignments["person_id"].isin(im["person_id"])],
                               r.start_month, r.end_month)
        self.assertTrue((load["load"] + r.rate <= 1.0 + 1e-9).all())


if __name__ == "__main__":
    unittest.main(verbosity=2)
