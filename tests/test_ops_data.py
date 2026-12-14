"""2부 운영용 데이터(기준월 2026-12) 검증.

실행: .venv\\Scripts\\python.exe -m unittest discover -s tests -v
"""
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import ops_data as od  # noqa: E402
import recommender as rc  # noqa: E402
import ops_views as ov  # noqa: E402

CUR = od.CUR


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


class OpsDataTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = {f.name: _sha(f) for f in (ROOT / "data").glob("*.csv")}
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name)
        cls.r = od.build(out=cls.out)
        cls.data = rc.load_data(cls.out)
        cls.a, cls.p, cls.pe, cls.pos = cls.r["assignments"], cls.r["projects"], cls.r["people"], cls.r["positions"]
        act = cls.a[(cls.a["start_month"] <= CUR) & (cls.a["end_month"] >= CUR)]
        cls.act = act

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_part1_data_untouched(self):
        after = {f.name: _sha(f) for f in (ROOT / "data").glob("*.csv")}
        self.assertEqual(self.before, after)

    def test_utilization_and_idle(self):
        n = self.act["person_id"].nunique()
        self.assertEqual(n, 1650)
        self.assertEqual(len(self.pe) - n, sum(od.IDLE_TARGET.values()))
        self.assertAlmostEqual(n / len(self.pe), 0.9706, places=3)
        self.assertFalse(self.act["person_id"].duplicated().any())

    def test_no_overload_after_resolving_handover(self):
        ld = rc.monthly_load(self.data.assignments, CUR - 60, CUR + 80)
        self.assertLessEqual(ld["load"].max(), 1.0 + 1e-9)

    def test_return_and_booking(self):
        e = self.act.groupby("person_id")["end_month"].max()
        soon = set(e[e <= CUR + od.HORIZON].index)
        booked = set(self.a.loc[self.a["start_month"] > CUR, "person_id"])
        self.assertEqual(len(soon - booked), od.RETURN_TOTAL)       # 후속 미배정 Demob 예정
        self.assertTrue(booked <= set(self.pe["person_id"]))

    def test_supply_demand_gap(self):
        sup, dem = sum(self.r["supply"].values()), sum(self.r["demand"].values())
        self.assertEqual(sup, sum(od.IDLE_TARGET.values()) + od.RETURN_TOTAL)
        for j, g in od.DEFICIT.items():                                   # 공종·사업: 소요 - 가용 = 목표 부족
            self.assertEqual(self.r["demand"][j] - self.r["supply"][j], g, j)
        for j in od.LEAD_JOB.values():                                     # 총괄 직무: 소요 = 6개월 안 착수 예정 프로젝트 공석(프로젝트당 1)
            self.assertEqual(self.r["demand"][j], len(self.r["planned_in_horizon"]), j)
        self.assertEqual(set(self.r["demand"]), set(od.DEFICIT) | set(od.LEAD_JOB.values()))

    def test_positions_consistent(self):
        prog = self.pos[self.pos["kind"] == "진행 미충원"]
        plan_all = self.pos[self.pos["kind"] == "예정 요청"]
        plan = plan_all[plan_all["project_id"].isin(self.r["planned_in_horizon"])]
        later = plan_all[plan_all["project_id"].isin(self.r["planned_later"])]
        self.assertEqual(prog["headcount"].sum(), od.PROG_TOTAL)
        self.assertEqual(prog["headcount"].sum() + plan["headcount"].sum(), sum(self.r["demand"].values()))   # 6개월 소요 352
        self.assertTrue((prog["need_month"] == CUR).all())
        self.assertTrue(plan["need_month"].between(CUR + 1, CUR + od.HORIZON).all())
        # 2027 하반기 착수 예정 프로젝트: 계획 인원 전부가 요청이고 6개월 밖이라 6개월 소요에는 들지 않는다
        self.assertEqual(len(plan) + len(later), len(plan_all))
        self.assertTrue((later["need_month"] > CUR + od.HORIZON).all())
        up = self.p.set_index("project_id")
        for pid in self.r["planned_later"]:
            self.assertEqual(int(later.loc[later["project_id"] == pid, "headcount"].sum()), int(up.loc[pid, "planned_size"]), pid)
        ids = set(self.p["project_id"])
        self.assertTrue(set(self.pos["project_id"]) <= ids)
        # 진행 프로젝트: 현재 필요 인원(need_now) = 현재 투입 + 미충원 (2026-12-10 규칙 반영. planned_size는 규칙의 계획 인원)
        o = self.p[self.p["status"] == "진행"].set_index("project_id")
        vac = prog.groupby("project_id")["headcount"].sum()
        cur = self.act.groupby("project_id")["person_id"].nunique()
        for pid, row in o.iterrows():
            self.assertEqual(int(row["need_now"]), int(cur.get(pid, 0) + vac.get(pid, 0)), pid)

    def test_projects(self):
        self.assertEqual(self.p["status"].value_counts().to_dict(), {"종료": 146, "진행": 38, "예정": 8})
        self.assertTrue(self.p["name"].is_unique)
        self.assertTrue(self.p["project_id"].is_unique)
        # 진행 프로젝트는 기준월에 걸치고, 예정은 이후에 시작
        ong = self.p[self.p["status"] == "진행"]
        self.assertTrue(((ong["start_month"] <= CUR) & (ong["end_month"] >= CUR)).all())
        self.assertTrue((self.p.loc[self.p["status"] == "예정", "start_month"] > CUR).all())

    def test_new_2026_projects(self):
        """2026년 착수 신규 진행 10건: 기준월에 진행 중, 핵심직책 4명 보유, 인력 투입 있음, 예정 요청 없음.
        P175는 예전 3.6조 프로젝트의 기간(2026-03~2032-03)·도급액을 그대로 쓴 가상 프로젝트."""
        up = self.p.set_index("project_id")
        self.assertEqual(len(od.NEW_ONGOING), 10)
        for nw in od.NEW_ONGOING:
            pid = nw["project_id"]
            r = up.loc[pid]
            self.assertEqual(r["status"], "진행", pid)
            self.assertEqual(int(r["start_month"]) // 12, 2026, pid)
            a = self.a[self.a["project_id"] == pid]
            self.assertEqual(sorted(a["key_role"].dropna()), sorted(od.KEY_ROLES), pid)
            self.assertTrue((a["start_month"] >= r["start_month"]).all() and (a["end_month"] <= r["end_month"]).all(), pid)
            self.assertGreater(a["person_id"].nunique(), 4, pid)
            self.assertNotIn(pid, set(self.pos.loc[self.pos["kind"] == "예정 요청", "project_id"]))
        r = up.loc["P175"]
        self.assertEqual((int(r["start_month"]), int(r["end_month"])), (rc.to_month(2026, 3), rc.to_month(2032, 3)))
        self.assertEqual(int(r["contract_eok"]), 36376)

    def test_labels_replaced_one_to_one(self):
        old = pd.read_csv(od.SRC / "projects.csv").set_index("project_id")
        new = self.p.set_index("project_id").loc[old.index]
        exp = old["product"].map(od.PRODUCT_MAP)
        live = new["status"] != "종료"
        exp[live.to_numpy()] = exp[live.to_numpy()].replace(od.ACTIVE_PRODUCT_OVERRIDE)   # 진행 프로젝트의 발전은 청정에너지
        self.assertEqual(exp.tolist(), new["product"].tolist())
        self.assertEqual(old["client"].map(od.CLIENT_MAP).tolist(), new["client"].tolist())     # 발주처 1:1(예외 없음)
        self.assertEqual(old["region"].map(od.REGION_MAP).tolist(), new["region"].tolist())     # 지역 1:1
        self.assertEqual(len(set(od.CLIENT_MAP.values())), len(od.CLIENT_MAP))                 # 한 코드 = 한 발주처
        self.assertEqual(self.pe["person_id"].tolist(), pd.read_csv(od.SRC / "people.csv")["person_id"].tolist())

    def test_power_only_in_finished_projects(self):
        pw = self.p[self.p["product"] == "발전"]
        self.assertGreater(len(pw), 0)
        self.assertTrue((pw["status"] == "종료").all())
        self.assertGreater(((self.p["status"] == "진행") & (self.p["product"] == "청정에너지")).sum(), 0)

    def test_roles(self):
        for g, roles in od.ROLES.items():
            self.assertEqual(set(self.a.loc[self.a["group"] == g, "role"]), set(roles), g)
            self.assertTrue(self.a.loc[self.a["group"] == g, "role"].isin(roles).all())
        k = self.a[self.a["key_role"].notna()]
        self.assertTrue((k["key_role"] == k["role"]).all())
        self.assertEqual(set(k["key_role"]), set(od.KEY_ROLES))

    def test_staffing_standard_key_roles_one_each(self):
        """프로젝트당 핵심직책 각 1명. 진행 프로젝트는 모두 충족하고, 종료 프로젝트는 일부 핵심직책이 없어도 되지만 2명은 없다."""
        ids = sorted(self.p.loc[self.p["status"] != "예정", "project_id"])
        live = sorted(self.p.loc[self.p["status"] == "진행", "project_id"])
        h = self.a[self.a["project_id"].isin(ids)]
        for r in od.KEY_ROLES:
            c = h[h["key_role"] == r].groupby("project_id").size().reindex(ids).fillna(0)
            self.assertTrue((c <= 1).all(), r)
            self.assertTrue((c.loc[live] == 1).all(), r)
        # 예정 프로젝트에는 아직 핵심직책 수행자가 없다(공석으로 소요에 있음)
        plan = set(self.p.loc[self.p["status"] == "예정", "project_id"])
        self.assertFalse(self.a[self.a["project_id"].isin(plan)]["key_role"].notna().any())

    def test_staffing_standard_si_le_per_trade(self):
        """SI·LE는 공종마다 1명. 예외: SV 10명 이상 공종은 SI 2명, 설계 공정·기계·건축은 일부 LE 2명. 경력 높은 순으로 맡는다."""
        m = self.a.merge(self.pe[["person_id", "hire_month", "pre_career_years"]], on="person_id")
        m["career"] = (m["start_month"] - m["hire_month"]) / 12 + m["pre_career_years"]
        n2 = {"SI": 0, "LE": 0}
        for role, grp in (("SI", "공사"), ("LE", "설계")):
            g = m[m["group"] == grp]
            for (pid, job), cell in g.groupby(["project_id", "job"]):
                nk = cell[cell["key_role"].isna()]
                want = od.senior_count(grp, job, len(nk))
                have = int((cell["role"] == role).sum())
                self.assertEqual(have, want, (pid, job, role))
                self.assertLessEqual(have, 2)
                if have == 2:
                    n2[role] += 1
                    if role == "SI":
                        self.assertGreaterEqual(len(nk) - 1, 10)               # SV 10명 이상일 때만
                    else:
                        self.assertIn(job, od.LE_DOUBLE_JOBS)                  # 공정·기계·건축만
                # 경력 높은 순: SI·LE의 최저 경력 >= SV·AE의 최고 경력
                sr, jr = nk[nk["role"] == role], nk[nk["role"] != role]
                if len(sr) and len(jr):
                    self.assertGreaterEqual(sr["career"].min(), jr["career"].max())
        self.assertGreater(n2["SI"], 0)
        self.assertGreater(n2["LE"], 0)                                        # '일부'에는 실제로 2명이 있다

    def test_key_role_vacancies_for_planned_projects(self):
        key = self.pos[self.pos["role"] != "일반"]
        self.assertEqual(len(key), 4 * len(od.PLANNED))
        self.assertTrue((key["headcount"] == 1).all())
        self.assertEqual(set(key["role"]), set(od.KEY_ROLES))
        for pid, g in key.groupby("project_id"):
            self.assertEqual(sorted(g["role"]), sorted(od.KEY_ROLES), pid)
        grp = {r: ("사업" if r in ("PM", "공무팀장") else "공사" if r == "공사팀장" else "설계") for r in od.KEY_ROLES}
        for r in key.itertuples():
            self.assertTrue(r.job == "사업" if grp[r.role] == "사업" else r.job.startswith(grp[r.role]), r)
            if r.role in od.LEAD_JOB:                                     # 공사팀장·EM 공석은 공종 없이 총괄
                self.assertEqual(r.job, od.LEAD_JOB[r.role], r)

    def test_lead_roles_have_no_trade(self):
        """공사팀장(공사 총괄)·EM(설계 총괄)은 프로젝트당 1명이고 공종이 없다(2026-12-09 사용자 확정)."""
        a = self.a
        for role_, job in od.LEAD_JOB.items():
            self.assertTrue((a.loc[a["role"] == role_, "job"] == job).all(), role_)          # 투입 이력의 직무
            self.assertLessEqual(int(a[a["role"] == role_].groupby("project_id").size().max()), 1, role_)
            self.assertFalse(((a["job"] == job) & (a["role"] != role_)).any(), role_)       # 총괄 직무 = 그 직책 이력만
        ps = ov.person_status(self.data, CUR)
        lead_now = ps["role"].isin(list(od.LEAD_JOB))
        self.assertTrue((ps.loc[lead_now, "job"] == ps.loc[lead_now, "role"].map(od.LEAD_JOB)).all())   # 현재 수행자 = 총괄 직무
        self.assertFalse(ps.loc[~lead_now, "job"].isin(list(od.LEAD_JOB.values())).any())             # 그 밖의 사람은 공종 그대로
        self.assertEqual(od.group_of_job("공사 총괄"), "공사")
        self.assertEqual(od.group_of_job("설계-배관"), "설계")

    def test_project_plan_for_planned_projects(self):
        """예정 프로젝트 인력 투입 계획(S-curve): 계획 = 확정 + 요청, 누적은 단조 증가, 확보 <= 계획, 설계 앞쪽·공사 뒤쪽."""
        for p in od.PLANNED:
            pid = p["project_id"]
            jobs, monthly, curve = ov.project_plan(self.data, self.pos, pid)
            self.assertEqual(int(jobs["open"].sum()), int(self.pos.loc[self.pos["project_id"] == pid, "headcount"].sum()), pid)
            self.assertTrue((jobs["plan"] == jobs["open"] + jobs["booked"]).all(), pid)
            self.assertEqual(len(curve), p["months"], pid)
            self.assertTrue(curve["plan_cum"].is_monotonic_increasing, pid)
            self.assertTrue((curve["secured_cum"] <= curve["plan_cum"] + 1e-9).all(), pid)
            self.assertAlmostEqual(float(monthly["plan"].sum()), float(curve["plan_cum"].iloc[-1]), places=6)
            dsg, con = jobs[jobs["group"] == "설계"], jobs[jobs["group"] == "공사"]
            self.assertLess(dsg["win_start"].min(), con["win_start"].min(), pid)      # 공사는 설계보다 늦게 시작
            self.assertLess(dsg["win_end"].max(), con["win_end"].max(), pid)          # 설계는 먼저 끝난다
            start = od.lm(p["start"])
            self.assertTrue((jobs["win_start"] >= start).all() and (jobs["win_end"] <= start + p["months"] - 1).all(), pid)
        base = ov.project_plan(self.data, self.pos, "P186")[2]["secured_cum"].iloc[-1]
        more = ov.project_plan(self.data, self.pos, "P186", {"공사-배관": 3})[2]["secured_cum"].iloc[-1]
        self.assertGreater(more, base)                                                 # 선택하면 확보가 는다
        over = ov.project_plan(self.data, self.pos, "P186", {"공사-배관": 999})[0].set_index("job")
        self.assertEqual(over.loc["공사-배관", "secured"], over.loc["공사-배관", "plan"])  # 요청보다 많이 골라도 계획을 넘지 않는다

    def test_recommender_lead_job_candidates(self):
        """총괄 직무 추천 후보 = 지금 총괄인 사람 + 그 직책 이력이 있는 같은 직군 사람(지금은 SI 등)."""
        req = rc.Request(product="석유화학", client=od.CLIENT_MAP["해외06"], region="사우디", group="공사", job="공사 총괄",
                         start_month=CUR + 7, months=36, headcount=1, flex_months=12)
        out = rc.recommend(req, self.data)
        holders = set(self.a.loc[(self.a["role"] == "공사팀장") & (self.a["start_month"] < req.ref_month), "person_id"])
        now_lead = set(self.pe.loc[(self.pe["job"] == "공사 총괄") & (self.pe["hire_month"] <= req.ref_month), "person_id"])
        self.assertEqual(set(out["person_id"]), holders | now_lead)
        self.assertGreater(len(holders - now_lead), 0)                                 # 지금은 SI 등인 이력 보유자도 후보

    def test_long_service_hand_cases(self):
        a = pd.DataFrame([
            # A: 0~11, 공백 1개월, 13~30 → 연속 → 기준월 20 기준 run 21개월, 현재 8개월
            ("A", 0, 11), ("A", 13, 30),
            # B: 0~5, 공백 3개월, 9~30 → 끊김 → run 12개월, 현재 12개월
            ("B", 0, 5), ("B", 9, 30),
            # C: 기준월에 투입 중이 아님
            ("C", 0, 10),
            # D: 기준월 이후 시작하는 예정 배정은 세지 않음
            ("D", 5, 25), ("D", 26, 40),
        ], columns=["person_id", "start_month", "end_month"])
        t = ov.continuous_service(a, as_of=20).set_index("person_id")
        self.assertEqual(t.loc["A", "run_months"], 21)
        self.assertEqual(t.loc["A", "current_months"], 8)
        self.assertEqual(t.loc["B", "run_months"], 12)
        self.assertEqual(t.loc["B", "current_months"], 12)
        self.assertNotIn("C", t.index)
        self.assertEqual(t.loc["D", "run_months"], 16)
        f = ov.long_service(a, as_of=20, threshold=20).set_index("person_id")
        self.assertTrue(f.loc["A", "long_flag"])
        self.assertFalse(f.loc["B", "long_flag"])

    def test_long_service_on_ops_data(self):
        t = ov.long_service(self.a, CUR)
        self.assertEqual(len(t), 1650)                       # 투입 중 인원 전체
        self.assertTrue((t["run_months"] >= t["current_months"]).all())
        n = int(t["long_flag"].sum())
        self.assertGreater(n, 0)
        self.assertLess(n, 0.2 * len(t))                     # 장기 근무자는 소수

    def test_person_status_and_kpis(self):
        ps = ov.person_status(self.data, CUR)
        vc = ps["status"].value_counts().to_dict()
        self.assertEqual(vc[ov.ST_IDLE], 50)
        self.assertEqual(vc[ov.ST_RET], od.RETURN_TOTAL)
        # 후속 배정 확정 = 6개월 내 종료 - Demob 180. 2026-12-10 2026년 착수 10건 반영 후 332명(6개월 안 예정 프로젝트 250 + P175 공사 착수 증원 82)
        # (그 전: 440 = 329 + 111, 규칙 반영 전 235)
        self.assertEqual(vc[ov.ST_BOOKED], self.r["booked"])
        self.assertEqual(vc[ov.ST_BOOKED], 332)
        self.assertEqual(self.r["ramp"], 82)
        self.assertEqual(sum(vc.values()), len(self.pe))
        k = ov.kpis(ps)
        self.assertEqual((k["busy"], k["idle"]), (1650, 50))
        self.assertTrue(ps.loc[ps["status"] == ov.ST_RET, "available_from"].notna().all())
        self.assertTrue(ps.loc[ps["status"] == ov.ST_BUSY, "available_from"].isna().all())

    def test_job_gap_matches_generation(self):
        pos = self.pos
        g = ov.job_gap(self.data, pos, CUR).set_index("job")
        self.assertEqual(int(g["demand"].sum()), sum(self.r["demand"].values()))            # 352 (2026-12-09 총괄 분리 후)
        self.assertEqual(int(g["supply"].sum()), 230)
        self.assertEqual(int(g["shortage"].sum()), 130)                                     # 부족 = 직무별 부족 합 130
        for j, v in od.DEFICIT.items():
            self.assertEqual(-int(g.loc[j, "gap"]), v, j)
        # 총괄 직무: 공사 총괄은 여유, 설계 총괄(EM)은 2026년 착수 10건에 EM 경험자가 배정돼 1명 부족(2026-12-10)
        self.assertEqual(int(g.loc["공사 총괄", "shortage"]), 0)
        self.assertGreater(int(g.loc["공사 총괄", "gap"]), 0)
        self.assertEqual(int(g.loc["설계 총괄", "shortage"]), 1)
        self.assertEqual(sum(od.DEFICIT.values()) + 1, 130)
        self.assertEqual(g["verdict"].value_counts().to_dict(), {"자체 충원": 10, "경력 채용 검토": 4, "내부 재배치": 4})
        self.assertEqual(ov.job_gap(self.data, pos, CUR).iloc[0]["job"], "공사-배관")     # 부족 큰 순

    def test_horizon_series_endpoints(self):
        s = ov.horizon_series(self.data, self.pos, CUR)
        self.assertEqual((int(s.iloc[0]["demand"]), int(s.iloc[0]["supply"])), (110, 50))     # 즉시
        self.assertEqual((int(s.iloc[-1]["demand"]), int(s.iloc[-1]["supply"])), (sum(self.r["demand"].values()), 230))  # 6개월
        self.assertEqual(int(s.iloc[-1]["shortage"]), 130)                                  # 6개월 직무별 부족 합 = 130
        self.assertTrue((s["shortage"] >= -s["gap"]).all())                                # 부족 합 >= 순부족(여유는 상쇄 안 함)
        self.assertTrue(s["demand"].is_monotonic_increasing and s["supply"].is_monotonic_increasing)

    def test_key_role_status(self):
        k = ov.key_role_status(self.data, self.pos, CUR).set_index("role")
        self.assertEqual(set(k.index), set(od.KEY_ROLES))
        self.assertTrue((k["vacancies"] == len(od.PLANNED)).all())
        self.assertTrue((k["available"] <= k["holders"]).all())

    def test_search_experience_hand_cases(self):
        a = pd.DataFrame([
            ("P1", "E1", "공사-배관", 0, 10), ("P2", "E1", "공사-배관", 12, 20),
            ("P1", "E2", "공사-배관", 0, 10), ("P3", "E3", "공사-전기", 0, 10),
        ], columns=["project_id", "person_id", "job", "start_month", "end_month"])
        pr = pd.DataFrame([("P1", "정유", "A", "사우디"), ("P2", "정유", "B", "사우디"), ("P3", "정유", "A", "사우디")],
                          columns=["project_id", "product", "client", "region"])
        a = a.merge(pr, on="project_id")
        d = rc.Data(pd.DataFrame(), pd.DataFrame(), a)
        s = ov.search_experience(d, as_of=30, product="정유", client="A", job="공사-배관").set_index("person_id")
        self.assertEqual(set(s.index), {"E1", "E2"})                     # E3는 직무 불일치
        self.assertEqual(int(s.loc["E1", "n_projects"]), 1)               # E1은 P1만 3개 모두 일치
        w = ov.search_experience(d, as_of=30, product="정유", client="A", job="공사-배관", strict=False)
        self.assertEqual(w.iloc[0]["n_match"], 3)
        self.assertIn("E3", set(w["person_id"]))                          # 2개 일치(상품·발주처)
        with self.assertRaises(ValueError):
            ov.search_experience(d, as_of=30)

    def test_project_table(self):
        t = ov.project_table(self.data, self.pos, CUR)
        self.assertEqual(t["status"].value_counts().to_dict(), {"종료": 146, "진행": 38, "예정": 8})
        self.assertTrue(t.loc[t["status"] == "종료", "progress"].eq(1).all())
        self.assertTrue(t.loc[t["status"] == "예정", "progress"].eq(0).all())
        self.assertEqual(int(t["vacancy"].sum()), int(self.pos["headcount"].sum()))           # 6개월 밖 예정 요청 포함
        in_h = t["project_id"].isin(self.r["planned_in_horizon"]) | (t["status"] == "진행")
        self.assertEqual(int(t.loc[in_h, "vacancy"].sum()), sum(self.r["demand"].values()))   # 6개월 소요 352

    def test_recommender_runs_on_ops_data(self):
        req = rc.Request(product="오일·가스", client=od.CLIENT_MAP["해외01"], region="사우디", group="공사", job="공사-배관",
                         start_month=rc.to_month(2027, 1), months=24, headcount=3, flex_months=6)
        out = rc.recommend(req, self.data)
        self.assertGreater(len(out), 0)
        self.assertTrue(out["score"].between(0, 100).all())

    def test_reproducible(self):
        with tempfile.TemporaryDirectory() as d:
            r2 = od.build(out=Path(d))
        pd.testing.assert_frame_equal(self.a, r2["assignments"])


def _reversed_pairs(df: pd.DataFrame, col: str, ratio: float) -> int:
    """도급액이 ratio배 이상 큰데 col(인원)이 더 적은 프로젝트 쌍 수."""
    v = df[["contract_eok", col]].to_numpy(float)
    return int(((v[:, 0][None, :] >= ratio * v[:, 0][:, None]) & (v[:, 1][None, :] < v[:, 1][:, None])).sum())


class StaffingRuleTest(unittest.TestCase):
    """2026-12-10 사용자 요청: 인력 투입 규모는 규모·상품·지역에 따른 일정한 규칙(staffing_rule)을 따르고,
    도급액이 큰데 인원이 더 적은 경우가 없어야 한다. 예정 프로젝트 도급액은 비공개 대신 가상 값."""

    @classmethod
    def setUpClass(cls):
        import staffing_rule as sr
        cls.sr = sr
        cls.tmp = tempfile.TemporaryDirectory()
        cls.r = od.build(out=Path(cls.tmp.name))
        cls.p = cls.r["projects"]
        cls.p1 = pd.read_csv(od.SRC / "projects.csv")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_rule_factors(self):
        sr = self.sr
        self.assertAlmostEqual(sr.group_shares(800)["사업"], 0.25)          # 소규모 현장: 사업 25%, 공사 그만큼 줄임
        self.assertAlmostEqual(sr.group_shares(800)["공사"], 0.47)
        self.assertAlmostEqual(sr.group_shares(9000)["사업"], 0.16)
        for a in (500, 2000, 4000, 20000):
            s = sr.group_shares(a)
            self.assertAlmostEqual(sum(s.values()), 1.0)
            self.assertAlmostEqual(s["설계"], 0.28)
        self.assertLess(sr.OVERSEAS_FACTOR, 1.0)                           # 해외는 현지 인력 채용으로 당사 직원이 더 적다
        spread = max(sr.PRODUCT_FACTOR.values()) / (min(sr.PRODUCT_FACTOR.values()) * sr.OVERSEAS_FACTOR)
        self.assertLess(spread, 2 ** sr.SIZE_EXP)                          # 계수 차이 < 도급액 2배 효과 → 2배면 늘 더 많다
        self.assertEqual(sr.planned_size(2500, "정유", False), sr.SIZE_K_PART1)

    def test_part1_follows_rule_without_reversal(self):
        p1 = self.p1
        exp = [self.sr.planned_size(r.contract_eok, r["product"], bool(r.overseas)) for _, r in p1.iterrows()]
        self.assertEqual(p1["planned_size"].astype(int).tolist(), exp)    # 잡음 없음
        self.assertEqual(_reversed_pairs(p1, "planned_size", 2.0), 0)
        self.assertEqual(_reversed_pairs(p1, "team_size", 1.5), 0)       # 실제 투입 인원도 역전 없음(지연 합류)
        self.assertGreaterEqual((p1["team_size"] / p1["planned_size"]).min(), 0.9)

    def test_part2_follows_rule_without_reversal(self):
        live = self.p[self.p["status"] != "종료"]
        self.assertTrue(live["contract_eok"].notna().all())                # 예정도 도급액(가상) 있음
        exp = [self.sr.planned_size(r.contract_eok, r["product"], bool(r.overseas), self.r["k2"]) for _, r in live.iterrows()]
        self.assertEqual(live["planned_size"].astype(int).tolist(), exp)
        # 규칙이 보장하는 범위: 도급액 2배 이상이면 계획 인원이 늘 더 많다(상품·해외 계수 차이 최대 1.34배 < 2^0.45 = 1.37배).
        # 1.5배에서는 해외·청정에너지 프로젝트가 국내 공정 플랜트보다 적을 수 있다(예: 8,000억 해외 청정에너지 71명 < 5,288억 국내 정유 73명) — 의도한 것.
        self.assertEqual(_reversed_pairs(live, "planned_size", 2.0), 0)
        on = self.p[self.p["status"] == "진행"]                            # 현재 필요 = k2 × 규모 계수 × 단계 투입률(±1 반올림)
        for _, r in on.iterrows():
            x = self.r["k2"] * self.sr.size_factor(r.contract_eok, r["product"], bool(r.overseas)) * \
                self.sr.active_share(CUR, int(r.start_month), int(r.months), self.sr.group_shares(r.contract_eok))
            self.assertLess(abs(r["need_now"] - x), 1.0, r["project_id"])

    def test_planned_amounts(self):
        up = self.p[self.p["status"] == "예정"].set_index("project_id")
        self.assertEqual(int(up.loc["P185", "contract_eok"]), 7103)        # 정해 둔 도급액은 그대로(예전 세종 2.0의 값)
        self.assertEqual((int(up.loc["P191", "contract_eok"]), int(up.loc["P192", "contract_eok"])), (9500, 8000))
        self.assertTrue((up["contract_eok"] > 0).all())
        self.assertNotIn("name_basis", self.p.columns)                     # 실명이 없으므로 명칭 근거 열도 없다

    def test_k2_closer_to_part1(self):
        """2026년 착수 10건을 더해 진행 프로젝트가 늘면서 2부 기준 인원이 69.9 → 51.9로 1부(45)에 가까워졌다."""
        self.assertAlmostEqual(self.r["k2"], 51.87, places=2)
        self.assertLess(self.r["k2"] / self.sr.SIZE_K_PART1, 1.2)



class RegionsNamesCounts(unittest.TestCase):
    """2026-12-10 사용자 요청: 진행 프로젝트 연 30~40건, 2027 착수 = 2026 종료 건수, 이름·발주처는 그럴듯한 가상 이름('(가상)'·코드·실명 없음),
    지역은 국내(권역)·해외(국가)로 구분하고 국내 → 해외 순서."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.r = od.build(out=Path(cls.tmp.name))
        cls.p = cls.r["projects"]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_ongoing_30_to_40_each_year(self):
        p = self.p
        for y in range(2016, 2028):                       # 2016년부터 연 12건 착수(그 전은 연 9건이라 25~27건)
            m = y * 12 + 11
            n = int(((p["start_month"] <= m) & (p["end_month"] >= m)).sum())
            self.assertTrue(30 <= n <= 40, (y, n))
        self.assertEqual(int((p["status"] == "진행").sum()), 38)

    def test_2027_starts_match_2026_completions(self):
        p = self.p
        ends_2026 = int((p["end_month"] // 12 == 2026).sum())
        starts_2027 = int((p["start_month"] // 12 == 2027).sum())
        self.assertEqual(ends_2026, 8)
        self.assertEqual(starts_2027, ends_2026)
        self.assertEqual(int((p["start_month"] // 12 == 2026).sum()), 10)       # 2026년 착수 10건(1부 이력은 2025년 착수까지)

    def test_names_and_clients_are_plausible_virtual(self):
        import re
        p = self.p
        self.assertFalse(p["name"].str.contains("가상").any())
        self.assertFalse(p["name"].str.contains(r"P\d{3}").any())                     # 예전 일반 명칭의 'P163' 같은 번호 없음
        self.assertFalse(p["client"].str.fullmatch(r"(공공|민간|해외)\d{2}").any())    # 코드 대신 이름
        real = ["Aramco", "ADNOC", "SABIC", "Enilive", "Fadhili", "삼성", "세종 2.0", "비공개"]
        for w in real:
            self.assertFalse(p["name"].str.contains(w, regex=False).any() | p["client"].str.contains(w, regex=False).any(), w)
        self.assertTrue(p["name"].is_unique)
        dom = p[~p["overseas"].astype(bool)]
        self.assertTrue(dom["name"].map(lambda s: bool(re.search("[가-힣]", s))).all())   # 국내는 한글 이름

    def test_regions_split_domestic_overseas(self):
        p = self.p
        self.assertEqual(ov.REGION_ORDER[:5], ["경인", "충청", "경남", "전남", "강원"])
        self.assertEqual(set(p["region"]), set(ov.REGION_ORDER))                   # 사용자가 든 해외 12개국이 모두 있다
        self.assertTrue((p["region"].map(ov.region_area).eq("해외") == p["overseas"].astype(bool)).all())
        self.assertEqual(ov.sort_regions(["멕시코", "경남", "사우디", "경인"]), ["경인", "경남", "사우디", "멕시코"])
        self.assertEqual(ov.region_area("충청"), "국내")
        self.assertEqual(ov.region_area("인도"), "해외")

if __name__ == "__main__":
    unittest.main()
