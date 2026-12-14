"""인력 투입 규모 규칙(가상 가정). 1부 생성기(01_generate_data)와 2부 운영 데이터(ops_data)가 같이 쓴다.

2026-12-10 사용자 확정: 프로젝트 인원은 규모·상품·지역에 따른 일정한 규칙으로 정하고 잡음을 넣지 않는다
(예전 1부: 45 × (도급액/2500)^0.45 × 잡음 ±15% → 도급액이 2배 이상인데 인원이 더 적은 프로젝트가 생겼다).

 - 계획 인원(최대 투입 인원) = 기준 인원 k × (도급액 / 2,500억)^0.45 × 상품 계수 × 지역 계수
 - 상품 계수: 공정 플랜트(정유·석유화학·오일·가스) 1.00, 청정에너지(발전) 0.95, 산업설비 0.90, ECO·수처리(인프라) 0.88
 - 지역 계수: 해외 0.85 — 현지 인력을 따로 채용해 쓰므로 당사 직원이 국내보다 적게 투입된다(사용자 지시)
   상품·지역 계수 차이는 최대 1/0.85 = 1.18배로 도급액 2배 차이(1.37배)보다 작다 → 도급액이 2배 이상이면 계획 인원이 늘 더 많다.
 - 직군 비중: 소규모 현장일수록 사업 비중을 높이고(최대 25%) 그만큼 공사 비중을 낮춘다(사용자 지시). 설계 28% 고정.
   1,000억 이하 사업 25%·공사 47%, 5,000억 이상 사업 16%·공사 56%, 그 사이는 도급액(로그)에 비례.
 - 직군 투입 구간(진행률): 사업 전 기간, 설계 착수~45%, 공사 20%~준공. 그 달 필요 인원 = 계획 인원 × 투입 중인 직군 비중의 합
   (착수~20% 사업+설계, 20~45% 전 직군, 45%~준공 사업+공사).
상품 이름은 1부 표기(가스·LNG·발전·인프라)와 2부 표기(오일·가스·청정에너지·ECO·수처리)를 모두 넣었다.
(ui/common.py와 이름이 겹치지 않게 src/common.py가 아닌 이 모듈에 둔다.)
"""
from __future__ import annotations

import numpy as np

SIZE_BASE_EOK = 2500         # 기준 도급액(억)
SIZE_EXP = 0.45              # 도급액 탄력성: 도급액 2배 → 계획 인원 1.37배
SIZE_K_PART1 = 45            # 1부 기준 인원: 기준 도급액·공정 플랜트·국내 프로젝트의 계획 인원
PRODUCT_FACTOR = {"석유화학": 1.00, "정유": 1.00, "가스·LNG": 1.00, "오일·가스": 1.00,   # 공정 플랜트: 설계·시운전 인력이 많다
                  "발전": 0.95, "청정에너지": 0.95, "산업설비": 0.90, "인프라": 0.88, "ECO·수처리": 0.88}
OVERSEAS_FACTOR = 0.85
BIZ_SHARE_SMALL, BIZ_SHARE_LARGE = 0.25, 0.16
SMALL_EOK, LARGE_EOK = 1000, 5000
DESIGN_SHARE = 0.28
GROUP_WINDOW = {"사업": (0.0, 1.0), "설계": (0.0, 0.45), "공사": (0.2, 1.0)}
GROUPS = ("사업", "공사", "설계")


def size_factor(amount: float, product: str, overseas: bool) -> float:
    """계획 인원의 상대 크기: (도급액/2,500억)^0.45 × 상품 계수 × 지역 계수."""
    return (float(amount) / SIZE_BASE_EOK) ** SIZE_EXP * PRODUCT_FACTOR[product] * (OVERSEAS_FACTOR if overseas else 1.0)


def planned_size(amount: float, product: str, overseas: bool, k: float = SIZE_K_PART1) -> int:
    """계획 인원(최대 투입 인원) = 기준 인원 k × size_factor (반올림)."""
    return max(1, int(round(k * size_factor(amount, product, overseas))))


def amount_for_size(size: float, product: str, overseas: bool, k: float) -> float:
    """planned_size의 역: 계획 인원이 size가 되는 도급액(억)."""
    f = PRODUCT_FACTOR[product] * (OVERSEAS_FACTOR if overseas else 1.0)
    return SIZE_BASE_EOK * (size / (k * f)) ** (1 / SIZE_EXP)


def group_shares(amount: float) -> dict:
    """직군 비중: 사업은 1,000억 이하 25% → 5,000억 이상 16%(로그 비례), 공사는 그만큼 줄고 설계는 28%."""
    t = (np.log(float(amount)) - np.log(SMALL_EOK)) / (np.log(LARGE_EOK) - np.log(SMALL_EOK))
    biz = BIZ_SHARE_SMALL - (BIZ_SHARE_SMALL - BIZ_SHARE_LARGE) * float(np.clip(t, 0.0, 1.0))
    return {"사업": biz, "공사": 1.0 - DESIGN_SHARE - biz, "설계": DESIGN_SHARE}


def split_count(n: int, shares: dict) -> dict:
    """n명을 비중대로 나눈 정수(최대 나머지 방식, 합 = n)."""
    raw = {k: n * v for k, v in shares.items()}
    out = {k: int(np.floor(v)) for k, v in raw.items()}
    for k in sorted(raw, key=lambda k: raw[k] - out[k], reverse=True)[: n - sum(out.values())]:
        out[k] += 1
    return out


def group_window(start: int, months: int, group: str) -> tuple[int, int]:
    """직군 투입 구간(월): 1부 투입 이력과 같은 반올림. 끝 달도 투입 중으로 센다(투입 이력의 end_month와 같은 뜻)."""
    a, b = GROUP_WINDOW[group]
    return start + round(a * months), start + round(b * months)


def active_share(month: int, start: int, months: int, shares: dict) -> float:
    """그 달에 투입 중인 직군 비중의 합 = 계획 인원 대비 그 달 필요 인원 비율(단계 투입률)."""
    return sum(s for g, s in shares.items() if group_window(start, months, g)[0] <= month <= group_window(start, months, g)[1])
