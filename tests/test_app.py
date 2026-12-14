r"""화면 실행 시험(Streamlit AppTest): 각 페이지가 오류 없이 뜨고 주요 동작이 되는지 확인한다.

실행: .venv\Scripts\python.exe -m unittest discover -s tests -v
"""
import json
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
T = 180


def page(name: str) -> AppTest:
    return AppTest.from_file(str(ROOT / "ui" / name), default_timeout=T)


def search_page() -> AppTest:
    """인력 찾기의 '경험 조건 검색' 하위 메뉴(app.py가 find_mode를 넣는 것과 같게)."""
    at = page("page_find.py")
    at.session_state["find_mode"] = "경험 조건 검색"
    return at.run()


def cand_rows(at: AppTest, key_part: str) -> list:
    """후보 표 컴포넌트(cand_table)가 화면으로 보낸 행 목록. key_part가 든 첫 컴포넌트 기준."""
    for e in at.get("bidi_component"):
        if e.proto.component_name == "cand_table" and key_part in e.proto.id:
            return json.loads(e.proto.json)["rows"]
    return []


class PagesRun(unittest.TestCase):
    def test_all_pages_start_without_exception(self):
        for name in ("page_find.py", "page_projects.py", "page_people.py", "page_supply.py", "page_key.py", "page_long.py"):
            at = page(name).run()
            self.assertEqual([e.value for e in at.exception], [], name)

    def test_app_navigation_runs(self):
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=T).run()
        self.assertEqual([e.value for e in at.exception], [])
        self.assertEqual(at.session_state["find_mode"], "신규 프로젝트 추천")     # 기본 하위 메뉴

    def test_view_conditions_are_in_sidebar(self):
        for name, label in (("page_projects.py", "상태"), ("page_people.py", "상태"), ("page_supply.py", "판정")):
            at = page(name).run()
            self.assertIn(label, [r.label for r in at.sidebar.radio], name)

    def test_find_search_mode_and_strict_toggle(self):
        at = search_page()
        self.assertEqual([e.value for e in at.exception], [])
        strict = [r for r in at.radio if r.label == "일치 기준"][0]
        strict.set_value("일치도 높은 순").run()
        self.assertEqual([e.value for e in at.exception], [])
        # 검색 결과는 마우스 올림 팝업 후보 표(ui/cand_table.py, st.components.v2)로 그린다(2026-12-09)
        rows = cand_rows(at, "search_table")
        self.assertGreater(len(rows), 0)
        for k in ("id", "status", "exp", "m_product", "m_job", "ev_title"):        # 팝업·표에 쓰는 값이 다 있는지
            self.assertIn(k, rows[0])

    def test_find_search_layout_and_match_dots(self):
        """경험 조건 검색(2026-12-10 사용자 요청): 일치 조건은 머리글에 조건 이름 한 번, 칸에는 ●/○(행마다 글자 반복 없음),
        '상위 N명 표시'는 검색 결과 제목 줄 오른쪽, 일치 기준·가용 조건은 찾고 싶은 경험 오른쪽 '보기 조건'."""
        at = search_page()
        self.assertFalse([n for n in at.number_input if n.label == "표시할 상위 인원"])          # 예전 숫자 입력 칸은 없다
        top = [s_ for s_ in at.selectbox if s_.label == "표시할 상위 인원"][0]
        self.assertEqual(top.value, 100)
        [r for r in at.radio if r.label == "일치 기준"][0].set_value("일치도 높은 순")
        top.set_value(20).run()
        self.assertEqual([e.value for e in at.exception], [])
        self.assertEqual(len(cand_rows(at, "search_table")), 20)
        top.set_value(100).run()        # 첫 조건은 100% 일치가 56명이라 100명까지 넓혀야 불일치 칸이 보인다
        for e in at.get("bidi_component"):
            if e.proto.component_name == "cand_table" and "search_table" in e.proto.id:
                d = json.loads(e.proto.json)
        dots = [c for c in d["cols"] if c.get("type") == "dot"]
        self.assertEqual([c["label"] for c in dots], ["상품", "발주처", "지역", "공종"])
        self.assertTrue(all(c["group"] == "일치 조건" for c in dots))
        self.assertNotIn("mc", d["rows"][0])
        self.assertTrue(all(isinstance(r_[c["k"]], bool) for r_ in d["rows"] for c in dots))      # 고른 조건: 일치 ●(참)/불일치 ✕(거짓)
        self.assertIn(False, [r_[c["k"]] for r_ in d["rows"] for c in dots])                      # 일치도 높은 순이라 불일치 칸이 있다
        # 2026-12-13 사용자 요청: 조건을 하나 빼도 4칸은 그대로, 뺀 조건 칸은 모든 행이 ○(None)
        [s_ for s_ in at.selectbox if s_.label == "발주처"][0].set_value("(조건 없음)").run()
        for e in at.get("bidi_component"):
            if e.proto.component_name == "cand_table" and "search_table" in e.proto.id:
                d = json.loads(e.proto.json)
        self.assertEqual([c["label"] for c in d["cols"] if c.get("type") == "dot"], ["상품", "발주처", "지역", "공종"])
        self.assertTrue(all(r_["m_client"] is None for r_ in d["rows"]))
        self.assertTrue(all(isinstance(r_[k], bool) for r_ in d["rows"] for k in ("m_product", "m_region", "m_job")))
        self.assertIn("○ 검색 조건으로 고르지 않음", " ".join(c.value for c in at.caption))

    def test_find_search_requires_a_condition(self):
        at = search_page()
        for sb in at.selectbox:
            if sb.label in ("상품(분야)", "발주처", "지역", "공종(직무)"):
                sb.set_value("(조건 없음)")
        at.run()
        self.assertEqual([e.value for e in at.exception], [])
        self.assertTrue(any("조건을 하나 이상" in c.value for c in at.caption))     # 빈 상태 안내는 회색 안내 줄(C.empty)

    def test_find_recommend_planned_project_flow(self):
        """신규 프로젝트 추천: 메인 화면 맨 위 필터 줄에서 예정 프로젝트를 찾아 고르면 그 프로젝트의 공종별 후보 표가 나온다."""
        at = page("page_find.py").run()

        def proj():
            return [s_ for s_ in at.selectbox if s_.label.startswith("예정 프로젝트")][0]     # 매번 현재 화면에서 다시 찾는다
        self.assertEqual(len(proj().options), 8)
        self.assertFalse([s_ for s_ in at.sidebar.selectbox if s_.label.startswith("예정 프로젝트")])  # 왼쪽 메뉴가 아니라 본문
        for opt in proj().options[1:3]:
            proj().set_value(opt).run()
            self.assertEqual([e.value for e in at.exception], [], opt)
            self.assertTrue(cand_rows(at, "cand_"))
        [m for m in at.multiselect if m.label == "상품"][0].set_value(["석유화학"]).run()            # 상품으로 좁히기
        self.assertEqual([e.value for e in at.exception], [])
        self.assertEqual(len(proj().options), 2)                                           # 석유화학 예정 2건
        [m for m in at.multiselect if m.label == "상품"][0].set_value([]).run()
        [t for t in at.text_input if t.label.startswith("프로젝트명")][0].set_value("오창").run()      # 이름 검색
        self.assertEqual([e.value for e in at.exception], [])
        self.assertEqual(len(proj().options), 1)
        self.assertIn("오창 전자부품 신공장", proj().options[0])                              # 선택지는 화면 표시 이름

    def test_find_recommend_strict_mode(self):
        at = page("page_find.py").run()
        self.assertTrue(any(cand_rows(at, "cand_")))                 # 추천 후보 표(직무별 탭)에 후보가 있다
        [r for r in at.radio if r.label == "일치 기준"][0].set_value("100% 일치만").run()
        self.assertEqual([e.value for e in at.exception], [])

    def test_projects_filters(self):
        at = page("page_projects.py").run()
        [r for r in at.sidebar.radio if r.label == "상태"][0].set_value("진행").run()
        self.assertEqual([e.value for e in at.exception], [])
        [t for t in at.sidebar.text_input if "검색" in t.label][0].set_value("Najd").run()
        self.assertEqual([e.value for e in at.exception], [])
        # 적용 조건은 '적용 조건' 줄(fbar)에 칩으로 나온다(2026-12-09 레이아웃 개편)
        bar = [m.value for m in at.markdown if 'class="fbar"' in m.value]
        self.assertTrue(bar and '<span class="fc">진행</span>' in bar[0] and "검색 ‘Najd’" in bar[0])

    def test_projects_region_filter_domestic_then_overseas(self):
        """지역 선택지: 국내(권역) → 해외(국가) 순, '국내 · 경인'처럼 구분을 붙여 보인다. 국내·해외를 먼저 고르면 그 지역만(2026-12-10)."""
        at = page("page_projects.py").run()
        reg = [m for m in at.sidebar.multiselect if m.label == "지역"][0]
        self.assertEqual(reg.options[:2], ["국내 · 경인", "국내 · 충청"])
        self.assertEqual(reg.options[-1], "해외 · 멕시코")
        [r for r in at.sidebar.radio if r.label == "국내·해외"][0].set_value("해외").run()
        self.assertEqual([e.value for e in at.exception], [])
        reg = [m for m in at.sidebar.multiselect if m.label == "지역"][0]
        self.assertTrue(all(o.startswith("해외 · ") for o in reg.options))
        self.assertEqual(reg.options[0], "해외 · 사우디")

    def test_people_filters(self):
        at = page("page_people.py").run()
        [r for r in at.sidebar.radio if r.label == "상태"][0].set_value("Demob 예정").run()
        self.assertEqual([e.value for e in at.exception], [])
        [c for c in at.sidebar.checkbox if "장기" in c.label][0].set_value(True).run()
        self.assertEqual([e.value for e in at.exception], [])

    def test_supply_verdict_filter_in_sidebar(self):
        at = page("page_supply.py").run()
        [r for r in at.sidebar.radio if r.label == "판정"][0].set_value("경력 채용 검토").run()
        self.assertEqual([e.value for e in at.exception], [])

    def test_projects_gantt_shows_all_live_and_planned(self):
        """간트는 진행·예정 프로젝트를 모두 그린다(2026-12-09 UX 검토 전에는 30건 제한으로 34건 중 4건, 그중 P175가 빠졌다)."""
        import pandas as pd
        pr = pd.read_csv(ROOT / "data_ops" / "projects.csv")
        expected = int(pr["status"].isin(["진행", "예정"]).sum())
        at = page("page_projects.py").run()
        g = [m.value for m in at.markdown if 'class="gt"' in m.value]
        self.assertTrue(g)
        self.assertEqual(g[0].count('<div class="grow" title='), expected)
        self.assertIn("~32.03", g[0])                               # 표시 기간 밖으로 이어지는 P175는 종료월을 적는다

    def test_people_job_panel_fixed_order(self):
        """직무별 가동 현황은 직무 순서 고정(2026-12-11 사용자 요청): 사업, 공사 총괄, 공사 6공종, 설계 총괄, 설계 9공종."""
        import re
        import sys
        sys.path.insert(0, str(ROOT))
        from ui import common as C
        at = page("page_people.py").run()
        self.assertEqual([e.value for e in at.exception], [])
        md = [m.value for m in at.markdown if 'class="jlist"' in m.value][0]
        jobs = re.findall(r'data-job="([^"]+)"', md)
        self.assertEqual(jobs, C.JOB_ORDER)
        # 직군 묶음(2026-12-11): 직군 이름은 띠에 한 번씩, 행에는 공종 이름만('공사-'·'설계-' 되풀이 없음)
        self.assertEqual(re.findall(r'<div class="jgn"[^>]*><b>([^<]+)</b>', md), ["사업", "공사", "설계"])
        self.assertIn('grid-row:span 7', md)                              # 공사 총괄 + 6공종
        self.assertIn('grid-row:span 10', md)                             # 설계 총괄 + 9공종
        self.assertNotIn('<div class="jt">공사-', md)
        self.assertEqual(re.findall(r'<div class="jt">([^<]*)</div>', md)[:3], ["", "총괄", "토목"])

    def test_people_detail_shows_current_and_next_project(self):
        at = page("page_people.py").run()
        self.assertEqual([e.value for e in at.exception], [])
        kv = [m.value for m in at.markdown if 'class="kv"' in m.value]
        self.assertTrue(kv and "현재 프로젝트" in kv[0] and "다음 프로젝트" in kv[0])

    def _ops(self):
        import sys
        sys.path.insert(0, str(ROOT / "src"))
        import ops_views as ov
        import pandas as pd
        import recommender as rc
        d = rc.load_data(ROOT / "data_ops")
        as_of = rc.to_month(2026, 12)
        ps = ov.person_status(d, as_of)
        pos = pd.read_csv(ROOT / "data_ops" / "positions.csv")
        return ov, d, as_of, ps, pos[pos["need_month"] <= as_of + 6]

    def test_key_people_page(self):
        """핵심 인력(2026-12-14 사용자 요청: 장기와 분리, 인력 현황판의 하위 화면). 핵심 인력 = 핵심직책 이력 + 승계 후보.
        승계 후보(같은 날 사용자 요청): 그 직책 수행자가 아닌 사람 중 매년 검증 통과자, 승계 비율 = 현재 수행의 100%,
        PM은 공무팀장 60% · 공사팀장 30% · EM 10% 출신. 공석 충당 초안 = 이력자 우선, 없으면 승계 후보."""
        import re
        import sys
        import pandas as pd
        ov, d, as_of, ps, pos6 = self._ops()
        sys.path.insert(0, str(ROOT / "src"))
        import succession_pool as SP
        pool = pd.read_csv(ROOT / "data_ops" / "succession_pool.csv", dtype={"person_id": str})
        pd.testing.assert_frame_equal(pool, SP.build(d).astype(pool.dtypes.to_dict()), check_like=True)   # 다시 만들어도 같다
        sc = ov.succession_candidates(pool)
        serve = SP.serving_counts(d, as_of)
        n_by = sc.groupby("target").size()
        for r in ov.KEY_ROLES:
            self.assertEqual(int(n_by[r]), serve[r])                                                  # 승계 비율 100%
        pm = sc[sc["target"] == "PM"]["feeder"].value_counts()
        self.assertEqual(pm.to_dict(), SP.split(serve["PM"], ov.SUCCESSION_SOURCES["PM"]))          # 공무팀장 60 · 공사팀장 30 · EM 10%
        self.assertEqual(set(pm.index), {"공무팀장", "공사팀장", "EM"})
        a = d.assignments[d.assignments["start_month"] <= as_of]
        has = a.groupby(["person_id", "role"]).size()
        self.assertTrue(all(has.get((p, t), 0) == 0 for p, t in zip(sc["person_id"], sc["target"])))   # 그 직책 수행·이력자 아님
        self.assertTrue((sc["years"] >= SP.MIN_YEARS).all())
        self.assertTrue(sc["verified_year"].between(SP.START_YEAR, as_of // 12).all())
        self.assertGreater(int((sc["verified_year"] > SP.START_YEAR).sum()), 0)                       # 해마다 추가된 후보가 있다
        vp = ov.key_vacancy_plan(d, ps, pos6, as_of, sc)
        P = ps.set_index("person_id")
        self.assertEqual(len(vp), int(pos6.loc[pos6["role"].isin(ov.KEY_ROLES), "headcount"].sum()))   # 공석 24개 모두 한 줄씩
        self.assertFalse(vp["person_id"].dropna().duplicated().any())                                 # 한 사람은 한 공석에만
        for v in vp.itertuples():
            if v.kind == "이력자":
                self.assertIn(v.role, P.at[v.person_id, "key_roles"])
            if v.kind == "승계 후보":
                self.assertIn(v.person_id, set(sc.loc[sc["target"] == v.role, "person_id"]))
            if v.kind != "미충당":
                self.assertIn(P.at[v.person_id, "status"], ov.SUPPLY_STATUS)
                self.assertLessEqual(P.at[v.person_id, "available_from"], v.need_month)          # 필요 시점까지 투입 가능
        at = page("page_key.py").run()
        self.assertEqual([e.value for e in at.exception], [])
        allmd = " ".join(m.value for m in at.markdown)
        self.assertIn("예정 핵심직책 공석", allmd)
        self.assertIn("승계 비율", allmd)
        self.assertNotIn("휴식 없이 다음 배정", allmd)                     # 장기(순환) 내용은 이 화면에 없다
        roles = [m.value for m in at.markdown if "충당 후 비율" in m.value][0]
        self.assertEqual(re.findall(r'<td class="nw s">([^<]+)</td>', roles), ov.KEY_ROLES)
        self.assertEqual(len(cand_rows(at, "key_list")), int((ps["key_roles"] != "").sum()))
        self.assertEqual(len(cand_rows(at, "key_succ_PM")), serve["PM"])
        self.assertFalse([n for n in at.sidebar.number_input if n.label.startswith("승계 후보")])     # 예전 기준 입력칸은 없앰
        [r for r in at.sidebar.radio if r.label == "상태"][0].set_value("가용(가용 인력·Demob 예정)").run()
        self.assertEqual(len(cand_rows(at, "key_list")), int(((ps["key_roles"] != "") & ps["status"].isin(ov.SUPPLY_STATUS)).sum()))

    def test_long_people_page(self):
        """장기 인력(2026-12-14 사용자 요청: 핵심과 분리, 순환에 집중, 인력 현황판의 하위 화면). 장기 = 연속 투입 60개월(사용자 확정).
        검토 신호: 휴식 없이 다음 배정 = 6개월 안 종료 후 2개월 안에 후속 배정."""
        ov, d, as_of, ps, pos6 = self._ops()
        rr = ov.rest_review(ps)
        self.assertEqual(len(rr), int(ps["long_flag"].sum()))
        self.assertTrue(set(rr["signal"]) <= set(ov.REST_ORDER))
        nr = rr[rr["signal"] == ov.REST_NOREST]
        self.assertTrue(((nr["status"] == ov.ST_BOOKED) & (nr["next_start"] - nr["cur_end"] - 1 <= ov.GAP_TOL)).all())
        self.assertTrue((rr["run_at_end"] == rr["run_months"] + rr["cur_end"] - as_of).all())          # 종료 때 연속 개월
        at = page("page_long.py").run()
        self.assertEqual([e.value for e in at.exception], [])
        allmd = " ".join(m.value for m in at.markdown)
        self.assertIn("휴식 없이 다음 배정", allmd)
        self.assertNotIn("승계 후보", allmd)                              # 핵심 인력 내용은 이 화면에 없다
        self.assertEqual(len(cand_rows(at, "long_list")), len(rr))
        [m for m in at.sidebar.multiselect if m.label == "검토 신호"][0].set_value([ov.REST_NOREST]).run()
        self.assertEqual(len(cand_rows(at, "long_list")), len(nr))
        [m for m in at.sidebar.multiselect if m.label == "직무"][0].set_value(["사업"]).run()
        self.assertEqual(len(cand_rows(at, "long_list")), int((nr["job"] == "사업").sum()))

    def test_people_subpages_in_menu(self):
        """메뉴: 현황판 › 인력 현황판 아래에 핵심 인력·장기 인력(하위 화면처럼 들여 씀). 예전 '장기·핵심 인력' 한 화면은 없다."""
        src = (ROOT / "app.py").read_text(encoding="utf-8")
        i_people, i_key, i_long = (src.index('url_path="people"'), src.index('url_path="key"'), src.index('url_path="long"'))
        self.assertLess(i_people, i_key)
        self.assertLess(i_key, i_long)
        self.assertIn('[href$="/key"]', src)
        self.assertNotIn("page_talent", src)
        self.assertFalse((ROOT / "ui" / "page_talent.py").exists())
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=T).run()
        self.assertEqual([e.value for e in at.exception], [])

    def test_person_names_and_photos(self):
        """2026-12-14 사용자 요청: 사번에 가상 이름, 검색 결과 팝업에 사진(가상 얼굴 일러스트).
        이름은 1,700명 모두 다르고 파일은 생성기와 같으며(시드 고정), 이름·사진은 표시에만 쓴다."""
        import sys
        import xml.dom.minidom
        import pandas as pd
        sys.path.insert(0, str(ROOT / "src"))
        import person_profiles as PP
        people = pd.read_csv(ROOT / "data_ops" / "people.csv")
        saved = PP.load(ROOT / "data_ops" / "person_profiles.csv")
        self.assertEqual(len(saved), len(people))
        self.assertTrue(saved["name"].is_unique)
        pd.testing.assert_frame_equal(saved, PP.build(people).astype(str))          # 다시 만들어도 같다
        xml.dom.minidom.parseString(PP.avatar_svg("E0001", "f", "설계", True))       # 그림이 올바른 SVG
        self.assertNotEqual(PP.avatar_svg("E0001"), PP.avatar_svg("E0002"))
        # 검색 결과: 첫 칸 '이름 · 사번', 행마다 이름·사진
        at = search_page()
        self.assertEqual([e.value for e in at.exception], [])
        rows = cand_rows(at, "search_table")
        nm = dict(zip(saved["person_id"], saved["name"]))
        self.assertTrue(all(r_["name"] == nm[r_["id"]] for r_ in rows))
        self.assertTrue(all(r_["photo"].startswith("data:image/svg+xml;base64,") for r_ in rows))
        for e in at.get("bidi_component"):
            if e.proto.component_name == "cand_table" and "search_table" in e.proto.id:
                self.assertEqual(json.loads(e.proto.json)["cols"][0]["label"], "이름 · 사번")
        # 추천 화면 후보 표도 같은 팝업(이름·사진)
        rec = cand_rows(page("page_find.py").run(), "cand")
        self.assertTrue(rec and rec[0]["name"] and rec[0]["photo"])
        # 인력 현황판: 목록에 이름 칸, 이름으로 검색, 상세에 사진
        at = page("page_people.py").run()
        self.assertIn("이름", at.dataframe[0].value.columns)
        pick = saved["name"].iloc[100]
        [t_ for t_ in at.sidebar.text_input if t_.label == "사번·이름 검색"][0].set_value(pick).run()
        self.assertEqual([e.value for e in at.exception], [])
        self.assertEqual(list(at.dataframe[0].value["이름"]), [pick])
        self.assertTrue(any("data:image/svg+xml;base64," in m.value and pick in m.value for m in at.markdown))

    def test_recommend_status_panel_and_job_progress_pills(self):
        """추천 화면: 선택 현황(지표 4개 + 전체 공종 CSV)과 공종 버튼의 '배치 예정/요청' 표시(2026-12-14 선택 ≠ 배치)."""
        at = page("page_find.py").run()
        tiles = [m.value for m in at.markdown if 'class="tiles"' in m.value]
        self.assertTrue(tiles and "배치 예정 / 요청" in tiles[0] and "미충원" in tiles[0] and "M/M 확보율" in tiles[0])
        self.assertTrue(any(b.proto.label.startswith("선택 인력 CSV") for b in at.get("download_button")))
        opts = [o.content for o in at.get("button_group")[0].proto.options]       # 공종 버튼 글자: '사업  0/2'
        self.assertTrue(opts and all(o.split()[-1].count("/") == 1 for o in opts), opts)

    def test_ui_messages_use_polite_form(self):
        """안내·경고·설명 문구는 '~합니다/~하세요'로 통일한다(예전: '~이다', '~해 달라', '~보라'가 섞여 있었다)."""
        import ast
        import re
        bad = re.compile(r"(?<!니)다\.|달라\.|보라\.")
        kinds = {"info", "warning", "error", "success", "caption"}
        found = []
        for f in sorted((ROOT / "ui").glob("page_*.py")):
            for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
                if not isinstance(node, ast.Call):
                    continue
                fn = node.func.attr if isinstance(node.func, ast.Attribute) else ""
                parts = list(node.args) if fn in kinds else []
                parts += [k.value for k in node.keywords if k.arg == "help"]
                if fn == "append" and node.args and isinstance(node.args[0], ast.Tuple):      # notes.append(("warning", "..."))
                    t = node.args[0].elts
                    if t and isinstance(t[0], ast.Constant) and t[0].value in kinds | {"warning", "error"}:
                        parts += t[1:]
                for p_ in parts:
                    for s in ast.walk(p_):
                        if isinstance(s, ast.Constant) and isinstance(s.value, str) and bad.search(s.value):
                            found.append(f"{f.name}:{s.lineno}: {s.value[:40]}")
        self.assertEqual(found, [])

    def test_supply_page_is_six_month_only(self):
        """수급·채용 화면은 6개월 비교: 2027 하반기 착수 예정 2건의 요청·핵심직책 공석은 빼고, 뺐다는 것을 안내줄에 적는다(2026-12-10)."""
        at = page("page_supply.py").run()
        self.assertEqual([e.value for e in at.exception], [])
        md = " ".join(m.value for m in at.markdown)
        self.assertNotIn("Altamira", md)
        self.assertNotIn("Alberta", md)
        self.assertIn("6개월 뒤 착수 예정 2건", md)
        self.assertIn("예정 핵심직책 공석 24개", md)                     # 6개월 안 예정 6건 × 4직책

    def test_supply_job_table_fixed_order(self):
        """수급 화면 직무별 수급 표·요청서 직무 선택은 직무 순서 고정(2026-12-11 사용자 요청), 요청서는 처음에 부족 최대 직무."""
        import re
        import sys
        sys.path.insert(0, str(ROOT))
        from ui import common as C
        at = page("page_supply.py").run()
        self.assertEqual([e.value for e in at.exception], [])
        md = [m.value for m in at.markdown if 'class="mt big stab"' in m.value][0]
        self.assertEqual(re.findall(r'data-job="([^"]+)"', md), C.JOB_ORDER)
        sb = [s_ for s_ in at.selectbox if s_.label == "직무"][0]
        self.assertEqual(sb.options, C.JOB_ORDER)
        self.assertEqual(sb.value, "공사-배관")                         # 부족 26명으로 가장 많음

    def test_supply_integrated_table(self):
        """통합 직무 수급표(2026-12-11 사용자 결정): 시점별·직군별·부족 직무 소요 구성 패널과 직무표가 같은 숫자를 되풀이해 표 하나로.
        직군 띠 + 소계 줄(직군별 대체), 부족·가용(가용 인력+Demob)·소요·소요처(진행 미충원 + 6개월 안 예정 프로젝트), 합계 = 부족 130."""
        import re
        at = page("page_supply.py").run()
        self.assertEqual([e.value for e in at.exception], [])
        allmd = " ".join(m.value for m in at.markdown)
        for gone in ("소요 구성 — 상위 프로젝트", "부족 직무의 소요 구성", "직군별 소요 대비 가용", ">부족률<"):
            self.assertNotIn(gone, allmd)
        self.assertIn('class="tchart"', allmd)                             # 시점별 그래프는 오른쪽에 남는다
        md = [m.value for m in at.markdown if 'class="mt big stab"' in m.value][0]
        self.assertEqual(re.findall(r'<td class="band" rowspan="(\d+)">([^<]+)</td>', md), [("1", "사업"), ("8", "공사"), ("11", "설계")])
        self.assertEqual(md.count('class="subt"'), 2)                       # 공사·설계 소계
        tot = re.search(r'<tr class="tot"><td colspan="2">합계</td><td>(.*?)</td><td class="n">(\d+)</td><td class="n">(\d+)</td><td class="n">(\d+)</td>', md)
        self.assertEqual(tot.groups()[1:], ("130", "230", "353"))           # 부족·가용·소요 합계 = 위 지표
        # 부족(직무별 합)이 소요 − 가용과 다른 곳은 차이를 적는다(2026-12-11 사용자 질문: 공사 200 − 117 = 83인데 부족 90?)
        self.assertIn("순부족 123", tot.group(1))
        self.assertIn("여유 7 별도(공사 총괄 +7)", re.sub(r"<[^>]+>", "", tot.group(1)))   # 줄 접힘용 span을 걷고 확인
        subs = re.findall(r'<tr class="subt"><td class="nw">소계</td><td>(.*?)</td><td class="n">(\d+)</td>', md)
        self.assertEqual([n for _, n in subs], ["90", "32"])
        self.assertIn("순부족 83", subs[0][0])                               # 공사: 200 − 117 = 83, 총괄 여유 7 별도 → 90
        self.assertEqual(subs[1][0], "")                                    # 설계: 106 − 74 = 32 = 부족 합 → 설명 없음
        sa = re.search(r'<tr data-job="사업">.*?</tr>', md).group(0)
        self.assertIn("<b>8</b>", sa)                                       # 사업: 소요 47 − 가용 39 = 부족 8
        self.assertIn('39<small>3+36</small>', sa)                          # 가용 39 = 가용 인력 3 + Demob 예정 36
        self.assertIn('+7</span>', re.search(r'<tr data-job="공사 총괄">.*?</tr>', md).group(0))   # 여유는 +N
        self.assertEqual(md.count("Yanbu"), 2)                             # 프로젝트 이름은 머리글에 한 번(글자 + 도움말)
        self.assertIn('title="Yanbu Ammonia-Urea Plant · 착수 2027-01 · 예정 요청 51명"', md)
        # 2026-12-14 사용자 요청: 예정 프로젝트는 착수가 가장 가까운 대표 3건만 칸으로, 나머지는 '그 외 N건' 한 칸(칸 수 고정)
        # 머리글은 짧게(같은 날 사용자 요청): 현장명 + '27.01 착수', 전체 이름은 도움말
        heads = re.findall(r'<th class="eq src pj"[^>]*><span class="pn">([^<]+)</span><small[^>]*>([^<]+)</small></th>', md)
        self.assertEqual(heads, [("Yanbu", "27.01 착수"), ("오창", "27.01 착수"), ("Dammam", "27.03 착수"), ("그 외 3건", "&nbsp;")])
        # '그 외' 칸은 착수 일자를 적지 않고(같은 날 사용자 요청), 부족 ~ 그 외 8칸은 같은 폭 몫(이어서 사용자 요청) + 고정 표 배치
        eq_w = re.findall(r'<th class="eq[^"]*" style="width:([\d.]+)%"', md)
        self.assertEqual(len(eq_w), 8)
        self.assertEqual(len(set(eq_w)), 1)
        self.assertIn("table.stab {table-layout:fixed;}", self.C.CSS if hasattr(self, "C") else __import__("ui.common", fromlist=["CSS"]).CSS)
        # 칸 폭 몫(%)의 합 = 100(직군·직무·부족·가용·소요 칸이 너무 좁다는 지적 → 칸마다 몫을 정함)
        ws = [float(w) for w in re.findall(r'<th[^>]*style="width:([\d.]+)%"', md)]
        self.assertAlmostEqual(sum(ws), 100.0)
        self.assertTrue(all(w >= 7 for w in ws[:2]) and all(w >= 8 for w in ws[3:6]))
        tot_src = re.findall(r'<td class="n">(\d+)</td>', re.search(r'<tr class="tot">.*?</tr>', md).group(0))[3:]
        self.assertEqual(tot_src, ["110", "51", "37", "48", "107"])        # 진행 미충원 · 대표 3건 · 그 외(37+41+29)
        self.assertEqual(sum(map(int, tot_src)), 353)                       # 소요처 칸의 합 = 소요 합계
        basis = " ".join(m.value for m in at.markdown if "<b>근거</b>" in m.value)
        self.assertIn("소요처: 진행 미충원", basis)                          # 요청서 근거(처음 선택 = 공사-배관)
        [r for r in at.sidebar.radio if r.label == "판정"][0].set_value("경력 채용 검토").run()
        md = [m.value for m in at.markdown if 'class="mt big stab"' in m.value][0]
        self.assertEqual(re.findall(r'data-job="([^"]+)"', md), ["공사-토목", "공사-기계", "공사-배관", "공사-전기"])

    def test_supply_add_request_and_clear(self):
        at = page("page_supply.py").run()
        [b for b in at.button if b.label == "요청 목록에 담기"][0].click().run()
        self.assertEqual([e.value for e in at.exception], [])
        self.assertEqual(len(at.session_state["hire_requests"]), 1)
        [b for b in at.button if b.label == "경력 채용 검토 대상 모두 담기"][0].click().run()
        self.assertEqual(len(at.session_state["hire_requests"]), 4)      # 경력 채용 검토 4개 직무
        [b for b in at.button if b.label == "모두 비우기"][0].click().run()
        self.assertEqual(len(at.session_state["hire_requests"]), 0)


class ChartHelpers(unittest.TestCase):
    """막대 글자가 잘리지 않고(좁으면 바깥), 밝은 막대 위에는 진한 글자를 쓰는지(dataviz 점검 1·7번)."""

    @classmethod
    def setUpClass(cls):
        import sys
        sys.path.insert(0, str(ROOT))
        from ui import common
        cls.C = common

    def test_ink_follows_fill_brightness(self):
        C = self.C
        for dark in (C.NAVY, C.BLUE, "#1d4f9a"):
            self.assertEqual(C.ink_on(dark), "#ffffff", dark)
        for light in (C.LBLUE, C.AMBER, C.TEAL, C.GRAY):
            self.assertEqual(C.ink_on(light), C.INK, light)

    def test_narrow_bar_puts_label_outside(self):
        h = self.C.hbar("진행 중", 29, 180, self.C.BLUE, "16%", "29건")   # 16% < 60% -> 바깥
        self.assertIn("left:calc(16.1% + 5px)", h)
        self.assertIn(">16%<", h)
        self.assertNotIn("overflow", h)

    def test_wide_bar_puts_label_inside_with_readable_ink(self):
        h = self.C.hbar("공사", 144, 234, self.C.LBLUE, "가용 144", "소요 234")   # 61.5% -> 안, 연파랑이라 진한 글자
        self.assertIn("right:38.5%", h)
        self.assertIn(f"color:{self.C.INK}", h)

    def test_empty_text_draws_no_label(self):
        self.assertNotIn("<span", self.C.hbar("PM", 29, 719, self.C.NAVY, "", "29명 · 2%"))

    def test_mini_table_escapes_and_marks_total(self):
        h = self.C.mini_table(["프로젝트", "인원"], [["<b>A</b>", 3], ["외 2건", 5]], num=(1,), strong=(1,), total_last=True)
        self.assertIn("&lt;b&gt;A&lt;/b&gt;", h)                       # 값은 escape
        self.assertIn('<tr class="tot">', h)
        self.assertIn('<td class="n s">3</td>', h)

    def test_gantt_marks_bars_beyond_window_and_has_tooltips(self):
        C = self.C
        start = C.rc.to_month(2025, 12)
        h = C.gantt([{"name": "긴 프로젝트", "start": start + 3, "end": start + 75, "color": C.BLUE, "note": "진행"}], start, 54, start + 12)
        self.assertIn('class="gb more"', h)
        self.assertIn(f"~{C.short_month(start + 75)}", h)          # 막대 끝은 짧은 월(~32.03, 2026-12-14 디자인 점검)
        self.assertIn('title="긴 프로젝트 · ', h)                       # 행에 마우스를 올리면 이름·기간
        self.assertIn(f"background:{C.REF}", C.CSS)                    # 기준월 선은 경고색이 아닌 중립색

    def test_overview_reflows_by_width(self):
        self.assertIn("@container (max-width: 1100px)", self.C.CSS)   # 좁으면 주요 현황을 아래 전체 폭으로
        self.assertIn("min-width: min(100%, 320px)", self.C.CSS)      # 패널 열 최소 폭 → 좁으면 줄바꿈

    def test_verdict_styles_cover_verdicts(self):
        for v in ("경력 채용 검토", "내부 재배치", "자체 충원"):
            self.assertIn(v, self.C.VERDICT_CSS)
        self.assertIn("color:#B42318", self.C.red_if_negative(-3))
        self.assertEqual(self.C.red_if_negative(2), "")

    def test_legend_has_swatches(self):
        lg = self.C.legend([(self.C.BLUE, "진행"), (self.C.TEAL, "예정")], line=(self.C.RED, "기준월"))
        self.assertIn(f"background:{self.C.TEAL}", lg)
        self.assertIn("기준월", lg)


class TableAlignment(unittest.TestCase):
    """표 정렬(2026-12-10 사용자 요청 "가운데 정렬 우선"): 짧은 값은 가운데, 길이가 제각각인 이름 칸만 왼쪽."""
    LEFT = {"프로젝트", "현재 프로젝트"}

    def test_dataframes_center_except_name_columns(self):
        """st.dataframe은 행 클릭이 있는 프로젝트 목록·인력 목록에만 남았고, 칸 값은 이름 칸 말고 가운데."""
        for name, n_df in (("page_find.py", 0), ("page_projects.py", 1), ("page_people.py", 1), ("page_supply.py", 0)):
            at = page(name).run()
            self.assertEqual(len(at.dataframe), n_df, name)
            for df in at.dataframe:
                cfg = json.loads(df.proto.columns)
                for col in df.value.columns:
                    with self.subTest(page=name, col=col):
                        c = cfg.get(col, {})
                        if c.get("type_config", {}).get("type") == "progress":   # 진행 막대 칸은 막대가 칸을 채워 정렬 설정이 없다
                            continue
                        self.assertEqual(c.get("alignment"), "left" if col in self.LEFT else "center")

    def test_html_tables_center_except_name(self):
        import sys
        sys.path.insert(0, str(ROOT))
        from ui import cand_table as CT
        from ui import common as C
        h = C.mini_table(["프로젝트", "인원", "필요 시점"], [["A 프로젝트", 3, "2027-01"]], num=(1,))
        self.assertIn('<th class="l">프로젝트</th>', h)
        self.assertIn('<td class="n">3</td>', h)
        self.assertIn("<td>2027-01</td>", h)
        self.assertIn("text-align:center", C.CSS.split(".mt th")[1].split("}")[0])      # 머리글도 가운데
        self.assertIn("text-align:center", C.CSS.split(".mt td")[1].split("}")[0])
        # 막대·배지·글자색·머리글 도움말(공종별 소요 인원·수급 직무표에서 st.dataframe 대신 쓰는 기능)
        h2 = C.mini_table(["직무", "과부족", "충원율", "판정"], [["공사-배관", -26, 67.0, "경력 채용 검토"]], left=(),
                          styles={1: C.red_if_negative}, bars=(2,), pills={3: lambda v: C.VERDICT_CSS.get(v, "")},
                          titles={2: "충원율 = (확정 + 선택) ÷ 계획"}, big=True)
        self.assertIn('class="mt big"', h2)
        self.assertIn('style="color:#B42318;font-weight:600">-26</td>', h2)
        self.assertIn('<i style="width:67%"></i>', h2)
        self.assertIn('<span class="pl" style="background-color:#FDECEA', h2)
        self.assertIn('title="충원율 = (확정 + 선택) ÷ 계획"', h2)
        self.assertIn("text-align:center", CT._CSS.split(".ct tbody td")[1].split("}")[0])
        self.assertIn("proj: 'proj l'", CT._JS)


class SidebarAndCandidateTable(unittest.TestCase):
    """2026-12-10 사용자 요청: 메뉴(사이드바) 숨기기, 로고를 양옆 여백 없이 크게, 후보 표 오른쪽 끝 칸까지 한 화면."""

    def test_logo_image_is_trimmed_to_text(self):
        import re
        svg = (ROOT / "ui" / "logo.svg").read_text(encoding="utf-8")
        vb_w = float(re.search(r'viewBox="0 0 ([\d.]+) ', svg).group(1))
        self.assertLessEqual(vb_w, 235)                 # 예전 250: 글자 뒤가 비어 작게 보였다
        self.assertIn('textLength="187"', svg)          # 글꼴이 달라도 그림 밖으로 안 넘침

    def test_collapse_button_always_visible_and_main_widens(self):
        app = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn('[data-testid="stSidebarCollapseButton"] * {visibility:visible !important;}', app)
        self.assertIn('content:"메뉴 숨기기"', app)
        self.assertIn('content:"메뉴 보기"', app)
        self.assertIn('body:has([data-testid="stSidebar"][data-collapsed="true"]) .block-container', app)
        self.assertIn("img {width:100% !important", app)  # 로고는 머리 폭에 맞춤(예전: 250px 고정이라 접기 버튼을 덮음)

    def test_candidate_project_column_takes_remaining_width(self):
        import sys
        sys.path.insert(0, str(ROOT))
        from ui import cand_table as CT
        # 표 폭의 20%까지만(메뉴를 숨겨 넓어져도 이 칸만 넓어지지 않게), 좁으면 96px까지 줄어듦
        # (2026-12-14 첫 칸에 이름이 붙어 120 → 96px: 1366px 추천 표 오른쪽 끝까지 한 화면)
        self.assertIn(".ct td.proj { width:20%; max-width:0; min-width:70px;", CT._CSS)   # 2026-12-14 선정 배지 칸을 넣으며 96 → 70px
        self.assertIn(".score { display:flex; align-items:center; gap:6px; min-width:60px; }", CT._CSS)


class ThemeFont(unittest.TestCase):
    """글꼴 설정(2026-12-10): 예전 값 'Pretendard Variable:CDN주소, Malgun Gothic, sans-serif'는 Streamlit이 쉼표 뒤까지
    주소로 읽어 글꼴을 못 받았다 → 숫자·영문은 Source Sans, 한글은 윈도 글꼴로 섞여 크기가 달라 보였다.
    지금은 앱 폴더의 글꼴 파일을 [[theme.fontFaces]]로 연결한다."""

    @classmethod
    def setUpClass(cls):
        import tomllib
        cls.cfg = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))

    def test_font_has_no_url_in_family_list(self):
        font = self.cfg["theme"]["font"]
        self.assertNotIn("http", font)
        self.assertEqual(font.split(",")[0].strip(), "Pretendard Variable")

    def test_font_file_is_bundled_and_served(self):
        self.assertTrue(self.cfg["server"]["enableStaticServing"])
        faces = [f for f in self.cfg["theme"]["fontFaces"] if f["family"] == "Pretendard Variable"]
        self.assertEqual(len(faces), 1)
        url = faces[0]["url"]
        self.assertTrue(url.startswith("app/static/"), url)
        f = ROOT / "static" / url.removeprefix("app/static/")
        self.assertTrue(f.is_file(), f)
        self.assertEqual(f.read_bytes()[:4], b"wOF2")
        self.assertTrue((f.parent / "Pretendard-LICENSE.txt").is_file())   # SIL OFL: 글꼴과 라이선스를 함께 둔다


