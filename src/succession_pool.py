"""승계 후보 풀(가상 연간 검증 결과) — 2026-12-14 사용자 요청.

사용자 요청: "승계 후보는 해당 직책을 수행하는 인원이 아닌, 그중 매년 검증을 통과한 후보를 추가하고, 승계 비율은 현 수행 인력의 100% 정도로
유지. PM의 승계는 공무팀장 60%, 공사팀장 30%, EM 10% 비율로."

규칙(가상):
- 승계 경로(출신 직책 → 핵심직책)와 비율: PM ← 공무팀장 60% · 공사팀장 30% · EM 10%, 공무팀장 ← FCE, 공사팀장 ← SI, EM ← LE.
- 기본 자격: 그 핵심직책 이력이 없음(현재 수행자·과거 수행자 제외) + 출신 직책 이력(핵심직책 출신은 1건 이상, FCE·SI·LE는 3건 이상)
  + 경력 15년 이상(입사 후 + 입사 전 경력).
- 연간 검증: 매년 12월 1회(제도 시작 2022년). 자격을 갖춘 첫 12월 검증에서 통과한 것으로 본다(verified_year).
- 풀 크기: 핵심직책별 현재 수행 인원의 100%(승계 비율 100% 유지). PM은 위 비율로 출신별 인원을 나눈다(큰 나머지 방식으로 합 맞춤).
  자격자가 더 많으면 준비도(출신 직책 프로젝트 수 → 경력) 높은 순으로 통과.
- 그 핵심직책에 오르면 다음 해 풀에서 빠진다(이 파일은 기준월 2026-12 시점의 풀).

실행: src 폴더에서 `python succession_pool.py` → data_ops/succession_pool.csv. 다른 데이터는 바꾸지 않는다.
"""
from __future__ import annotations

import math
from pathlib import Path

import pandas as pd

import ops_views as ov
import recommender as rc

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data_ops" / "succession_pool.csv"
AS_OF = rc.to_month(2026, 12)
START_YEAR = 2022                 # 연간 검증 제도 시작(가상)
TARGET_RATIO = 1.0                # 승계 비율 = 후보 ÷ 현재 수행
MIN_YEARS = 15
SOURCES = ov.SUCCESSION_SOURCES   # PM ← 공무팀장 60% · 공사팀장 30% · EM 10%, 공무팀장 ← FCE, 공사팀장 ← SI, EM ← LE
MIN_FEED = {"공무팀장": 1, "공사팀장": 1, "EM": 1, "FCE": 3, "SI": 3, "LE": 3}   # 핵심직책 출신은 1건, 실무 직책 출신은 3건


def split(n: int, shares: dict) -> dict:
    """n명을 비율대로 나눈다(큰 나머지 방식, 합 = n)."""
    raw = {k: n * v for k, v in shares.items()}
    out = {k: math.floor(x) for k, x in raw.items()}
    for k in sorted(raw, key=lambda k: (-(raw[k] - out[k]), k))[: n - sum(out.values())]:
        out[k] += 1
    return out


def serving_counts(data, as_of: int = AS_OF) -> dict:
    a = data.assignments
    act = a[(a["start_month"] <= as_of) & (a["end_month"] >= as_of) & a["key_role"].notna()]
    return act.groupby("key_role")["person_id"].nunique().to_dict()


def build(data=None, as_of: int = AS_OF) -> pd.DataFrame:
    """2022~2026년 매년 12월 검증을 차례로 흉내 낸다: 그해 그 직책에 오른 사람은 풀에서 빠지고, 출신 직책별로 '그때 현재 수행 인원 × 비율'에
    맞춘다 — 모자라면 자격자 중 준비도 높은 순으로 통과(추가), 넘치면(수행 인원 감소) 재검증에서 준비도 낮은 순으로 탈락.
    verified_year = 처음 통과한 해(그 뒤 해마다 재검증 통과)."""
    data = rc.load_data(ROOT / "data_ops") if data is None else data
    a = data.assignments[data.assignments["start_month"] <= as_of].sort_values(["person_id", "start_month"])
    p = data.people.set_index("person_id")
    pre = p["pre_career_years"].fillna(0)
    t15 = (p["hire_month"] + ((MIN_YEARS - pre).clip(lower=0) * 12).apply(math.ceil)).astype(int)   # 경력 15년이 되는 달
    first = a.groupby(["person_id", "role"])["start_month"].min()                                    # 그 직책을 처음 맡은 달
    pool: dict[tuple, dict] = {}                                                                     # (target, person_id) → 행
    for year in range(START_YEAR, as_of // 12 + 1):
        m = min(year * 12 + 11, as_of)                                                               # 그해 12월 검증
        am = a[a["start_month"] <= m]
        cnt_m = am.groupby(["person_id", "role"]).size()
        serve = serving_counts(data, m)
        for key in [k for k in pool if first.get((k[1], k[0]), 10 ** 9) <= m]:                      # 그 직책에 오르면 빠짐
            pool.pop(key)
        for tgt, shares in SOURCES.items():
            need = split(round(serve.get(tgt, 0) * TARGET_RATIO), shares)
            for src, n in need.items():
                mine = [(-int(cnt_m.get((q, src), 0)), -(m - p.at[q, "hire_month"]) / 12 - pre[q], q)
                        for (t_, q), r in pool.items() if t_ == tgt and r["feeder"] == src]
                if len(mine) > n:                                       # 재검증: 수행 인원이 줄면 준비도 낮은 순으로 탈락(100% 유지)
                    for _, _, q in sorted(mine)[n:]:
                        pool.pop((tgt, q))
                have = min(len(mine), n)
                if have >= n:
                    continue
                k = MIN_FEED[src]
                kth = am[am["role"] == src].groupby("person_id")["start_month"].apply(lambda s: s.iloc[k - 1] if len(s) >= k else None).dropna()
                cand = []
                for pid, m_k in kth.items():
                    if (tgt, pid) in pool or cnt_m.get((pid, tgt), 0) > 0 or max(int(m_k), int(t15[pid])) > m:
                        continue
                    if any(t_ == tgt for (t_, q) in pool if q == pid):
                        continue
                    cand.append((-int(cnt_m.get((pid, src), 0)), -(m - p.at[pid, "hire_month"]) / 12 - pre[pid], pid))
                for _, _, pid in sorted(cand)[: n - have]:
                    pool[(tgt, pid)] = dict(target=tgt, feeder=src, person_id=pid, verified_year=year)
    yrs = ov.career_years(data, as_of)
    has = a.groupby(["person_id", "role"]).size()
    rows = [dict(r, n_feed=int(has.get((r["person_id"], r["feeder"]), 0)), years=round(float(yrs[r["person_id"]]), 1)) for r in pool.values()]
    return pd.DataFrame(rows, columns=["target", "feeder", "person_id", "n_feed", "years", "verified_year"])


if __name__ == "__main__":
    df = build()
    df.to_csv(OUT, index=False, encoding="utf-8-sig")
    print("saved", OUT, len(df))
    print(df.groupby(["target", "feeder"], sort=False).size())
    print(df.groupby("verified_year").size())
