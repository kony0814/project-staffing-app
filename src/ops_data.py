"""2부 운영용 가상데이터(기준월 2026-12) 생성.

1부 분석 데이터(data/)는 건드리지 않고, 그 이력을 바탕으로 data_ops/ 에 새로 만든다.
 - 라벨을 1:1로 바꾼다(상품·지역·발주처). 구조는 그대로라 1부 결과와 대응된다.
 - 2026년 착수 신규 진행 프로젝트 10건을 더한다(1부 이력은 2025년 착수까지). 진행 프로젝트가 1부 이력의 연말 진행 건수(33~38건)와
   비슷한 38건이 된다(2026-12-10 사용자 요청: "프로젝트는 연 30~40개 진행").
 - 2026-12 현재 유휴 인력 대부분을 진행 프로젝트에 배정해 가동률을 97%대로 맞춘다.
 - 6개월 내 종료 인력 중 일부에 예정 프로젝트 후속 배정을 넣고, 나머지는 '후속 미배정 Demob 예정'으로 둔다.
 - 예정 프로젝트 8건(2027년 착수, 2026년 종료 프로젝트 8건과 같은 수)과 직무별 소요(미충원) 포지션 표를 만든다.
   6건은 6개월 안(2027-01~06), 2건은 2027 하반기 착수라 6개월 수급 비교에는 들어가지 않는다.
 - 총괄 직책(공사팀장=공사 총괄, EM=설계 총괄)은 공종이 없다: 이력·공석·현재 수행자의 직무를 총괄로 둔다.
프로젝트명·발주처·인력·투입·일정·규모는 모두 가상이다(2026-12-10 사용자 결정: 실명을 쓰지 않고 그럴듯한 가상 이름으로 통일).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

import staffing_rule as sr
from ops_views import DOMESTIC_REGIONS, OVERSEAS_REGIONS

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data"
OUT = ROOT / "data_ops"
SEED = 20261208
CUR = 2026 * 12 + 11            # 2026-12
HORIZON = 6                     # 소요·가용 비교 기간(개월)

# ---------------------------------------------------------------- 라벨 치환(1:1)
PRODUCT_MAP = {"가스·LNG": "오일·가스", "발전": "발전", "석유화학": "석유화학",
               "정유": "정유", "산업설비": "산업설비", "인프라": "ECO·수처리"}
# 발전은 종료 프로젝트에만 둔다(현재 신규 수행 없음). 진행·예정 프로젝트의 발전 라벨은 청정에너지로 바꾼다.
ACTIVE_PRODUCT_OVERRIDE = {"발전": "청정에너지"}

# 직책(직군별). 핵심직책은 이력의 key_role과 같다.
ROLES = {"사업": ["PM", "공무팀장", "FCE"], "공사": ["공사팀장", "SI", "SV"], "설계": ["EM", "LE", "AE"]}
KEY_ROLES = ["PM", "공무팀장", "공사팀장", "EM"]
KEY_ROLE_GROUP = {"PM": "사업", "공무팀장": "사업", "공사팀장": "공사", "EM": "설계"}
# 프로젝트 인력 구성 기준: 핵심직책(PM·공무팀장·공사팀장·EM)은 프로젝트당 각 1명, SI·LE는 프로젝트의 공종(직무)마다 1명.
# 핵심직책이 아닌 인원 중 같은 프로젝트·공종에서 경력(입사 후 연수 + 입사 전 경력)이 가장 높은 1명이 SI(공사)·LE(설계), 나머지는 SV·AE.
SENIOR_ROLE = {"공사": ("SI", "SV"), "설계": ("LE", "AE")}
# 총괄 직책: 공사팀장(공사 총괄)·EM(설계 총괄)은 프로젝트당 1명이고 공종이 없다(2026-12-09 사용자 확정: "공사팀장은 공사 총괄로 공종 구분이
# 필요없다", EM도 같음). 이 직책의 투입 이력·예정 공석의 직무, 그리고 현재 이 직책을 맡은 사람의 직무를 공종 대신 아래 이름으로 둔다.
# PM·공무팀장은 원래 직무가 '사업'(공종 없음)이라 그대로다.
LEAD_JOB = {"공사팀장": "공사 총괄", "EM": "설계 총괄"}


def group_of_job(job: str) -> str:
    """직무 → 직군. '사업' / '공사-배관'·'공사 총괄' → 공사 / '설계-공정'·'설계 총괄' → 설계."""
    return "사업" if job == "사업" else job.replace(" ", "-").split("-")[0]
# 예외: 공종의 SV가 10명 이상이면 SI를 2명까지 둘 수 있다. 설계의 공정·기계·건축 공종은 일부 프로젝트(비핵심 인원 6명 이상)에 LE를 2명 둘 수 있다.
SI_SECOND_AT_SV = 10
LE_DOUBLE_JOBS = ("설계-공정", "설계-기계", "설계-건축")
LE_DOUBLE_AT = 6


def senior_count(group: str, job: str, n_non_key: int) -> int:
    """공종(project×job)의 핵심직책 외 인원 수로 SI·LE 인원을 정한다."""
    if n_non_key <= 0:
        return 0
    if group == "공사":
        return 2 if (n_non_key - 1) >= SI_SECOND_AT_SV else 1
    if group == "설계":
        return 2 if (job in LE_DOUBLE_JOBS and n_non_key >= LE_DOUBLE_AT) else 1
    return 0


# ---------------------------------------------------------------- 지역(2026-12-10 사용자 요청)
# 국내는 권역(경인·충청·경남·전남·강원), 해외는 국가. 1부 라벨을 1:1로 바꾼다(1부 결과와 대응).
# 순서·구분은 ops_views.REGION_ORDER(국내 → 해외). 2026·2027년 착수 프로젝트는 1부에 없는 국가(태국·인도네시아·인도·중국·미국·캐나다·멕시코)에도 둔다.
REGION_MAP = {"수도권": "경인", "충청권": "충청", "영남권": "경남", "호남권": "전남", "강원·제주": "강원",
              "사우디": "사우디", "UAE": "UAE", "카타르": "오만", "베트남": "베트남", "인도네시아": "말레이시아"}

# ---------------------------------------------------------------- 발주처(2026-12-10 사용자 요청: 민간01·공공01 같은 코드 대신 특성 있는 이름)
# 모두 가상 이름이다. 1부 코드와 1:1(한 코드 = 한 발주처)이라 발주처 일치 판정은 1부와 같다. 이름은 그 발주처의 주력 상품에 맞췄다.
CLIENT_MAP = {
    # 공공: 에너지·가스·개발공사(발전·가스·산업단지·수처리를 함께 발주)
    "공공01": "해람에너지공사", "공공02": "누리가스공사", "공공03": "한결개발공사", "공공04": "미르에너지공사",
    "공공05": "청람에너지공사", "공공06": "다온개발공사", "공공07": "가람에너지공사", "공공08": "도담개발공사",
    # 민간: 정유·석유화학·산업설비(1부에서 한 발주처가 여러 상품을 발주하므로 상품을 좁히는 이름은 주력 상품이 뚜렷할 때만)
    "민간01": "세운에너지", "민간02": "해솔케미칼", "민간03": "다솜석유화학", "민간04": "태림산업",
    "민간05": "온빛에너지", "민간06": "서진에너지", "민간07": "백운에너지", "민간08": "가온화학",
    "민간09": "한서오일", "민간10": "은하케미칼", "민간11": "청솔에너지", "민간12": "보람석유화학",
    "민간13": "청하산업", "민간14": "라온케미칼", "민간15": "금빛화학", "민간16": "아름석유화학",
    # 해외(지역은 REGION_MAP을 따른다: 해외01·06 사우디, 02 UAE, 03 오만, 04 베트남, 05 말레이시아)
    "해외01": "Najd Energy", "해외02": "Al Dhafra Energy", "해외03": "Al Wusta Petrochemicals",
    "해외04": "Mekong Petrochemical", "해외05": "Selat Energy", "해외06": "Al-Hasa Petroleum",
}

# ---------------------------------------------------------------- 프로젝트명(2026-12-10 사용자 요청: 있을 것 같은 이름, '(가상)' 표기 없음)
# 1부 프로젝트는 '현장(지역별) + 시설(상품별)'로 만든다. 국내는 한글, 해외는 영문. 같은 현장·상품이 다시 나오면 다음 시설,
# 시설을 다 쓰면 '2단계'·'Phase 2'를 붙인다. 현장은 발주처·상품으로 정해(같은 발주처는 같은 현장에서 이어 수주) 실행마다 같다.
SITES = {
    "경인": ["인천", "평택", "화성", "시흥"], "충청": ["대산", "당진", "서산", "아산"],
    "경남": ["울산", "온산", "창원", "거제"], "전남": ["여수", "광양", "율촌", "영암"], "강원": ["삼척", "동해", "강릉"],
    "사우디": ["Jubail", "Abqaiq", "Yanbu", "Jazan", "Dammam"], "UAE": ["Ruwais", "Habshan", "Fujairah"],
    "오만": ["Duqm", "Sohar", "Sur"], "베트남": ["Nghi Son", "Long Son", "Vung Tau"],
    "말레이시아": ["Pengerang", "Kerteh", "Bintulu"],
}
FAC_KR = {
    "석유화학": ["NCC 증설", "PDH 공장 신설", "PP 공장 증설", "아로마틱 설비 신설", "PO 공장 신설", "EO/EG 공장 증설", "SM 공장 개선"],
    "정유": ["고도화설비 신설", "RFCC 개선", "수첨분해 설비 증설", "탈황설비 신설", "상압증류 설비 개선", "저유황유 생산설비"],
    "오일·가스": ["LNG 저장탱크 증설", "LNG 기지 신설", "BOG 재액화 설비", "가스 공급설비 확충"],
    "발전": ["복합화력 신설", "열병합발전 증설", "LNG 발전소 신설", "바이오매스 발전소", "발전소 성능개선"],
    "청정에너지": ["연료전지 발전소", "청정수소 생산설비", "청정암모니아 설비", "바이오연료 공장", "탄소포집 설비"],
    "산업설비": ["이차전지 소재 공장", "양극재 공장 증설", "반도체 유틸리티 설비", "바이오 의약품 공장", "전구체 공장 신설"],
    "ECO·수처리": ["하수처리장 고도화", "산업용수 재이용 시설", "폐수처리 설비 증설", "정수장 현대화", "해수담수화 시설"],
}
FAC_EN = {   # 프로젝트 목록 칸(약 26자)에 다 보이도록 현장 + 시설을 25자 이내로
    "석유화학": ["Petrochem Plant", "Olefins Plant", "Polymers Plant", "Aromatics Plant", "PDH-PP Plant", "Methanol Plant"],
    "정유": ["Refinery Revamp", "Clean Fuels", "Residue Upgrade", "New Refinery", "Hydrocracker"],
    "오일·가스": ["Gas Plant", "Gas Expansion", "NGL Recovery", "Crude Facility", "Gas Compression"],
    "발전": ["Power Plant", "Cogeneration", "IPP Project"],
    "청정에너지": ["Blue Ammonia", "Green Hydrogen", "Biofuels Plant"],
    "산업설비": ["Cathode Plant", "Utilities Plant", "Biopharma Plant"],
    "ECO·수처리": ["Desalination", "Sewage Plant", "Water Reuse"],
}

# 2026년 착수 신규 진행 프로젝트 10건(1부 이력 없음). 핵심직책은 착수 때부터, 나머지 인력은 기준월 전후로 투입된 것으로 만든다.
# P175는 예전 '3.6조 해외 화공플랜트'의 도급액·기간을 그대로 쓴 가상 프로젝트다(공사 착수 2027-06에 공사 인력 증원 = 후속 배정).
NEW_ONGOING = [
    dict(project_id="P175", name="Jubail Chemical Complex", product="석유화학", client=CLIENT_MAP["해외01"],
         client_type="해외", region="사우디", start=(2026, 3), months=73, contract_eok=36376),
    dict(project_id="P176", name="울산 잔사유 고도화설비", product="정유", client=CLIENT_MAP["민간01"],
         client_type="민간", region="경남", start=(2026, 1), months=40, contract_eok=9800),
    dict(project_id="P177", name="여수 POE 공장 신설", product="석유화학", client=CLIENT_MAP["민간02"],
         client_type="민간", region="전남", start=(2026, 2), months=36, contract_eok=6200),
    dict(project_id="P178", name="Habshan Gas Expansion", product="오일·가스", client=CLIENT_MAP["해외02"],
         client_type="해외", region="UAE", start=(2026, 4), months=42, contract_eok=11500),
    dict(project_id="P179", name="Huizhou Cathode Plant", product="산업설비", client="Lingnan New Materials",
         client_type="해외", region="중국", start=(2026, 5), months=30, contract_eok=2600),
    dict(project_id="P180", name="Map Ta Phut Olefins Plant", product="석유화학", client="Chao Phraya Chemicals",
         client_type="해외", region="태국", start=(2026, 6), months=44, contract_eok=8700),
    dict(project_id="P181", name="당진 청정수소 생산기지", product="청정에너지", client=CLIENT_MAP["공공01"],
         client_type="공공", region="충청", start=(2026, 7), months=36, contract_eok=3300),
    dict(project_id="P182", name="Paradip Refinery Revamp", product="정유", client="Deccan Refining",
         client_type="해외", region="인도", start=(2026, 8), months=40, contract_eok=7600),
    dict(project_id="P183", name="Texas Ethane Cracker", product="석유화학", client="Bayou Chemical Partners",
         client_type="해외", region="미국", start=(2026, 10), months=48, contract_eok=14200),
    dict(project_id="P184", name="시흥 산업용수 재이용 시설", product="ECO·수처리", client=CLIENT_MAP["민간13"],
         client_type="민간", region="경인", start=(2026, 11), months=30, contract_eok=1500),
]

# 예정 프로젝트 8건(2027년 착수). 도급액이 없는 것(rel = 상대 크기)은 build()에서 인력 규칙(staffing_rule)과 맞도록 정한다
# (6개월 안 착수 예정 프로젝트의 계획 인원 합 = 후속 배정 + 요청 인원). 2027 하반기 착수 2건은 도급액을 정해 두고 계획 인원을 모두 요청으로 둔다.
PLANNED = [
    dict(project_id="P185", name="오창 전자부품 신공장", product="산업설비", client=CLIENT_MAP["민간04"],
         client_type="민간", region="충청", start=(2027, 1), months=12, contract_eok=7103),
    dict(project_id="P186", name="Yanbu Ammonia-Urea Plant", product="석유화학", client=CLIENT_MAP["해외06"],
         client_type="해외", region="사우디", start=(2027, 1), months=42, contract_eok=np.nan, rel=1.00),
    dict(project_id="P187", name="Dammam Gas Compression", product="오일·가스", client=CLIENT_MAP["해외01"],
         client_type="해외", region="사우디", start=(2027, 3), months=40, contract_eok=np.nan, rel=0.85),
    dict(project_id="P188", name="Bintulu Green Hydrogen", product="청정에너지", client=CLIENT_MAP["해외05"],
         client_type="해외", region="말레이시아", start=(2027, 4), months=36, contract_eok=np.nan, rel=0.55),
    dict(project_id="P189", name="Cilegon Polyolefins Plant", product="석유화학", client="Java Olefins",
         client_type="해외", region="인도네시아", start=(2027, 5), months=38, contract_eok=np.nan, rel=0.60),
    dict(project_id="P190", name="인천 하수처리장 고도화", product="ECO·수처리", client=CLIENT_MAP["공공08"],
         client_type="공공", region="경인", start=(2027, 6), months=30, contract_eok=np.nan, rel=0.25),
    dict(project_id="P191", name="Altamira Refinery Upgrade", product="정유", client="Energía del Golfo",
         client_type="해외", region="멕시코", start=(2027, 8), months=42, contract_eok=9500),
    dict(project_id="P192", name="Alberta Blue Ammonia", product="청정에너지", client="Northern Prairie Energy",
         client_type="해외", region="캐나다", start=(2027, 10), months=40, contract_eok=8000),
]

# 직무별 즉시 가용 인원(합 50). 인력난 상황을 반영해 전 직무가 한 자리 수다.
IDLE_TARGET = {"사업": 3, "설계-건축": 3, "설계-공정": 3, "설계-구조": 3, "설계-기계": 3, "설계-배관": 1, "설계-설비": 3,
               "설계-전기": 1, "설계-제어": 3, "설계-토목": 4, "공사-건축": 3, "공사-기계": 3, "공사-배관": 2,
               "공사-전기": 2, "공사-제어": 6, "공사-토목": 7}
RETURN_TOTAL = 180              # 6개월 내 후속 미배정 반환 예정 인원
# 직무별 6개월 부족 인원(소요 - 가용). 합 129 + 설계 총괄(EM) 1 = 130.
# 2026년 착수 10건에 EM 경험자를 배정하면서 가용 EM(설계 총괄 5명)이 6개월 안 예정 공석(6)보다 1명 적어졌다(2026-12-10).
# 설계 직군 부족 합(32)과 전체 부족(130)이 그대로 되도록 설계-기계를 4 → 3으로 줄였다.
DEFICIT = {"설계-배관": 8, "설계-전기": 6, "설계-기계": 3, "설계-구조": 3, "설계-설비": 3, "설계-제어": 2,
           "설계-토목": 2, "설계-건축": 2, "설계-공정": 2, "공사-배관": 26, "공사-전기": 24, "공사-기계": 16,
           "공사-토목": 12, "공사-건축": 8, "공사-제어": 4, "사업": 8}
PROG_TOTAL = 110                # 진행 프로젝트 미충원(즉시 필요) 합계
PROG_SHARE = {"공사": 0.40, "사업": 0.30, "설계": 0.20}


def lm(ym: tuple[int, int]) -> int:
    return ym[0] * 12 + ym[1] - 1


def in_horizon(p: dict) -> bool:
    """예정 프로젝트가 6개월 수급 비교 기간 안에 착수하는지."""
    return lm(p["start"]) <= CUR + HORIZON


def _h(s: str) -> int:
    """문자열 → 정수(실행마다 같은 값). 파이썬 hash()는 실행마다 달라 쓰지 않는다."""
    return sum((i + 1) * ord(c) for i, c in enumerate(s))


def make_names(df: pd.DataFrame, reserved: set[str]) -> dict:
    """1부 프로젝트 이름: 현장(지역·발주처·상품으로 고정) + 시설(상품별 차례). 착수 순으로 붙이고, 겹치면 단계를 올린다."""
    used, seen, out = set(reserved), {}, {}
    for r in df.sort_values(["start_month", "project_id"]).itertuples():
        dom = r.region in DOMESTIC_REGIONS
        sites = SITES[r.region]
        site = sites[_h(f"{r.client}|{r.product}") % len(sites)]
        facs = (FAC_KR if dom else FAC_EN)[r.product]
        k0 = _h(f"{site}|{r.product}") % len(facs)                  # 현장마다 첫 시설을 달리한다(모두 'NCC 증설'로 시작하지 않게)
        k = seen.get((site, r.product), 0)
        while True:
            base, stage = f"{site} {facs[(k0 + k) % len(facs)]}", k // len(facs) + 1
            name = base if stage == 1 else (f"{base} {stage}단계" if dom else f"{base} Phase {stage}")
            k += 1
            if name not in used:
                break
        seen[(site, r.product)] = k
        used.add(name)
        out[r.project_id] = name
    return out


def largest_remainder(raw: dict, total: int, cap: dict | None = None) -> dict:
    """합이 total인 정수 배분(최대잔여법). cap이 있으면 상한을 지킨다."""
    s = sum(raw.values())
    raw = {k: v * total / s for k, v in raw.items()}          # 합이 total이 되도록 비율을 정규화
    base = {k: int(np.floor(v)) for k, v in raw.items()}
    if cap:
        base = {k: min(v, cap[k]) for k, v in base.items()}
    rem = total - sum(base.values())
    order = sorted(raw, key=lambda k: raw[k] - np.floor(raw[k]), reverse=True)
    while rem > 0:
        moved = False
        for k in order:
            if rem == 0:
                break
            if cap is None or base[k] < cap[k]:
                base[k] += 1
                rem -= 1
                moved = True
        if not moved:
            raise ValueError("배분 불가")
    return base


def integer_transport(rows: dict, cols: dict, weight) -> dict:
    """행 합(rows)과 열 합(cols)을 모두 지키는 정수 배분. 칸 크기는 weight(행, 열)에 비례(반복 비례 맞춤 → 최대 나머지).
    예: 프로젝트별 미충원 인원(행) × 직무별 미충원 인원(열)."""
    R, C = list(rows), list(cols)
    assert sum(rows.values()) == sum(cols.values()), (sum(rows.values()), sum(cols.values()))
    X = np.array([[max(float(weight(r, c)), 1e-9) for c in C] for r in R])
    rt = np.array([rows[r] for r in R], float)
    ct = np.array([cols[c] for c in C], float)
    for _ in range(300):
        rs = X.sum(1)
        X *= (rt / np.where(rs > 0, rs, 1))[:, None]
        cs = X.sum(0)
        X *= (ct / np.where(cs > 0, cs, 1))[None, :]
    Z = np.floor(X + 1e-9).astype(int)
    rr, cr = rt.astype(int) - Z.sum(1), ct.astype(int) - Z.sum(0)
    for idx in np.argsort(-(X - Z), axis=None, kind="stable"):
        i, j = divmod(int(idx), len(C))
        if rr[i] > 0 and cr[j] > 0:
            Z[i, j] += 1
            rr[i] -= 1
            cr[j] -= 1
    for i in range(len(R)):
        for j in range(len(C)):
            while rr[i] > 0 and cr[j] > 0:
                Z[i, j] += 1
                rr[i] -= 1
                cr[j] -= 1
    assert rr.sum() == 0 and cr.sum() == 0, "배분 불가"
    return {(R[i], C[j]): int(Z[i, j]) for i in range(len(R)) for j in range(len(C)) if Z[i, j] > 0}


def resolve_handover_overlaps(asg: pd.DataFrame) -> pd.DataFrame:
    """앞 프로젝트 종료월과 다음 프로젝트 시작월이 같은 인계 달 겹침을 정리한다(앞 배정을 한 달 줄임)."""
    a = asg.sort_values(["person_id", "start_month", "end_month"]).reset_index(drop=True)
    pid = a["person_id"].to_numpy()
    s = a["start_month"].to_numpy().copy()
    e = a["end_month"].to_numpy().copy()
    for i in range(1, len(a)):
        if pid[i] == pid[i - 1] and s[i] <= e[i - 1]:
            e[i - 1] = s[i] - 1
            if e[i - 1] < s[i - 1]:
                raise ValueError(f"겹침 정리 후 길이 0: {pid[i]}")
    a["end_month"] = e
    a["man_months"] = e - s + 1
    return a


def assign_roles(asg: pd.DataFrame, people: pd.DataFrame) -> pd.DataFrame:
    """모든 투입 이력에 직책(role)을 붙인다.

    - 핵심직책(PM·공무팀장·공사팀장·EM)은 이력의 key_role 그대로 쓴다. 종료 프로젝트에는 일부 핵심직책이 없을 수 있다.
    - SI·LE는 프로젝트의 공종(직무)마다 1명(핵심직책이 아닌 인원 중 경력 순), 나머지는 SV·AE. 사업은 핵심직책 외 FCE.
      예외: SV가 10명 이상인 공종은 SI 2명, 설계 공정·기계·건축 공종은 비핵심 인원 6명 이상이면 LE 2명.
    """
    m = asg.merge(people[["person_id", "hire_month", "pre_career_years"]], on="person_id", how="left")
    m["career"] = (m["start_month"] - m["hire_month"]) / 12 + m["pre_career_years"]
    key = m["key_role"].copy().astype(object)
    role = key.copy()
    rest = m[key.isna()].sort_values(["project_id", "job", "career", "person_id"], ascending=[True, True, False, True])
    rest["rk"] = rest.groupby(["project_id", "job"]).cumcount()
    rest["n"] = rest.groupby(["project_id", "job"])["person_id"].transform("size")
    for g_, (up, low) in SENIOR_ROLE.items():
        sel = (rest["group"] == g_).to_numpy()
        r_ = rest.loc[sel]
        n_sr = np.array([senior_count(g_, j, n) for j, n in zip(r_["job"], r_["n"])])
        role.loc[rest.index[sel]] = np.where(r_["rk"].to_numpy() < n_sr, up, low)
    role.loc[rest.index[(rest["group"] == "사업").to_numpy()]] = "FCE"
    out = asg.copy()
    out["role"] = role.to_numpy()
    return out


def build(seed: int = SEED, out: Path = OUT) -> dict:
    rng = np.random.default_rng(seed)
    people = pd.read_csv(SRC / "people.csv")
    proj = pd.read_csv(SRC / "projects.csv")
    asg = resolve_handover_overlaps(pd.read_csv(SRC / "assignments.csv"))
    p1_ids = set(proj["project_id"])

    # ---------------- 라벨 치환(1:1)
    proj["product"] = proj["product"].replace(PRODUCT_MAP)
    assert proj["region"].isin(list(REGION_MAP)).all() and proj["client"].isin(list(CLIENT_MAP)).all()
    proj["region"] = proj["region"].map(REGION_MAP)
    proj["client"] = proj["client"].map(CLIENT_MAP)
    proj["status"] = np.where(proj["end_month"] < CUR, "종료", "진행")
    live = proj["status"] != "종료"
    proj.loc[live, "product"] = proj.loc[live, "product"].replace(ACTIVE_PRODUCT_OVERRIDE)

    # ---------------- 2026년 착수 신규 진행 프로젝트(1부 이력 없음). 인원은 아래 규칙(staffing_rule)으로 정한다.
    nrows = []
    for nw in NEW_ONGOING:
        s_ = lm(nw["start"])
        row = {c: np.nan for c in proj.columns}
        row.update(project_id=nw["project_id"], product=nw["product"], client_type=nw["client_type"], client=nw["client"],
                   region=nw["region"], overseas=nw["client_type"] == "해외", contract_eok=nw["contract_eok"],
                   start_month=s_, months=nw["months"], end_month=s_ + nw["months"] - 1, start_year=nw["start"][0],
                   analysis_sample=False, status="진행", name=nw["name"])
        nrows.append(row)
    proj = pd.concat([proj, pd.DataFrame(nrows).astype(proj.dtypes.to_dict(), errors="ignore")], ignore_index=True)
    reserved = {nw["name"] for nw in NEW_ONGOING} | {p["name"] for p in PLANNED}
    old = proj["project_id"].isin(p1_ids)
    proj.loc[old, "name"] = proj.loc[old, "project_id"].map(make_names(proj[old], reserved))
    new_ids = [nw["project_id"] for nw in NEW_ONGOING]
    nw_info = {nw["project_id"]: (lm(nw["start"]), lm(nw["start"]) + nw["months"] - 1, nw["months"]) for nw in NEW_ONGOING}

    asg = asg.drop(columns=["similar"], errors="ignore").copy()
    asg["rate"] = 1.0

    # ---------------- 현재 상태
    act = asg[(asg["start_month"] <= CUR) & (asg["end_month"] >= CUR)]
    busy_ids = set(act["person_id"])
    idle = people[~people["person_id"].isin(busy_ids)].copy()
    last_end = asg.groupby("person_id")["end_month"].max()
    idle["last_end"] = idle["person_id"].map(last_end)

    # 즉시 가용으로 남길 인원(직무별 목표). 최근 종료자를 우선한다.
    keep_idle: list[str] = []
    for job, n in IDLE_TARGET.items():
        pool = idle[idle["job"] == job].sort_values("last_end", ascending=False, na_position="last")
        assert len(pool) >= n, (job, len(pool), n)
        keep_idle += list(pool["person_id"].iloc[:n])
    to_assign = idle[~idle["person_id"].isin(keep_idle)]

    # ---------------- A0) 신규 진행 프로젝트의 핵심직책: 같은 직책 경험자 우선, 그다음 경력 순. 착수(또는 직전 종료 다음 달)부터 투입
    held = asg.loc[asg["key_role"].notna(), ["person_id", "key_role"]].drop_duplicates()
    cand = to_assign.assign(career=(CUR - to_assign["hire_month"]) / 12 + to_assign["pre_career_years"])
    new_rows, taken = [], []
    for pid_ in new_ids:
        p_s, p_e, _ = nw_info[pid_]
        for role_, grp in KEY_ROLE_GROUP.items():
            c = cand[(cand["group"] == grp) & ~cand["person_id"].isin(taken)].copy()
            c["held"] = c["person_id"].isin(held.loc[held["key_role"] == role_, "person_id"])
            r = c.sort_values(["held", "career", "person_id"], ascending=[False, False, True]).iloc[0]
            taken.append(r["person_id"])
            start = p_s if pd.isna(r["last_end"]) else max(int(r["last_end"]) + 1, p_s)
            start = min(start, CUR)
            end = min(p_e, start + int(rng.integers(36, 61)) - 1)
            new_rows.append(dict(project_id=pid_, person_id=r["person_id"], group=grp, job=r["job"],
                                 start_month=start, end_month=end, man_months=end - start + 1,
                                 tenure_at_start=np.nan, rating=r["rating"], key_role=role_, rate=1.0))
    to_assign = to_assign[~to_assign["person_id"].isin(taken)]

    # ---------------- A) 진행 프로젝트 인력: 규칙(staffing_rule)에 맞춘 현재 필요 인원(2026-12-10 사용자 확정)
    # 현재 필요 인원(현재 투입 + 미충원) = k2 × 규모 계수(도급액·상품·지역) × 단계 투입률(기준월에 투입 중인 직군 비중의 합).
    # k2(2부 기준 인원)는 진행 프로젝트의 현재 필요 인원 합이 '투입 인원(전체 - 가용) + 진행 미충원'이 되게 정한다.
    # 예정 프로젝트의 계획 인원도 같은 k2를 쓴다(진행·예정이 한 규칙).
    on = proj[proj["status"] == "진행"].copy().reset_index(drop=True)
    on["sf"] = [sr.size_factor(r.contract_eok, r.product, bool(r.overseas)) for r in on.itertuples()]
    on["shares"] = [sr.group_shares(a_) for a_ in on["contract_eok"]]
    on["phase"] = [sr.active_share(CUR, int(r.start_month), int(r.months), r.shares) for r in on.itertuples()]
    busy_total = len(people) - sum(IDLE_TARGET.values())
    k2 = (busy_total + PROG_TOTAL) / float((on["sf"] * on["phase"]).sum())
    need = largest_remainder(dict(zip(on["project_id"], k2 * on["sf"] * on["phase"])), busy_total + PROG_TOTAL)
    on["need"] = on["project_id"].map(need)
    on["plan"] = [sr.planned_size(r.contract_eok, r.product, bool(r.overseas), k2) for r in on.itertuples()]
    key_new = pd.DataFrame(new_rows)
    base = (act.groupby("project_id")["person_id"].nunique()
            .add(key_new.groupby("project_id")["person_id"].nunique(), fill_value=0))
    on["base"] = on["project_id"].map(base).fillna(0).astype(int)
    # 진행 미충원(즉시 필요): 12개월 이상 남은 프로젝트에 '아직 못 채운 인원(현재 필요 - 현재 투입)' 비례로 둔다.
    # 착수 직후라 인력을 모으는 중인 2026년 착수 프로젝트에 미충원이 많다(곧 끝나는 프로젝트는 충원하지 않는다).
    long_ = on[on["end_month"] >= CUR + 12]
    room_ = dict(zip(long_["project_id"], (long_["need"] - long_["base"]).clip(lower=0)))
    vac_p = largest_remainder(room_, PROG_TOTAL, cap={p: int(v) for p, v in room_.items()})
    on["vac"] = on["project_id"].map(vac_p).fillna(0).astype(int)
    on["add"] = on["need"] - on["vac"] - on["base"]
    assert (on["add"] >= 0).all(), on.loc[on["add"] < 0, ["project_id", "need", "vac", "base"]]
    assert int(on["add"].sum()) == len(to_assign), (int(on["add"].sum()), len(to_assign))

    # 남는 인력을 프로젝트별 부족분(add)만큼 넣는다. 직군 구성도 규칙에 가깝게: 프로젝트마다 투입 중인 직군의 목표 인원
    # (현재 투입 목표 × 직군 비중)에서 이미 있는 인원을 뺀 '직군 부족분'에 비례해 같은 직군 사람을 먼저 나누고, 남는 사람은 빈자리에 넣는다.
    win = {r.project_id: [g for g in sr.GROUPS
                          if sr.group_window(int(r.start_month), int(r.months), g)[0] <= CUR <= sr.group_window(int(r.start_month), int(r.months), g)[1]]
           for r in on.itertuples()}
    base_g = (pd.concat([act[["project_id", "person_id", "group"]], key_new[["project_id", "person_id", "group"]]])
              .drop_duplicates(["project_id", "person_id"]).groupby(["project_id", "group"]).size().to_dict())
    deficit = {}
    for r in on.itertuples():
        tgt = sr.split_count(int(r.need - r.vac), {g: r.shares[g] for g in win[r.project_id]})
        for g, n in tgt.items():
            d_ = n - base_g.get((r.project_id, g), 0)
            if d_ > 0:
                deficit[(r.project_id, g)] = d_
    cap = dict(zip(on["project_id"], on["add"].astype(int)))
    pend_end = dict(zip(on["project_id"], on["end_month"].astype(int)))
    pstart = dict(zip(on["project_id"], on["start_month"].astype(int)))
    pmonths = dict(zip(on["project_id"], on["months"].astype(int)))
    order = to_assign.iloc[rng.permutation(len(to_assign))]
    pairs, later = [], []
    for r in order.itertuples():
        pids = [p for p in cap if cap[p] > 0 and deficit.get((p, r.group), 0) > 0]
        if not pids:
            later.append(r)
            continue
        w = np.array([deficit[(p, r.group)] for p in pids], float)
        p = pids[int(rng.choice(len(pids), p=w / w.sum()))]
        cap[p] -= 1
        deficit[(p, r.group)] -= 1
        pairs.append((r, p))
    for r in later:
        # 직군 부족분이 없는 사람(대부분 설계): 그 직군이 지금 투입 중인 프로젝트를 먼저(설계 단계를 지난 프로젝트에 설계 인력이 남지 않게)
        pids = [p for p, c in cap.items() if c > 0 and r.group in win[p]] or [p for p, c in cap.items() if c > 0]
        w = np.array([cap[p] for p in pids], float)
        p = pids[int(rng.choice(len(pids), p=w / w.sum()))]
        cap[p] -= 1
        pairs.append((r, p))
    new_set = set(new_ids)
    for r, pid in pairs:
        le = r.last_end
        if pid in new_set:
            # 2026년 착수 프로젝트: 그 직군 투입 시작(설계·사업은 착수, 공사는 20%) 또는 직전 프로젝트 종료 다음 달부터.
            # 설계는 설계 구간(착수~45%)이 끝날 때까지, 사업·공사는 24~40개월.
            ws, we = sr.group_window(pstart[pid], pmonths[pid], r.group)
            start = ws if pd.isna(le) else max(int(le) + 1, ws)
            start = max(min(start, CUR), pstart[pid])
            end = we if r.group == "설계" else start + int(rng.integers(24, 41)) - 1
            end = min(pend_end[pid], max(end, CUR + 1))
        else:
            back = int(rng.integers(0, 6))
            start = CUR - back if pd.isna(le) else max(int(le) + 1, CUR - back)
            start = max(min(start, CUR), pstart[pid])
            end = min(pend_end[pid], start + int(rng.integers(14, 31)) - 1)
        new_rows.append(dict(project_id=pid, person_id=r.person_id, group=r.group, job=r.job,
                             start_month=start, end_month=end, man_months=end - start + 1,
                             tenure_at_start=np.nan, rating=r.rating, key_role=np.nan, rate=1.0))
    asg2 = pd.concat([asg, pd.DataFrame(new_rows)], ignore_index=True)

    # ---------------- C) 6개월 내 종료 인력: 후속 미배정(Demob 예정) / 후속 배정
    act2 = asg2[(asg2["start_month"] <= CUR) & (asg2["end_month"] >= CUR)]
    cur_end = act2.groupby("person_id")["end_month"].max()
    ending = cur_end[cur_end <= CUR + HORIZON]
    jobs = people.set_index("person_id")["job"]
    ending_by_job = ending.index.map(jobs).value_counts().to_dict()
    tot_e = sum(ending_by_job.values())
    ret_alloc = largest_remainder({j: ending_by_job.get(j, 0) * RETURN_TOTAL / tot_e for j in jobs.unique()},
                                  RETURN_TOTAL, cap={j: ending_by_job.get(j, 0) for j in jobs.unique()})
    # 6개월 내 종료되는 현재 총괄 직책(공사팀장·EM) 수행자는 공종 포지션으로 후속 배정하지 않고 후속 미배정(Demob 예정)으로 둔다.
    lead_now = set(act2.loc[act2["key_role"].isin(list(LEAD_JOB)), "person_id"])
    return_ids, booked_ids = [], []
    for job, n_ret in ret_alloc.items():
        ids = [pid for pid in ending.index if jobs[pid] == job]
        rng.shuffle(ids)
        ids = [pid for pid in ids if pid in lead_now] + [pid for pid in ids if pid not in lead_now]
        assert sum(pid in lead_now for pid in ids) <= n_ret, (job, n_ret)
        return_ids += ids[:n_ret]
        booked_ids += ids[n_ret:]

    # ---------------- 총괄 직책의 직무: 공종 대신 총괄
    # 투입 이력: 공사팀장·EM으로 투입된 기간은 공종 일이 아니므로 직무를 총괄로 둔다(아래 asg3에서).
    # 사람: 현재 직책(기준월에 투입 중이면 그 직책, 아니면 마지막 직책 — 화면의 person_status와 같은 기준)이 공사팀장·EM이면 총괄.
    # 총괄 여부는 핵심직책(key_role)만 보면 되므로 후속 배정을 넣기 전에 정한다.
    kr_ = asg2.assign(kr=asg2["key_role"])
    cur_r = (kr_[(kr_["start_month"] <= CUR) & (kr_["end_month"] >= CUR)].sort_values(["person_id", "start_month"])
             .groupby("person_id").tail(1).set_index("person_id")["kr"])
    last_r = (kr_[kr_["start_month"] <= CUR].sort_values(["person_id", "end_month"])
              .groupby("person_id").tail(1).set_index("person_id")["kr"])
    now_cur = people["person_id"].map(cur_r)
    now_role = now_cur.where(people["person_id"].isin(cur_r.index), people["person_id"].map(last_r))
    lead = now_role.map(LEAD_JOB)
    people = people.copy()
    people.loc[lead.notna(), "job"] = lead[lead.notna()]
    jobs = people.set_index("person_id")["job"]
    grp_of_person = people.set_index("person_id")["group"]

    # ---------------- D) 6개월 소요(진행 미충원 + 6개월 안 착수 예정 프로젝트의 요청): 직무별 합은 예전과 같은 방식
    # 공급(가용 인력 + Demob 예정)은 바뀐 직무로 센다. 공종·사업은 '소요 = 공급 + 목표 부족(DEFICIT)',
    # 총괄 직무의 소요는 6개월 안 착수 예정 프로젝트의 총괄 직책 공석뿐이다(진행 프로젝트는 총괄 직책이 모두 차 있다).
    idle_by_job = pd.Series(keep_idle).map(jobs).value_counts().to_dict()
    ret_by_job = pd.Series(return_ids).map(jobs).value_counts().to_dict()
    supply = {j: idle_by_job.get(j, 0) + ret_by_job.get(j, 0) for j in sorted(jobs.unique())}
    trade = [j for j in supply if j not in LEAD_JOB.values()]
    demand = {j: supply[j] + DEFICIT[j] for j in trade}
    grp_of = {j: group_of_job(j) for j in trade}
    raw = {j: demand[j] * PROG_SHARE[grp_of[j]] for j in trade}
    prog = largest_remainder(raw, PROG_TOTAL, cap=dict(demand))
    plan = {j: demand[j] - prog[j] for j in trade}

    # ---------------- E) 예정 프로젝트 규모: 도급액과 계획 인원을 같은 규칙(k2)으로
    planned_all = pd.DataFrame(PLANNED)
    planned_all["start_month"] = planned_all["start"].map(lm)
    planned_all["end_month"] = planned_all["start_month"] + planned_all["months"] - 1
    planned_all["overseas"] = planned_all["client_type"] == "해외"
    planned_all["in_h"] = planned_all["start_month"] <= CUR + HORIZON
    planned = planned_all[planned_all["in_h"]].copy()                 # 6개월 안 착수: 후속 배정 + 요청
    later_pl = planned_all[~planned_all["in_h"]].copy()              # 2027 하반기 착수: 계획 인원 모두 요청(6개월 비교 밖)
    # P175는 진행률 20%(공사 착수)에 공사 인력이 더해진다 → 6개월 내 종료 인력 일부가 여기로 후속 배정된다
    p175 = on.set_index("project_id").loc[new_ids[0]]
    ramp_month = sr.group_window(int(p175["start_month"]), int(p175["months"]), "공사")[0]
    ramp = int(round(k2 * p175["sf"] * p175["shares"]["공사"]))
    n_req = sum(plan.values()) + len(LEAD_JOB) * len(planned)       # 예정 요청 = 공종·사업 요청 + 총괄 공석(프로젝트당 2)
    total_plan = len(booked_ids) - ramp + n_req                      # 6개월 안 예정 계획 인원 합 = 후속 배정(P175 증원 제외) + 요청
    fixed = planned["contract_eok"].notna()
    planned["plan"] = 0
    for i in planned.index[fixed]:
        r = planned.loc[i]
        planned.loc[i, "plan"] = sr.planned_size(r["contract_eok"], r["product"], bool(r["overseas"]), k2)
    # 도급액이 없는 예정 프로젝트: 상대 크기(rel)대로 계획 인원을 나누고, 그 인원이 되는 도급액을 규칙에서 역산한다
    vir = planned[~fixed]
    w_ = {i: (r["rel"] ** sr.SIZE_EXP) * sr.PRODUCT_FACTOR[r["product"]] * (sr.OVERSEAS_FACTOR if r["overseas"] else 1.0)
          for i, r in vir.iterrows()}
    alloc = largest_remainder(w_, int(total_plan - planned.loc[fixed, "plan"].sum()))
    for i, n_ in alloc.items():
        r = planned.loc[i]
        amt = sr.amount_for_size(n_, r["product"], bool(r["overseas"]), k2)
        for step in (10, 1):                                         # 10억 단위로 반올림, 계획 인원이 달라지면 1억 단위
            a10 = round(amt / step) * step
            if sr.planned_size(a10, r["product"], bool(r["overseas"]), k2) == n_:
                amt = a10
                break
        assert sr.planned_size(amt, r["product"], bool(r["overseas"]), k2) == n_, (r["project_id"], amt, n_)
        planned.loc[i, ["contract_eok", "plan"]] = [float(amt), n_]
    assert int(planned["plan"].sum()) == total_plan
    later_pl["plan"] = [sr.planned_size(r.contract_eok, r.product, bool(r.overseas), k2) for r in later_pl.itertuples()]
    planned["shares"] = [sr.group_shares(a_) for a_ in planned["contract_eok"]]
    later_pl["shares"] = [sr.group_shares(a_) for a_ in later_pl["contract_eok"]]
    pw_plan = dict(zip(planned["project_id"], planned["plan"]))
    req_p = largest_remainder(pw_plan, n_req)
    assert all(len(LEAD_JOB) + 2 <= req_p[p] <= pw_plan[p] for p in req_p), req_p

    # ---------------- 소요 포지션
    pos = []
    # 진행 미충원: 프로젝트별 미충원 인원(vac) × 직무별 미충원(prog)을 함께 맞춘다(칸 크기 ∝ 필요 인원 × 직군 비중)
    sh_on = dict(zip(on["project_id"], on["shares"]))
    need_on = dict(zip(on["project_id"], on["need"]))
    cells = integer_transport({p: v for p, v in vac_p.items() if v > 0}, {j: n for j, n in prog.items() if n > 0},
                              lambda p, j: need_on[p] * sh_on[p][grp_of[j]])
    for (pid, job), c in sorted(cells.items()):
        pos.append(dict(project_id=pid, job=job, headcount=int(c), need_month=CUR, end_month=pend_end[pid],
                        kind="진행 미충원", role="일반"))
    # 예정: 프로젝트마다 핵심직책(PM·공무팀장·공사팀장·EM) 각 1명 공석. PM·공무팀장은 사업 요청에서 떼어 두고,
    # 공사팀장·EM은 공종이 없는 총괄 직무의 공석으로 따로 둔다. 나머지 요청은 프로젝트별 요청 인원 × 직무별 요청을 함께 맞춘다.
    plan_left = dict(plan)
    for _, p in planned_all.iterrows():
        for role_, grp in KEY_ROLE_GROUP.items():
            job_ = LEAD_JOB.get(role_, "사업")
            if job_ == "사업" and p["in_h"]:
                plan_left["사업"] -= 1
            pos.append(dict(project_id=p["project_id"], job=job_, headcount=1, need_month=int(p["start_month"]),
                            end_month=int(p["end_month"]), kind="예정 요청", role=role_))
    assert plan_left["사업"] >= 0
    sh_pl = dict(zip(planned["project_id"], planned["shares"]))
    rows_pl = {p: req_p[p] - len(KEY_ROLE_GROUP) for p in req_p}
    cells = integer_transport(rows_pl, {j: n for j, n in plan_left.items() if n > 0},
                              lambda p, j: pw_plan[p] * sh_pl[p][grp_of[j]])
    st_pl = dict(zip(planned_all["project_id"], planned_all["start_month"].astype(int)))
    en_pl = dict(zip(planned_all["project_id"], planned_all["end_month"].astype(int)))
    for (pid, job), c in sorted(cells.items()):
        pos.append(dict(project_id=pid, job=job, headcount=int(c), need_month=st_pl[pid], end_month=en_pl[pid],
                        kind="예정 요청", role="일반"))
    # 2027 하반기 착수: 계획 인원을 직군 비중대로 나누고(핵심직책 공석 제외), 공종은 6개월 요청의 공종 구성 비율로 나눈다
    for _, p in later_pl.iterrows():
        n_g = sr.split_count(int(p["plan"]), p["shares"])
        n_g["사업"] -= 2
        n_g["공사"] -= 1
        n_g["설계"] -= 1
        assert min(n_g.values()) >= 0, (p["project_id"], n_g)
        for g in sr.GROUPS:
            if g == "사업":
                counts = {"사업": n_g[g]}
            else:
                mix = {j: max(plan[j], 1) for j in trade if grp_of[j] == g}
                counts = sr.split_count(n_g[g], {j: v / sum(mix.values()) for j, v in mix.items()})
            for job, c in counts.items():
                if c > 0:
                    pos.append(dict(project_id=p["project_id"], job=job, headcount=int(c), need_month=int(p["start_month"]),
                                    end_month=int(p["end_month"]), kind="예정 요청", role="일반"))
    for j in LEAD_JOB.values():
        demand[j] = len(planned)                       # 총괄 직무 6개월 소요 = 6개월 안 착수 예정 프로젝트 공석(프로젝트당 1)
    positions = pd.DataFrame(pos)
    positions.insert(0, "position_id", [f"R{i+1:03d}" for i in range(len(positions))])

    # ---------------- F) 후속 배정: P175 공사 착수 증원 → 6개월 안 예정 프로젝트(계획 인원 - 요청 인원 = 후속 배정 인원)
    # 예정 프로젝트에서는 직군 비중(규모별)에서 요청 인원을 뺀 만큼이 비어 있는 직군부터 채운다.
    req_g = positions[(positions["kind"] == "예정 요청") & positions["project_id"].isin(pw_plan)].assign(g=lambda d: d["job"].map(group_of_job))
    req_g = req_g.groupby(["project_id", "g"])["headcount"].sum().to_dict()
    room = {p: pw_plan[p] - req_p[p] for p in pw_plan}
    want = {(p, g): pw_plan[p] * sh_pl[p][g] - req_g.get((p, g), 0) for p in pw_plan for g in sr.GROUPS}
    ids = list(booked_ids)
    rng.shuffle(ids)
    # P175 증원은 공사 인력부터(공사 착수), 모자라면 다른 직군
    ids.sort(key=lambda pid: grp_of_person[pid] != "공사")
    dest = {pid: new_ids[0] for pid in ids[:ramp]}
    for pid in ids[ramp:]:
        g = grp_of_person[pid]
        cands = [p for p in pw_plan if room[p] > 0]
        p = max(cands, key=lambda p: (want[(p, g)], room[p], p))
        dest[pid] = p
        room[p] -= 1
        want[(p, g)] -= 1
    assert all(v == 0 for v in room.values()), room
    book_rows = []
    pinfo = {**{p: (st_pl[p], en_pl[p]) for p in pw_plan}, new_ids[0]: (ramp_month, nw_info[new_ids[0]][1])}
    for pid in booked_ids:
        p = dest[pid]
        s0, e0 = pinfo[p]
        start = max(int(ending[pid]) + 1, s0)
        end = min(e0, start + int(rng.integers(18, 37)) - 1)
        book_rows.append(dict(project_id=p, person_id=pid, group=grp_of_person[pid], job=jobs[pid], start_month=start,
                              end_month=end, man_months=end - start + 1, tenure_at_start=np.nan,
                              rating=people.set_index("person_id").loc[pid, "rating"], key_role=np.nan, rate=1.0))
    asg3 = assign_roles(pd.concat([asg2, pd.DataFrame(book_rows)], ignore_index=True), people)
    asg3.loc[asg3["role"].isin(list(LEAD_JOB)), "job"] = asg3["role"].map(LEAD_JOB)

    # ---------------- 프로젝트 표 갱신(진행 + 예정). planned_size = 규칙의 계획 인원(최대 투입 인원), need_now = 기준월 현재 필요 인원
    team = asg3.groupby("project_id")["person_id"].nunique()
    mm = asg3.groupby("project_id")["man_months"].sum()
    is_live = proj["status"] == "진행"
    on_i = on.set_index("project_id")
    proj.loc[is_live, "team_size"] = proj.loc[is_live, "project_id"].map(team).astype(float)
    proj.loc[is_live, "total_mm"] = proj.loc[is_live, "project_id"].map(mm).astype(float)
    proj.loc[is_live, "planned_size"] = proj.loc[is_live, "project_id"].map(on_i["plan"]).astype(float)
    proj.loc[is_live, "need_now"] = proj.loc[is_live, "project_id"].map(on_i["need"]).astype(float)
    proj.loc[is_live, "fill_rate"] = (proj.loc[is_live, "project_id"].map(on_i["need"] - on_i["vac"])
                                      / proj.loc[is_live, "need_now"])

    new_proj = []
    for _, p in pd.concat([planned, later_pl]).sort_values(["start_month", "project_id"]).iterrows():
        t = int(team.get(p["project_id"], 0))
        new_proj.append({
            "project_id": p["project_id"], "name": p["name"], "status": "예정",
            "product": p["product"], "client_type": p["client_type"], "client": p["client"], "region": p["region"],
            "overseas": bool(p["overseas"]), "contract_eok": float(p["contract_eok"]),
            "start_month": int(p["start_month"]), "months": int(p["months"]), "end_month": int(p["end_month"]),
            "planned_size": int(p["plan"]), "need_now": 0.0, "start_year": p["start"][0], "team_size": t,
            "total_mm": float(mm.get(p["project_id"], 0)), "fill_rate": t / int(p["plan"]),
            "analysis_sample": False})
    proj2 = pd.concat([proj, pd.DataFrame(new_proj)], ignore_index=True)
    # 지역 구분 점검: 국내 권역 ↔ 국내 발주처, 해외 국가 ↔ 해외 발주처
    assert proj2["region"].isin(DOMESTIC_REGIONS + OVERSEAS_REGIONS).all()
    assert (proj2["region"].isin(OVERSEAS_REGIONS) == proj2["overseas"].astype(bool)).all()

    # ---------------- 저장
    out.mkdir(exist_ok=True)
    people.to_csv(out / "people.csv", index=False, encoding="utf-8-sig")
    proj2.to_csv(out / "projects.csv", index=False, encoding="utf-8-sig")
    asg3.to_csv(out / "assignments.csv", index=False, encoding="utf-8-sig")
    positions.to_csv(out / "positions.csv", index=False, encoding="utf-8-sig")
    proj2[["project_id", "name", "status", "product", "client", "region"]].to_csv(
        out / "project_names.csv", index=False, encoding="utf-8-sig")
    return dict(people=people, projects=proj2, assignments=asg3, positions=positions, supply=supply, demand=demand,
                idle=idle_by_job, ret=ret_by_job, prog=prog, plan=plan, k2=k2, ramp=ramp, ramp_month=ramp_month,
                booked=len(booked_ids), new_ongoing=new_ids,
                planned_in_horizon=planned["project_id"].tolist(), planned_later=later_pl["project_id"].tolist())


if __name__ == "__main__":
    r = build()
    print("saved to", OUT)