class DesignCheck1214(unittest.TestCase):
    """2026-12-14 디자인 점검(design-critique·accessibility-review·Streamlit 공식 스킬) 반영. 지금 디자인은 유지하고 고친 것만."""

    def test_streamlit_version_pinned(self):
        """화면 CSS가 Streamlit 내부 구조에 맞춰져 있어 버전을 고정한다(다른 PC에서 새 버전이 깔리면 화면이 깨질 수 있음)."""
        import streamlit
        req = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn(f"streamlit=={streamlit.__version__}", req)

    def test_hero_badge_does_not_cover_title(self):
        """경고 배지가 있는 핵심 숫자 카드는 'flagged'(제목을 배지 줄 아래에서 시작). 1366px 장기 인력에서 배지가 제목을 가렸다."""
        import sys
        sys.path.insert(0, str(ROOT))
        from ui import common as C
        self.assertIn('class="hero flagged"', C.hero("휴식 없이 다음 배정", 51, "명", flag="순환 검토"))
        self.assertIn('class="hero"', C.hero("가동률", 97.1, "%"))
        self.assertIn(".hero.flagged > div:first-child {padding-top:24px;}", C.CSS)

    def test_short_month_is_one_format(self):
        """좁은 자리의 짧은 월 표기는 '27.01' 하나(축마다 27-01·25-12·26.12가 섞여 있었다)."""
        import sys
        sys.path.insert(0, str(ROOT))
        from ui import common as C
        self.assertEqual(C.short_month(2027 * 12), "27.01")
        self.assertIn('format="%y.%m"', (ROOT / "ui" / "scurve.py").read_text(encoding="utf-8"))

    def test_recommend_jump_to_candidates(self):
        """추천 화면 머리에 '후보 선택으로 이동' 칩, 후보 선택 패널 제목에 그 앵커. 검색 화면에는 칩이 없다."""
        at = page("page_find.py").run()
        md = " ".join(m.value for m in at.markdown)
        self.assertIn('href="#pick-cand"', md)
        self.assertIn('<div class="pt" id="pick-cand">후보 선택', md)
        self.assertNotIn('href="#pick-cand"', " ".join(m.value for m in search_page().markdown))

    def test_recommend_booked_requested_selected_parts(self):
        """추천 화면 개요 확정·요청·배치 예정: 점으로 이은 글자가 아니라 옅은 음영 값 3개(2026-12-14 사용자 요청), 이름이 값 바로 위
        같은 열(같은 날 '글자와 음영 정렬이 맞지 않음' 지적). 개요의 핵심직책은 삭제(공종별 소요 인원 표에 있음)."""
        import re
        at = page("page_find.py").run()
        md = next((m.value for m in at.markdown if 'class="segg"' in m.value), "")
        seg = re.search(r'<span class="segg"[^>]*>(.*?)</span></b>', md).group(1)
        self.assertEqual(re.findall(r'<span class="sl">([^<]+)</span>', seg), ["확정", "요청", "배치 예정"])
        self.assertEqual(len(re.findall(r"<i>[\d,]+<em>명</em></i>", seg)), 3)
        self.assertNotIn("<span>핵심직책</span>", md)
        self.assertNotRegex(md, r"\d+ · \d+ · \d+명")

    def test_recommend_overview_rows(self):
        """추천 개요 배치(2026-12-14 사용자 요청): '계획 인원 · 미충원 · 공종' 한 줄(두 배치 모두 1/3씩),
        '계획 M/M · 확보 M/M' 한 줄(좁은 배치 반씩, 넓은 배치는 확정·요청·배치 예정과 셋으로). 줄마다 12칸이 꼭 찬다."""
        import re
        at = page("page_find.py").run()
        md = next(m.value for m in at.markdown if 'class="kvw"' in m.value and "확보 M/M" in m.value)
        cells = re.findall(r'<div class="n(\d+) w(\d+)">(?:<span>([^<]*)</span>)?', md)
        names = [c[2] or "확정·요청·배치 예정" for c in cells]
        self.assertEqual(names[-6:], ["계획 인원", "미충원", "공종", "확정·요청·배치 예정", "계획 M/M", "확보 M/M"])
        spans = {nm: (int(n), int(w)) for (n, w, _), nm in zip(cells, names)}
        for nm in ("계획 인원", "미충원", "공종"):
            self.assertEqual(spans[nm], (4, 4))
        self.assertEqual(spans["계획 M/M"], (6, 4))
        self.assertEqual(spans["확보 M/M"], (6, 4))
        self.assertEqual(spans["확정·요청·배치 예정"], (12, 4))
        for k in (0, 1):   # 좁은·넓은 배치 모두 줄 단위로 12칸을 채운다(빈자리 없음)
            acc = 0
            for c in cells:
                acc += int(c[k])
                self.assertLessEqual(acc, 12)
                acc %= 12
            self.assertEqual(acc, 0)

    def test_search_default_is_most_common_combo(self):
        """경험 조건 검색 첫 값 = 네 조건 조합 중 경험 인원이 가장 많은 조합(2026-12-14 사용자 요청)."""
        import sys
        sys.path.insert(0, str(ROOT))
        from ui.common import AS_OF, load_ops, ov
        data, _ = load_ops()
        a = data.assignments[data.assignments["start_month"] <= AS_OF]
        cnt = a.groupby(["product", "client", "region", "job"])["person_id"].nunique()
        at = search_page()
        got = tuple(next(s_.value for s_ in at.selectbox if s_.label == lab)
                    for lab in ("상품(분야)", "발주처", "지역", "공종(직무)"))
        self.assertEqual(cnt[got], cnt.max())
        self.assertEqual(got, ("오일·가스", "Al Dhafra Energy", "UAE", "사업"))
        self.assertEqual(len(ov.search_experience(data, AS_OF, *got)), cnt.max())      # 100% 일치 결과 인원과 같은 기준

    def test_detail_subtitles_widths_and_parts_1214(self):
        """2026-12-14 사용자 요청 묶음: 상세의 작은 제목은 표와 한 마크다운(위 띄움·아래 붙임), 소요(미충원) 포지션 삭제,
        직군별 현재 투입은 음영 조각, 숫자 칸 같은 폭(6개월 내 종료·직무별 장기·핵심직책 공석)."""
        import re
        at = page("page_projects.py").run()
        md = " ".join(m.value for m in at.markdown)
        self.assertIn('<div class="subt">현재 핵심직책 수행자</div><div class="mtw">', md)
        self.assertNotIn("소요(미충원) 포지션", md + " ".join(c.value for c in at.caption))
        seg = re.search(r'<b class="kseg"[^>]*>(.*?)</b>', md).group(1)
        self.assertEqual(re.findall(r'<span class="sl">([^<]+)</span>', seg), ["설계", "공사", "사업"])
        self.assertEqual(len(re.findall(r"<i>\d+<em>명</em></i>", seg)), 3)

        def cols(md_, head):
            t = next(x for x in md_.split('<div class="mtw">')[1:] if f">{head}</th>" in x)
            return re.findall(r'<col(?: style="width:([\d.]+)%")?>', t.split("<thead>")[0])

        at = page("page_people.py").run()
        md = " ".join(m.value for m in at.markdown)
        self.assertIn('<div class="subt">투입 이력(최근 6건, 예정 포함)</div><div class="mtw">', md)
        self.assertEqual(cols(md, "후속 배정"), ["", "15.0", "15.0", "15.0", "15.0"])
        md = " ".join(m.value for m in page("page_long.py").run().markdown)
        self.assertEqual(cols(md, "교대 여력"), [""] + ["14.0"] * 6)
        md = " ".join(m.value for m in page("page_supply.py").run().markdown)
        self.assertEqual(cols(md, "이력 보유자"), [""] + ["14.0"] * 5)

    def test_layout_fixes_1214b(self):
        """2026-12-14 사용자 요청 둘째 묶음: 공종별 표 칸 폭 3단계(넓으면 핵심직책을 줄이고 왼쪽을 넓힘), 목록 표는 옆 상세 높이를 따름,
        선택 현황 카드 아래 간격, '종료 프로젝트 성과' 제목에서 '(1부 분석)' 삭제."""
        import re
        import sys
        sys.path.insert(0, str(ROOT))
        from ui import common as C
        self.assertTrue(all(abs(sum(w) - 100) < 1e-6 for w in C.JRT_W.values()))
        self.assertLess(C.JRT_W[650][-1], C.JRT_W[0][-1])
        self.assertLess(C.JRT_W[800][-1], C.JRT_W[650][-1])
        for i in range(9):                                     # 핵심직책 말고는 넓어지기만 한다
            self.assertGreaterEqual(C.JRT_W[650][i], C.JRT_W[0][i])
            self.assertGreaterEqual(C.JRT_W[800][i], C.JRT_W[650][i])
        md = next(m.value for m in page("page_find.py").run().markdown if 'class="mt big stab jrt"' in m.value)
        self.assertTrue(md.startswith('<div class="jrtw">'))
        self.assertEqual(re.findall(r'<th class="c(\d+)"', md), [str(i) for i in range(10)])
        self.assertNotIn('<th style="width', md)
        self.assertIn("@container (min-width: 650px)", C.CSS)
        self.assertIn(".st-key-panel_status .tiles {padding-bottom:12px;}", C.CSS)
        self.assertIn(".st-key-panel_table, .st-key-panel_list {contain:size; min-height:520px;}", C.CSS)
        for f in ("page_projects.py", "page_people.py"):
            src = (ROOT / "ui" / f).read_text(encoding="utf-8")
            self.assertRegex(src, r'st\.dataframe\([^\n]*height="stretch"', f)
        at = page("page_projects.py").run()
        self.assertEqual([e.value for e in at.exception], [])
        md = " ".join(m.value for m in at.markdown)
        self.assertIn(">종료 프로젝트 성과<", md)
        self.assertNotIn("(1부 분석)", md)

    def test_no_blue_info_boxes_for_empty_states(self):
        """빈 결과·처음 안내는 회색 안내 줄(C.empty = st.caption). 파란 st.info 상자는 쓰지 않는다."""
        for f in (ROOT / "ui").glob("page_*.py"):
            self.assertNotIn("st.info(", f.read_text(encoding="utf-8"), f.name)
        at = page("page_supply.py").run()
        self.assertEqual(len(at.info), 0)
        self.assertTrue(any("아직 담은 요청이 없습니다" in c.value for c in at.caption))

    def test_long_room_colors_follow_supply_verdict(self):
        """장기 인력 '교대 여력' 색 = 수급 화면 판정 기준(부족 12↑ 빨강 · 5~11 주황 · 미만 회색 · 여유 초록), 다른 숫자는 빨강 아님."""
        import re
        at = page("page_long.py").run()
        t = next(m.value for m in at.markdown if "휴식 없이 다음 배정</th>" in m.value)
        rows = re.findall(r"<tr>(.*?)</tr>", t, flags=re.S)[1:]
        red = [r for r in rows if "#B42318" in r]
        for r in red:                                        # 빨강은 교대 여력 '부족 12' 이상에만
            n = int(re.search(r"부족 (\d+)", r).group(1))
            self.assertGreaterEqual(n, 12)
        self.assertLess(len(red), len(rows) / 2)             # 예전: 12행 중 11행 빨강

    def test_lists_and_charts_have_alt(self):
        """화면 읽기 프로그램용 설명: 목록 표 2개·S-curve 2개에 alt."""
        for f, n in (("page_projects.py", 1), ("page_people.py", 1), ("page_find.py", 2)):
            src = (ROOT / "ui" / f).read_text(encoding="utf-8")
            self.assertGreaterEqual(src.count("alt="), n, f)

    def test_sidebar_small_text_contrast_and_min_sizes(self):
        """메뉴 구역 제목·아래 설명 글자 대비 4.5:1 넘게(#6F86AB 4.50 → #8299BC 5.73), 수급표·간트 글자 12px(.75rem) 이상."""
        app = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertNotIn("#6F86AB", app)
        self.assertIn("#8299BC", app)
        import sys
        sys.path.insert(0, str(ROOT))
        from ui import common as C
        self.assertNotIn("font-size:.64rem", C.CSS)
        g = C.gantt([{"name": "A", "start": 2026 * 12, "end": 2032 * 12, "color": C.TEAL}], 2026 * 12, 24, 2026 * 12 + 11)
        self.assertIn("font-size:.75rem", g)
        self.assertNotIn(".64rem", g)


if __name__ == "__main__":
    unittest.main()
