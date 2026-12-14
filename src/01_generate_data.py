"""01 가상데이터 생성.

인력 1,700명(사업 21%·공사 51%·설계 28%), 2010~2025년 착수 프로젝트 이력, 개인×프로젝트 투입 이력을
만들고, 최근 준공 프로젝트 80개에 성과(준공 CPI·공기지연율)를 붙인다.
프로젝트 계획 인원은 규칙(common.planned_size: 도급액·상품·지역, 잡음 없음), 직군 비중은 규모별(common.group_shares)이다.
성과에 쓴 효과 시나리오는 난수로 골라 data/sealed/scenario.json에 봉인하고, 분석이 끝난 뒤에 연다.
"""
import json

import numpy as np
import pandas as pd

from common import (DATA, DOMESTIC, END_MONTH, GROUP_SHARE, HEADCOUNT, JOBS, OVERSEAS, ANALYSIS_N,
                    SCENARIOS, SD_LOG_CPI, simulate_outcomes)
from staffing_rule import group_shares, group_window, planned_size, split_count

SEED = 20261108
rng = np.random.default_rng(SEED)
# 2026-12-10 인력 투입 규모 규칙 반영(사용자 요청: 도급액이 큰데 인원이 더 적은 경우가 없게). 시험 조합 중 이 값에서
# 충원율 평균 99.8%(최저 93%), '도급액 1.5배 이상인데 실제 투입 인원이 더 적은 쌍' 0건이었다(예전: 충원율 87%, 2배 기준 556쌍).
JOB_MIX_CONC = 8.0      # 직군 안 직무(공종) 구성의 디리클레 집중도: 클수록 공종별 인원이 고르다(예전 2.0: 한 공종 쏠림으로 미충원)
TENURE_SHIFT = 3.0      # 근속 분포를 3년 늘림: 초기 연도(2010~2016) 재직 인원이 적어 충원율이 65%까지 떨어졌다(2010년 585 → 799명)
JOIN_LATE_MAX = 6       # 지연 합류 허용 기간(개월): 착수 때 같은 공종이 모자라면 6개월 안에 비는 인력이 늦게 합류

# 잠재 프로젝트 유형: 군집분석이 이 구조를 되찾는지 확인하는 데도 쓴다
TYPES = {
    "국내 중소형 반복형": dict(p=0.35, products={"산업설비": 0.40, "인프라": 0.35, "발전": 0.25},
                          client={"민간": 0.6, "공공": 0.4}, amount=1200, diff=2.0, years=2.3,
                          regions=[0.25, 0.20, 0.20, 0.25, 0.10]),
    "국내 대형 석화·정유형": dict(p=0.30, products={"석유화학": 0.6, "정유": 0.4},
                            client={"민간": 1.0}, amount=4000, diff=3.0, years=3.0,
                            regions=[0.05, 0.35, 0.30, 0.30, 0.00]),
    "해외 대형 플랜트형": dict(p=0.15, products={"정유": 0.35, "가스·LNG": 0.40, "석유화학": 0.25},
                          client={"해외": 1.0}, amount=9000, diff=4.2, years=3.6, regions=None),
    "국내 발전·가스형": dict(p=0.20, products={"발전": 0.6, "가스·LNG": 0.4},
                         client={"공공": 1.0}, amount=2500, diff=3.0, years=2.8,
                         regions=[0.15, 0.25, 0.20, 0.25, 0.15]),
}
CLIENTS = {"공공": [f"공공{i:02d}" for i in range(1, 9)],
           "민간": [f"민간{i:02d}" for i in range(1, 17)],
           "해외": [f"해외{i:02d}" for i in range(1, 7)]}
CLIENT_COUNTRY = {c: OVERSEAS[i % len(OVERSEAS)] for i, c in enumerate(CLIENTS["해외"])}


def pick(options, weights=None):
    keys = list(options)
    w = np.array(list(options.values()) if weights is None else weights, dtype=float)
    return keys[rng.choice(len(keys), p=w / w.sum())]


