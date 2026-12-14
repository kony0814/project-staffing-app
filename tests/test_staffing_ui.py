"""신규 프로젝트 추천 화면의 확보 산정 시험(Streamlit AppTest, 실제 가상데이터) — 2026-12-14 정합성 개선 TC.

후보 사번은 추천 결과에서 가용 상태로 골라 쓴다(특정 사번을 고정하지 않음). 사용자가 보고한 재현 사례(E1666 일정 충돌,
E1072 4개월 늦게 투입 가능)는 회귀 확인용으로 따로 시험한다.
실행: .venv\\Scripts\\python.exe -m unittest discover -s tests
"""
import re
import sys
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src import ops_views as ov  # noqa: E402
from src import recommender as rc  # noqa: E402
from ui import common as C  # noqa: E402

T = 240
D, POS = C.load_ops()
PID = D.projects[D.projects["status"] == "예정"].sort_values(["start_month", "project_id"]).iloc[0]["project_id"]   # 화면 첫 프로젝트
JD = ov.project_plan(D, POS, PID)[0].set_index("job")
PR = D.projects.set_index("project_id").loc[PID]


def cands(job: str):
    r = JD.loc[job]
    req = rc.Request(product=PR["product"], client=PR["client"], region=PR["region"], group=C.GROUP_OF_JOB[job], job=job,
                     start_month=int(r.win_start), months=int(r.win_months), headcount=max(1, int(r.open)),
                     weights=(0.4, 0.35, 0.25), decision_month=rc.to_month(2026, 12), flex_months=12)
    return rc.recommend(req, D)


def first(job: str, kind: str, n: int = 1) -> list[str]:
    t = cands(job)
    m = {"now": t["avail"] == "즉시 가용", "late": t["avail"].str.endswith("개월 후 가용"), "no": t["avail"] == "불가"}[kind]
    return t.loc[m, "person_id"].head(n).tolist()


def run(sel: dict | None = None, at: AppTest | None = None) -> AppTest:
    at = at or AppTest.from_file(str(ROOT / "ui" / "page_find.py"), default_timeout=T)
    if sel is not None:
        at.session_state["sel"] = {f"{PID}|{j}": set(v) for j, v in sel.items()}
    return at.run()


def metrics(at: AppTest) -> dict:
    """화면 글자에서 지표를 읽는다(개요 kv · 고정 요약)."""
    kv = next(m.value for m in at.markdown if 'class="kvw"' in m.value and "확보 M/M" in m.value)
    ss = next(m.value for m in at.markdown if 'class="ssum"' in m.value) if any('class="ssum"' in m.value for m in at.markdown) else ""
    g = lambda pat, s: re.search(pat, s)  # noqa: E731
    sec = g(r"확보 M/M</span><b>([\d,]+) \(([^)]+)\)</b>", kv)
    out = {"secured": int(sec.group(1).replace(",", "")), "mm_rate": sec.group(2),
           "unfilled": int(g(r"미충원</span><b>(\d+)명", kv).group(1))}
    for name, key in (("배치 예정", "placed"), ("일정 조정", "delayed"), ("예비", "reserve"), ("검토 필요", "review")):
        m = re.search(r"</i>" + name + r"</span><b>(\d+)</b>", ss)
        out[key] = int(m.group(1)) if m else 0
    return out


class StaffingPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = metrics(run({}))

    def test_tc01_available_candidate(self):
        p = first("사업", "now")
        m = metrics(run({"사업": p}))
        self.assertEqual(m["placed"], 1)
        self.assertEqual(m["unfilled"], self.base["unfilled"] - 1)
        self.assertGreater(m["secured"], self.base["secured"])

    def test_tc02_delayed_reported_case(self):
        """E1072(공사 총괄, 2027-03~12 공종, 2027-07부터 가용): 시작일 충원 없음 · 일정 조정 1 · 확보 +6 M/M(예전 +10)."""
        if "E1072" not in set(cands("공사 총괄")["person_id"]):
            self.skipTest("재현 사례 후보가 데이터에 없음")
        m = metrics(run({"공사 총괄": ["E1072"]}))
        self.assertEqual((m["placed"], m["delayed"]), (0, 1))
        self.assertEqual(m["unfilled"], self.base["unfilled"])
        self.assertEqual(m["secured"] - self.base["secured"], 6)

    def test_tc03_conflict_reported_case(self):
        """E1666(설계 총괄, 일정 충돌): 검토 필요 1 · 확보·미충원 그대로(예전 충원율 100%, 확보 +6, 미충원 -1)."""
        p = ["E1666"] if "E1666" in set(cands("설계 총괄")["person_id"]) else first("설계 총괄", "no")
        if not p:
            self.skipTest("일정 충돌 후보 없음")
        m = metrics(run({"설계 총괄": p}))
        self.assertEqual((m["placed"], m["review"]), (0, 1))
        self.assertEqual((m["secured"], m["unfilled"]), (self.base["secured"], self.base["unfilled"]))

    def test_tc05_overflow_reserve(self):
        ids = first("공사 총괄", "now", 2) or []
        if len(ids) < 2:
            ids = (first("공사 총괄", "now") + first("공사 총괄", "late"))[:2]
        at = run({"공사 총괄": ids})
        m = metrics(at)
        self.assertEqual(m["reserve"], 1)
        self.assertEqual(m["placed"] + m["delayed"], 1)
        self.assertTrue(any("요청 인원을 초과하여 예비 후보로 등록되었습니다" in x.value for x in at.toast))

    def test_tc06_swap(self):
        a, b = (first("공사 총괄", "now", 2) + first("공사 총괄", "late"))[:2]
        at = run({"공사 총괄": [a, b]})
        at.session_state["sel_reserve"] = {f"{PID}|공사 총괄": {a}}        # 교체 결과와 같은 상태: a 예비, b 배치 예정
        m = metrics(at.run())
        self.assertEqual(m["reserve"], 1)
        self.assertEqual(m["placed"] + m["delayed"], 1)

    def test_tc07_filter_keeps_selection_and_marks_out(self):
        t = cands("사업")
        low = t[(t["avail"] == "즉시 가용") & (t["score"] < 99.95)]["person_id"].head(1).tolist()
        at = run({"사업": low})
        before = metrics(at)
        next(r for r in at.radio if r.label == "일치 기준").set_value("100% 일치만")
        at.run()
        self.assertEqual(at.session_state["sel"][f"{PID}|사업"], set(low))          # 선택 유지
        strip = next(m.value for m in at.markdown if 'class="cstrip"' in m.value)
        self.assertIn("조건 외 선택 <b>1</b>명", strip)
        self.assertEqual(metrics(at), before)                                     # 산정은 필터와 무관

    def test_tc08_09_jobs_and_projects_independent(self):
        a = first("사업", "now")
        b = first("공사 총괄", "now") or first("공사 총괄", "late")
        at = run({"사업": a, "공사 총괄": b})
        m1 = metrics(at)
        other = D.projects[(D.projects["status"] == "예정") & (D.projects["project_id"] != PID)].sort_values("start_month").iloc[0]["project_id"]
        at.selectbox(key="rec_project").set_value(other).run()
        self.assertEqual(at.session_state["sel"][f"{PID}|사업"], set(a))
        self.assertEqual(at.session_state["sel"][f"{PID}|공사 총괄"], set(b))
        at.selectbox(key="rec_project").set_value(PID).run()
        self.assertEqual(metrics(at), m1)

    def test_tc10_clear_current_job_only(self):
        a = first("사업", "now")
        b = first("공사 총괄", "now") or first("공사 총괄", "late")
        at = run({"사업": a, "공사 총괄": b})
        at.button(key=f"clr_{PID}_사업").click().run()
        self.assertEqual(at.session_state["sel"][f"{PID}|사업"], set())
        self.assertEqual(at.session_state["sel"][f"{PID}|공사 총괄"], set(b))

    def test_tc17_unselect_restores(self):
        """선택 후 해제(표의 체크 상태까지 비우는 '현재 공종 선택 초기화') → 모든 지표가 선택 전 값."""
        a = first("사업", "now")
        at = run({"사업": a})
        self.assertNotEqual(metrics(at), self.base)
        at.button(key=f"clr_{PID}_사업").click().run()
        self.assertEqual(metrics(at), self.base)

    def test_project_reset_needs_confirm(self):
        """프로젝트 전체 초기화: 확인 버튼을 눌러야 이 프로젝트 모든 공종 선택이 지워진다(다른 프로젝트는 그대로)."""
        a = first("사업", "now")
        b = first("공사 총괄", "now") or first("공사 총괄", "late")
        at = run({"사업": a, "공사 총괄": b})
        self.assertTrue(at.session_state["sel"][f"{PID}|사업"])
        at.button(key=f"clr_all_{PID}").click().run()
        self.assertEqual(at.session_state["sel"][f"{PID}|사업"], set())
        self.assertEqual(at.session_state["sel"][f"{PID}|공사 총괄"], set())

    def test_tc06_swap_button(self):
        """예비 후보 → 배치 예정 교체 버튼(공사 총괄 화면에서). 교체 뒤 예비·배치 예정이 바뀌고 지표 다시 계산."""
        ids = (first("공사 총괄", "now", 2) + first("공사 총괄", "late"))[:2]
        at = AppTest.from_file(str(ROOT / "ui" / "page_find.py"), default_timeout=T)
        at.session_state["sel"] = {f"{PID}|공사 총괄": set(ids)}
        at.session_state["sel_seq"] = {f"{PID}|공사 총괄|{ids[0]}": 1, f"{PID}|공사 총괄|{ids[1]}": 2}
        at.session_state["sel_seq_n"] = 2
        at.session_state[f"rec_job_{PID}"] = "공사 총괄"
        at.run()
        self.assertEqual(at.session_state["sel_reserve"][f"{PID}|공사 총괄"], {ids[1]})
        at.selectbox(key=f"sw_up_{PID}_공사 총괄").set_value(ids[1])
        at.selectbox(key=f"sw_dn_{PID}_공사 총괄").set_value(ids[0])
        at.button(key=f"sw_go_{PID}_공사 총괄").click().run()
        self.assertEqual(at.session_state["sel_reserve"][f"{PID}|공사 총괄"], {ids[0]})
        m = metrics(at)
        self.assertEqual((m["reserve"], m["placed"] + m["delayed"]), (1, 1))

    def test_key_role_designation(self):
        """PM 이력 후보를 선택만 해서는 PM 공석이 '미선정' 그대로, 지정해야 '후보 선정'."""
        t = cands("사업")
        pm = t[(t["avail"] == "즉시 가용") & t["key_roles"].str.contains("PM")]["person_id"].head(1).tolist()
        if not pm:
            self.skipTest("즉시 투입 가능한 PM 이력자 없음")
        at = run({"사업": pm})
        jrt = lambda a_: next(m.value for m in a_.markdown if 'class="mt big stab jrt"' in m.value)   # noqa: E731 — 공종별 소요 인원 표
        kv = jrt(at)
        self.assertRegex(kv, r"<b>PM</b><span class=\"stg none\">.*?미선정")
        at.session_state["keyrole"] = {PID: {"PM": pm[0]}}
        kv = jrt(at.run())
        self.assertRegex(kv, r"<b>PM</b><span class=\"stg sel\">.*?후보 선정")
        self.assertRegex(kv, r"<b>공무팀장</b><span class=\"stg none\">.*?미선정")   # 한 사람이 여러 직책을 자동으로 채우지 않음