def zipf_choice(items):
    w = 1 / np.arange(1, len(items) + 1) ** 0.8
    return items[rng.choice(len(items), p=w / w.sum())]


def make_people():
    rows, pid = [], 0
    for group, share in GROUP_SHARE.items():
        jobs = JOBS[group]
        for k in range(round(HEADCOUNT * share)):
            pid += 1
            job = "사업" if group == "사업" else f"{group}-{jobs[k % len(jobs)]}"
            tenure = float(np.clip(rng.gamma(2.5, 5.5) + TENURE_SHIFT, 0.5, 32))      # 2025년 말 기준 사내 근속
            career_hire = bool(rng.random() < 0.3)
            ability = rng.normal()                                        # 관측되지 않는 능력
            rows.append(dict(
                person_id=f"E{pid:04d}", group=group, job=job,
                hire_month=END_MONTH - int(tenure * 12),
                pre_career_years=round(float(rng.uniform(2, 10)), 1) if career_hire else 0.0,
                career_hire=career_hire,
                rating=round(float(np.clip(3 + 0.6 * ability + rng.normal(0, 0.4), 1, 5)), 2),
            ))
    return pd.DataFrame(rows)


def make_projects():
    rows, j = [], 0
    for year in range(2010, 2026):
        for _ in range(9 if year < 2016 else 12):        # 과거에는 동시 수행 건수가 적었음
            j += 1
            tname = pick({k: v["p"] for k, v in TYPES.items()})
            t = TYPES[tname]
            ctype = pick(t["client"])
            client = zipf_choice(CLIENTS[ctype])
            if ctype == "해외":
                region, overseas = CLIENT_COUNTRY[client], True
            else:
                region, overseas = DOMESTIC[rng.choice(5, p=t["regions"])], False
            amount = float(t["amount"] * np.exp(rng.normal(0, 0.35)))
            months = int(np.clip(round(12 * t["years"] * np.exp(rng.normal(0, 0.12))), 24, 48))
            start = year * 12 + int(rng.integers(0, 12))
            # 2026-12-10: 계획 인원은 규칙(도급액·상품·지역, common.planned_size)으로 정하고 잡음을 넣지 않는다.
            # 예전 잡음 자리의 난수는 그대로 뽑아 버린다 → 뒤 프로젝트의 도급액·상품·지역·기간이 예전과 같다(2부 실명 매핑 유지).
            rng.normal(0, 0.15)
            product = pick(t["products"])
            difficulty = int(np.clip(round(t["diff"] + rng.normal(0, 0.6)), 1, 5))
            size = planned_size(round(amount), product, overseas)
            rows.append(dict(
                project_id=f"P{j:03d}", latent_type=tname, product=product,
                client_type=ctype, client=client, region=region, overseas=overseas,
                contract_eok=round(amount), difficulty=difficulty,
                start_month=start, months=months, end_month=start + months, planned_size=size,
                start_year=year,
            ))
    return pd.DataFrame(rows).sort_values("start_month").reset_index(drop=True)


def staff_projects(people, projects):
    """착수 시점(기준일)에 직무별 인원을 배정한다.

    담당자 성향(유사경험자를 고를 확률)은 프로젝트마다 다르고, 대형·고난도 프로젝트에는 평가가 높은
    인력이 우선 배정되는 선택편향을 넣는다. 유사경험은 기준일 이전에 시작한 같은 직무 프로젝트 중
    상품·발주처·지역 2개 이상 일치가 있는지로 판정한다.
    """
    job = people["job"].to_numpy()
    hire = people["hire_month"].to_numpy()
    rating_z = ((people["rating"] - people["rating"].mean()) / people["rating"].std()).to_numpy()
    tenure_base = people["pre_career_years"].to_numpy()
    busy_until = np.full(len(people), -1)
    history = [[] for _ in range(len(people))]    # (product, client, region, start_month)
    rows = []
    for _, pr in projects.iterrows():
        s, D = pr.start_month, pr.months
        feat = (pr["product"], pr.client, pr.region)
        style = rng.beta(2, 2)                                   # 유사경험자를 고르는 담당자 성향
        lam = 0.8 if (pr.planned_size >= 60 or pr.difficulty >= 4) else 0.2
        windows = {g: group_window(s, D, g) for g in GROUP_SHARE}     # 사업 전 기간, 설계 착수~45%, 공사 20%~준공(common.GROUP_WINDOW)
        # 직군 비중은 규모에 따라(소규모일수록 사업↑ 공사↓, common.group_shares), 계획 인원을 정수로 나눈다(합 = 계획 인원)
        n_by_group = split_count(int(pr.planned_size), group_shares(pr.contract_eok))
        for group in GROUP_SHARE:
            n_group = max(1, n_by_group[group])
            jobs = ["사업"] if group == "사업" else [f"{group}-{x}" for x in JOBS[group]]
            alloc = rng.multinomial(n_group, rng.dirichlet(np.full(len(jobs), JOB_MIX_CONC)))
            ws, we = windows[group]
            for jb, k in zip(jobs, alloc):
                if k == 0:
                    continue
                cand = np.where((job == jb) & (hire <= ws) & (busy_until <= ws))[0]
                sim = np.array([any(h[3] < s and (h[0] == feat[0]) + (h[1] == feat[1]) + (h[2] == feat[2]) >= 2
                                    for h in history[c]) for c in cand], dtype=bool)
                chosen = []
                for _ in range(min(k, len(cand))):
                    left = np.array([c not in chosen for c in cand])
                    pool = left & sim if (rng.random() < style and (left & sim).any()) else left
                    idx = cand[pool]
                    w = np.exp(lam * rating_z[idx] + 0.5 * sim[pool] * rating_z[idx] + rng.normal(0, 1, len(idx)))
                    chosen.append(idx[rng.choice(len(idx), p=w / w.sum())])
                starts = {c: ws for c in chosen}
                if len(chosen) < k:
                    # 지연 합류(2026-12-10): 착수 때 같은 공종 인력이 모자라면 JOIN_LATE_MAX개월 안에 비는(또는 입사하는)
                    # 같은 공종 인력이 늦게 합류한다. 실제 투입 인원이 계획 인원(규칙)을 따르게 해 규모 역전을 없앤다.
                    avail_at = np.maximum(busy_until, hire)
                    late = np.where((job == jb) & (avail_at > ws) & (avail_at <= ws + JOIN_LATE_MAX))[0]
                    for c in late[np.argsort(avail_at[late], kind="stable")][: k - len(chosen)]:
                        chosen.append(c)
                        starts[c] = int(avail_at[c])
                for c in chosen:
                    in_cand = np.where(cand == c)[0]
                    is_sim = (bool(sim[in_cand[0]]) if len(in_cand) else
                              any(h[3] < s and (h[0] == feat[0]) + (h[1] == feat[1]) + (h[2] == feat[2]) >= 2 for h in history[c]))
                    rows.append(dict(project_id=pr.project_id, person_id=people.person_id[c], group=group, job=jb,
                                     start_month=starts[c], end_month=we, man_months=we - starts[c], similar=is_sim,
                                     tenure_at_start=round((s - hire[c]) / 12 + tenure_base[c], 1),
                                     rating=people.rating[c]))
                    busy_until[c] = we + int(rng.integers(0, 3))
                    history[c].append((*feat, starts[c]))
    a = pd.DataFrame(rows)
    a["key_role"] = ""
    for pid, g in a.groupby("project_id"):
        order = {grp: gg.sort_values("tenure_at_start", ascending=False).index for grp, gg in g.groupby("group")}
        for role, grp, rank in [("PM", "사업", 0), ("공무팀장", "사업", 1), ("공사팀장", "공사", 0), ("EM", "설계", 0)]:
            if grp in order and len(order[grp]) > rank:
                a.loc[order[grp][rank], "key_role"] = role
    return a