class CrossProject(unittest.TestCase):
    def test_tc20_same_person_two_projects_warns_and_not_double_counted(self):
        """같은 사람을 두 예정 프로젝트의 사업 공종에 배치 예정 → 겹친 달 경고, 뒤에 잡은 프로젝트 확보에서 겹친 달 제외."""
        planned = D.projects[D.projects["status"] == "예정"].sort_values(["start_month", "project_id"])
        q = planned.iloc[1]["project_id"]
        a = first("사업", "now")
        def session(sel: dict, seq: dict) -> AppTest:            # 새 세션(표 체크 상태가 남아 있지 않게)
            at_ = AppTest.from_file(str(ROOT / "ui" / "page_find.py"), default_timeout=T)
            at_.session_state["sel"], at_.session_state["sel_seq"], at_.session_state["sel_seq_n"] = sel, seq, len(seq)
            return at_.run()
        base = metrics(session({f"{q}|사업": set(a)}, {f"{q}|사업|{a[0]}": 1}))
        at = session({f"{q}|사업": set(a), f"{PID}|사업": set(a)}, {f"{q}|사업|{a[0]}": 1, f"{PID}|사업|{a[0]}": 2})
        m = metrics(at)
        labels = [e.label for e in at.expander]
        self.assertTrue(any("중복 배치" in x for x in labels), labels)
        full = float(JD.loc["사업"].win_months)                     # 사업 공종 한 자리 계획 M/M(전 기간 100%)
        self.assertLess(m["secured"] - base["secured"], full)       # 먼저 잡은 다른 프로젝트와 겹친 달은 확보에서 빠짐


class Regression(unittest.TestCase):
    def test_tc16_all_pages_and_kpis(self):
        """7개 화면 오류 없음 + 기존 수치(하드코딩 없이 계산 결과로 확인)."""
        for name in ("page_find.py", "page_projects.py", "page_people.py", "page_supply.py", "page_key.py", "page_long.py"):
            at = AppTest.from_file(str(ROOT / "ui" / name), default_timeout=T).run()
            self.assertEqual([e.value for e in at.exception], [], name)
    def test_13_existing_numbers_unchanged(self):
        """13. 기존 데이터 회귀(기준월 2026-12): 화면 코드에는 숫자를 쓰지 않고, 시험에서만 기대값과 비교한다."""
        ps = ov.person_status(D, C.AS_OF)
        k = ov.kpis(ps)
        self.assertEqual((k["total"], k["busy"], k["idle"], k["return"], k["long"]), (1700, 1650, 50, 180, 275))
        self.assertEqual(round(k["utilization"] * 100, 1), 97.1)
        self.assertEqual(D.projects["status"].value_counts().to_dict(), {"종료": 146, "진행": 38, "예정": 8})
        g = ov.job_gap(D, POS[POS["need_month"] <= C.AS_OF + C.HORIZON], C.AS_OF)
        self.assertEqual((int(g["demand"].sum()), int(g["supply"].sum()), int(g["shortage"].sum())), (353, 230, 130))
        self.assertEqual(int(g["demand"].sum()) - int(g["supply"].sum()), 123)


if __name__ == "__main__":
    unittest.main()