def summarize(projects, a):
    mm = a.assign(sim_mm=a.man_months * a.similar, rating_mm=a.man_months * a.rating,
                  tenure_mm=a.man_months * a.tenure_at_start)
    g = mm.groupby("project_id").agg(total_mm=("man_months", "sum"), sim_mm=("sim_mm", "sum"),
                                     rating_mm=("rating_mm", "sum"), tenure_mm=("tenure_mm", "sum"),
                                     team_size=("person_id", "nunique"))
    g["sim_rate"] = g.sim_mm / g.total_mm
    g["team_rating"] = g.rating_mm / g.total_mm
    g["team_tenure"] = g.tenure_mm / g.total_mm
    key = a[a.key_role != ""].groupby("project_id").similar.sum().rename("key_sim_count")
    p = projects.merge(g[["team_size", "total_mm", "sim_rate", "team_rating", "team_tenure"]],
                       left_on="project_id", right_index=True, how="left")
    p = p.merge(key, left_on="project_id", right_index=True, how="left").fillna({"key_sim_count": 0})
    p["fill_rate"] = p.team_size / p.planned_size
    # 최근 10년(2016~2025) 준공 프로젝트 중 EVM 기록이 완비된 80개를 분석 표본으로 쓴다
    eligible = p[(p.end_month <= END_MONTH) & (p.end_month // 12 >= 2016)]
    done = eligible.sample(ANALYSIS_N, random_state=SEED)
    p["analysis_sample"] = p.project_id.isin(done.project_id)
    return p


def main():
    DATA.mkdir(exist_ok=True)
    (DATA / "sealed").mkdir(exist_ok=True)
    people = make_people()
    projects = make_projects()
    a = staff_projects(people, projects)
    p = summarize(projects, a)

    # 효과 시나리오 봉인: 분석이 끝날 때까지 열지 않는다
    seal_rng = np.random.default_rng(SEED + 1)
    name = list(SCENARIOS)[seal_rng.integers(0, len(SCENARIOS))]
    sample = p[p.analysis_sample].copy()
    log_cpi, cpi, delay = simulate_outcomes(sample, SCENARIOS[name], np.random.default_rng(SEED + 2))
    p.loc[sample.index, "cpi"] = np.round(cpi, 4)
    p.loc[sample.index, "delay_pct"] = np.round(delay, 1)
    (DATA / "sealed" / "scenario.json").write_text(json.dumps(
        {"scenario": name, "beta_std": SCENARIOS[name], "beta_true_log": SCENARIOS[name] * SD_LOG_CPI},
        ensure_ascii=False, indent=2), encoding="utf-8")

    people.to_csv(DATA / "people.csv", index=False, encoding="utf-8-sig")
    p.to_csv(DATA / "projects.csv", index=False, encoding="utf-8-sig")
    a.to_csv(DATA / "assignments.csv", index=False, encoding="utf-8-sig")

    s = p[p.analysis_sample]
    print(f"인력 {len(people)}명, 프로젝트 {len(p)}개, 투입 이력 {len(a)}건")
    eligible = p[(p.end_month <= END_MONTH) & (p.end_month // 12 >= 2016)]
    print(f"2016~2025년 준공 {len(eligible)}개 중 분석 표본 {len(s)}개: "
          f"준공 {s.end_month.min() // 12}~{s.end_month.max() // 12}년")
    print(f"평균 충원율 {s.fill_rate.mean():.2f}, 평균 팀 인원 {s.team_size.mean():.1f}명")
    print(f"유사경험 투입률: 평균 {s.sim_rate.mean():.2f}, 범위 {s.sim_rate.min():.2f}~{s.sim_rate.max():.2f}")
    print(f"CPI: 평균 {s.cpi.mean():.3f}, 표준편차 {s.cpi.std():.3f} / 공기지연율 평균 {s.delay_pct.mean():.1f}%")
    print(f"투입률-팀평가 상관 {np.corrcoef(s.sim_rate, s.team_rating)[0, 1]:.2f}, "
          f"투입률-팀경력 상관 {np.corrcoef(s.sim_rate, s.team_tenure)[0, 1]:.2f}")


if __name__ == "__main__":
    main()
