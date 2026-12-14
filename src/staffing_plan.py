"""신규 프로젝트 인력 확보 산정(2026-12-14 정합성 개선). 화면(Streamlit)과 분리한 순수 계산 모듈.

예전에는 '선택 인원 수'만 보고 확보를 셌다(ops_views.project_plan: 확보 = 확정 + min(선택, 요청), 공종 전체 투입 모양).
그래서 일정 충돌 후보·늦게 들어오는 후보·요청 초과 후보도 확보 인원과 M/M에 그대로 들어갔다. 이 모듈은
  1) 가용 상태 4가지(AVAILABLE·DELAYED·CONFLICT·UNKNOWN),
  2) 선정 상태 3가지(배치 예정·예비 후보·검토 필요),
  3) 월별 유효 투입률 = min(요청 투입률, 잔여 가용 투입률, 잔여 필요 투입률)
로 확보를 다시 센다. 계획 M/M과 확보 M/M은 같은 월별 기준(공종 투입 모양 × 인원)이다. 지표 정의는 docs/KPI_DEFINITIONS.md.

월 인덱스는 recommender와 같다(연도*12 + 월-1). 투입률은 0~1, 100% 한 달 = 1 M/M.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

EPS = 1e-9

# ---------------------------------------------------------------- 가용 상태(추천 로직의 avail 값과 호환)
AVAILABLE, DELAYED, CONFLICT, UNKNOWN = "AVAILABLE", "DELAYED", "CONFLICT", "UNKNOWN"
AVAIL_TEXT = {AVAILABLE: "시작일 투입 가능", DELAYED: "시작일 조정 필요", CONFLICT: "일정 충돌", UNKNOWN: "정보 부족"}
PLACEABLE = (AVAILABLE, DELAYED)          # 배치 예정 자리를 차지할 수 있는 가용 상태


def avail_state(avail, avail_start=None) -> str:
    """recommender.availability()의 avail 문자열 → 가용 상태.
    '즉시 가용' → AVAILABLE, 'N개월 후 가용' → DELAYED, '불가' → CONFLICT, 값이 없거나 해석 불가 → UNKNOWN."""
    if avail is None or (isinstance(avail, float) and np.isnan(avail)):
        return UNKNOWN
    s = str(avail)
    if s == "즉시 가용":
        return AVAILABLE
    if s == "불가":
        return CONFLICT
    if s.endswith("개월 후 가용"):
        if avail_start is None or (isinstance(avail_start, float) and np.isnan(avail_start)):
            return UNKNOWN                  # 시작월을 모르면 판단할 수 없다
        return DELAYED
    return UNKNOWN


# ---------------------------------------------------------------- 선정 상태
PLACED, RESERVE, REVIEW = "배치 예정", "예비 후보", "검토 필요"


@dataclass
class Pick:
    """한 공종에서 사용자가 선택(체크)한 후보 한 명."""
    person_id: str
    state: str                     # 가용 상태
    avail_start: int | None        # 실제 가용 시작월(DELAYED일 때 공종 시작보다 늦다)
    similar: bool = False
    seq: int = 0                   # 선택한 순서(작을수록 먼저). 자리 배정·프로젝트 간 우선순위에 쓴다
    reserved: bool = False         # 사용자(또는 요청 초과 때 자동)로 예비 후보로 둔 표시
    duplicate: bool = False        # 같은 프로젝트의 다른 공종에 이미 배치 예정인 사람
    exp_missing: bool = False      # 경험 이력 정보 누락(참고 표시, 확보 판단과는 별개)


def classify(picks: list[Pick], open_n: int) -> tuple[dict[str, str], list[str]]:
    """공종 하나의 선정 상태. 반환 (사번 → 선정 상태, 이번에 요청 초과로 새로 예비가 된 사번).

    - 검토 필요: 가용 상태가 CONFLICT·UNKNOWN이거나 같은 프로젝트에서 중복 선택 → 배치 예정 자리를 차지하지 않는다.
    - 배치 예정: 배치 가능(AVAILABLE·DELAYED)하고 예비 표시가 없는 사람을 선택 순서대로 요청 인원까지.
    - 예비 후보: 예비 표시가 있거나, 요청 인원을 넘은 사람(넘은 사람은 예비 표시를 새로 붙여 돌려준다 → 화면이 저장).
      예비는 자동으로 배치 예정으로 올라가지 않는다(배치 예정자를 해제해도 그대로 예비).
    """
    out: dict[str, str] = {}
    newly: list[str] = []
    slots = max(0, int(open_n))
    for p in sorted(picks, key=lambda x: (x.seq, x.person_id)):
        if p.state not in PLACEABLE or p.duplicate:
            out[p.person_id] = REVIEW
        elif p.reserved:
            out[p.person_id] = RESERVE
        elif slots > 0:
            out[p.person_id] = PLACED
            slots -= 1
        else:
            out[p.person_id] = RESERVE
            newly.append(p.person_id)
    return out, newly


# ---------------------------------------------------------------- 공종 계획과 월별 확보
@dataclass
class JobPlan:
    """공종 하나의 계획(프로젝트 월 0 ~ months-1 기준 배열)."""
    job: str
    proj_start: int
    months: int
    win_start: int
    win_end: int
    booked: int                    # 확정(후속 배정) 인원
    open: int                      # 요청 인원(= 계획 - 확정)
    shape: np.ndarray              # 한 사람의 월별 요청 투입률(0~1, 구간 밖 0)
    key_roles: tuple = ()          # 이 공종의 핵심직책 공석(PM·공무팀장 등)

    @property
    def plan(self) -> int:
        return self.booked + self.open

    def slot_mm(self) -> float:
        """한 자리의 계획 M/M(공종 투입 모양의 합)."""
        return float(self.shape.sum())


def effective_months(jp: JobPlan, avail_start: int | None, load: np.ndarray | None, need: np.ndarray) -> np.ndarray:
    """한 사람의 월별 유효 투입률(프로젝트 월 배열).

    실제 투입 시작월 = max(공종 시작월, 가용 시작월), 종료월 = 공종 종료월(가용 종료월 자료 없음 — 프로젝트를 늘리지 않는다).
    월별 유효 투입률 = min(요청 투입률, 잔여 가용 투입률 = 1 - 기존 투입률, 잔여 필요 투입률), 모두 0 이상.
    가용 시작월이 공종 종료월보다 늦으면 0."""
    out = np.zeros(jp.months)
    s = jp.win_start if avail_start is None else max(jp.win_start, int(avail_start))
    e = jp.win_end
    if s > e:
        return out
    i0, i1 = s - jp.proj_start, e - jp.proj_start
    sl = slice(i0, i1 + 1)
    free = np.ones(i1 - i0 + 1) if load is None else np.clip(1.0 - load[sl], 0.0, 1.0)
    out[sl] = np.clip(np.minimum(np.minimum(jp.shape[sl], free), need[sl]), 0.0, None)
    return out


@dataclass
class PersonResult:
    person_id: str
    job: str
    pick: str                      # 선정 상태
    state: str                     # 가용 상태
    similar: bool
    actual_start: int | None
    actual_end: int | None
    delay: int                     # 투입 지연 개월(공종 시작 대비)
    plan_mm: float                 # 그 자리의 계획 M/M
    eff_mm: float                  # 유효 확보 M/M(배치 예정만, 예비·검토는 0)
    monthly: np.ndarray            # 월별 유효 투입률
    reason: str = ""               # 검토 사유·참고
    req_monthly: np.ndarray | None = None   # 월별 요청 투입률(실제 투입 기간, 다른 투입으로 깎기 전) — 프로젝트 간 중복 검사용


@dataclass
class JobResult:
    job: str
    plan: int
    booked: int
    open: int
    selected: int
    placed_ok: int                 # 시작일부터 투입 가능한 배치 예정
    placed_delayed: int            # 일정 조정 필요 배치 예정
    reserve: int
    review: int
    unfilled: int                  # max(0, 요청 - 유효 배치 예정)
    plan_mm: float
    secured_mm: float              # 확정 + 배치 예정 유효
    fill_rate: float | None        # (확정 + 유효 배치 예정) / 계획, 계획 0이면 None
    win_start: int
    win_end: int
    key_roles: tuple = ()


@dataclass
class PlanResult:
    jobs: list[JobResult]
    people: list[PersonResult]
    plan_hc: np.ndarray            # 월별 계획 투입(인원 × 모양)
    secured_hc: np.ndarray         # 월별 확보(확정 × 모양 + 배치 예정 유효 투입률)
    newly_reserved: dict = field(default_factory=dict)    # 공종 → 이번에 요청 초과로 예비가 된 사번
    notes: list = field(default_factory=list)              # 계산 중 발견한 이상(초과분 등) 기록

    # ---- 프로젝트 합계 지표(① ~ ⑪, docs/KPI_DEFINITIONS.md)
    def total(self, attr: str) -> int:
        return int(sum(getattr(j, attr) for j in self.jobs))

    @property
    def plan_heads(self) -> int:            # ① 계획 인원
        return self.total("plan")

    @property
    def booked(self) -> int:                # ② 확정 인원
        return self.total("booked")

    @property
    def requested(self) -> int:             # ③ 요청 인원
        return self.total("open")

    @property
    def selected(self) -> int:              # ④ 선택 인원(모든 상태)
        return self.total("selected")

    @property
    def placed_ok(self) -> int:             # ⑤ 유효 배치 예정 인원
        return self.total("placed_ok")

    @property
    def placed_delayed(self) -> int:        # ⑥ 일정 조정 필요 인원
        return self.total("placed_delayed")

    @property
    def reserve(self) -> int:               # ⑦ 예비 후보
        return self.total("reserve")

    @property
    def review(self) -> int:                # 검토 필요(일정 충돌·정보 부족·중복)
        return self.total("review")

    @property
    def unfilled(self) -> int:              # ⑧ 미충원 인원(공종별 합, 잉여가 다른 공종을 메우지 않음)
        return self.total("unfilled")

    @property
    def fill_rate(self) -> float | None:    # ⑨ 시작일 기준 충원율
        return None if self.plan_heads == 0 else min(1.0, (self.booked + self.placed_ok) / self.plan_heads)

    @property
    def plan_mm(self) -> float:
        return float(self.plan_hc.sum())

    @property
    def secured_mm(self) -> float:
        return float(self.secured_hc.sum())

    @property
    def mm_rate(self) -> float | None:      # ⑩ M/M 확보율
        return None if self.plan_mm <= EPS else min(1.0, self.secured_mm / self.plan_mm)

    @property
    def placed_mm(self) -> float:           # 배치 예정 유효 M/M(확정 제외)
        return float(sum(p.eff_mm for p in self.people if p.pick == PLACED))

    @property
    def similar_mm(self) -> float:
        return float(sum(p.eff_mm for p in self.people if p.pick == PLACED and p.similar))

    @property
    def similar_rate(self) -> float | None:  # ⑪ 예상 유사경험 투입률(배치 예정 유효 M/M 기준, 확정 제외)
        return None if self.placed_mm <= EPS else self.similar_mm / self.placed_mm


def compute(plans: list[JobPlan], picks: dict[str, list[Pick]], loads: dict[str, np.ndarray] | None = None) -> PlanResult:
    """프로젝트 하나의 확보 산정.

    plans: 공종 계획. picks: 공종 → 선택한 후보. loads: 사번 → 프로젝트 월 배열의 기존 투입률
    (기존 프로젝트 투입 + 같은 배치 시나리오에서 먼저 배치 예정으로 잡힌 다른 프로젝트 투입). 없으면 0."""
    loads = loads or {}
    months = plans[0].months if plans else 0
    plan_hc, secured_hc = np.zeros(months), np.zeros(months)
    jobs, people, newly, notes = [], [], {}, []
    for jp in plans:
        plan_hc += jp.plan * jp.shape
        secured_hc += jp.booked * jp.shape
        ps = picks.get(jp.job, [])
        status, new_res = classify(ps, jp.open)
        if new_res:
            newly[jp.job] = new_res
        need = jp.open * jp.shape.copy()            # 요청 자리의 월별 잔여 필요 투입률
        cnt = {PLACED: 0, RESERVE: 0, REVIEW: 0}
        ok = delayed = 0
        sec_job = jp.booked * jp.slot_mm()
        for p in sorted(ps, key=lambda x: (x.seq, x.person_id)):
            pick = status[p.person_id]
            cnt[pick] += 1
            start = None if p.avail_start is None else max(jp.win_start, int(p.avail_start))
            if p.state == AVAILABLE:
                start = jp.win_start
            delay = 0 if start is None else max(0, start - jp.win_start)
            monthly = np.zeros(months)
            req = None
            reason = ""
            if pick == PLACED:
                req = effective_months(jp, start, None, np.ones(months))
                monthly = effective_months(jp, start, loads.get(p.person_id), need)
                need = np.clip(need - monthly, 0.0, None)
                secured_hc += monthly
                sec_job += float(monthly.sum())
                if p.state == AVAILABLE:
                    ok += 1
                else:
                    delayed += 1
                    reason = f"시작일 조정 필요({delay}개월 늦음)"
                if float(monthly.sum()) + EPS < float(req.sum()):
                    reason = (reason + " · " if reason else "") + "다른 투입과 겹친 달은 확보에서 뺌"
            elif pick == RESERVE:
                reason = "요청 인원 초과 — 예비 후보(확보에 넣지 않음)"
            else:
                reason = ("같은 프로젝트 다른 공종에 이미 배치 예정" if p.duplicate else
                          "일정 충돌 — 투입 기간 중 투입률 합이 100%를 넘음" if p.state == CONFLICT else
                          "가용성 판단 정보 부족 — 정보 보완 필요")
            if p.exp_missing:
                reason = (reason + " · " if reason else "") + "경험 이력 정보 누락"
            actual_end = jp.win_end if start is not None and start <= jp.win_end else None
            people.append(PersonResult(p.person_id, jp.job, pick, p.state, bool(p.similar),
                                       start if actual_end is not None else None, actual_end, delay,
                                       jp.slot_mm(), float(monthly.sum()), monthly, reason, req))
        unfilled = max(0, jp.open - ok)
        plan_mm = jp.plan * jp.slot_mm()
        if sec_job > plan_mm + 1e-6:     # 구조상 생기지 않지만 생기면 숨기지 않고 기록한다
            notes.append(f"{jp.job}: 확보 M/M {sec_job:.2f}가 계획 {plan_mm:.2f}보다 큼")
        jobs.append(JobResult(jp.job, jp.plan, jp.booked, jp.open, len(ps), ok, delayed, cnt[RESERVE], cnt[REVIEW], unfilled,
                              plan_mm, sec_job, None if jp.plan == 0 else min(1.0, (jp.booked + ok) / jp.plan),
                              jp.win_start, jp.win_end, jp.key_roles))
    return PlanResult(jobs, people, plan_hc, secured_hc, newly, notes)


# ---------------------------------------------------------------- 핵심직책 상태
KR_BOOKED, KR_PICKED, KR_DELAY, KR_REVIEW, KR_NONE = "배치 확정", "후보 선정", "일정 조정 필요", "검토 필요", "미선정"
KR_TONE = {KR_BOOKED: "ok", KR_PICKED: "sel", KR_DELAY: "delay", KR_REVIEW: "review", KR_NONE: "none"}


def key_role_status(vacancies: list[tuple[str, str]], booked_roles: set, designated: dict, result: PlanResult) -> dict[str, str]:
    """핵심직책별 상태. vacancies = [(직책, 공종)], booked_roles = 이미 확정된 직책, designated = 직책 → 사번(사용자 지정).
    이력만으로 자동 부여하지 않고, 한 사람은 한 직책만(같은 사람이 여러 직책에 지정되면 뒤 직책은 검토 필요)."""
    by = {(p.job, p.person_id): p for p in result.people}
    used: set = set()
    out = {}
    for role, job in vacancies:
        if role in booked_roles:
            out[role] = KR_BOOKED
            continue
        pid = designated.get(role)
        p = by.get((job, pid)) if pid else None
        if p is None:
            out[role] = KR_NONE
        elif pid in used:
            out[role] = KR_REVIEW
        elif p.pick == PLACED:
            out[role] = KR_PICKED if p.state == AVAILABLE else KR_DELAY
        else:
            out[role] = KR_REVIEW
        if pid:
            used.add(pid)
    return out


# ---------------------------------------------------------------- 같은 배치 시나리오 안 프로젝트 간 중복 배치
@dataclass
class Placement:
    """배치 시나리오 안 배치 예정 한 건(절대 월 → 요청 투입률)."""
    project_id: str
    job: str
    person_id: str
    seq: int
    rates: dict                    # 절대 월 → 투입률(0~1)


def prior_load(placements: list[Placement], project_id: str, person_id: str, seq: int, proj_start: int, months: int) -> np.ndarray:
    """이 프로젝트보다 먼저(선택 순서) 배치 예정으로 잡힌 다른 프로젝트 투입률(프로젝트 월 배열).
    먼저 잡은 배치가 우선이라, 같은 사람이 두 프로젝트에 겹치면 뒤에 잡은 쪽 확보에서 겹친 만큼 빠진다(중복 집계 방지)."""
    out = np.zeros(months)
    for pl in placements:
        if pl.person_id != person_id or pl.project_id == project_id or pl.seq >= seq:
            continue
        for m, r in pl.rates.items():
            i = m - proj_start
            if 0 <= i < months:
                out[i] += r
    return out


def overlaps(placements: list[Placement], base_load: dict | None = None) -> list[dict]:
    """같은 사람이 여러 프로젝트에 배치 예정이고 월별 합산 투입률(기존 투입 포함)이 100%를 넘는 경우.
    반환 항목: person_id, projects, period(시작월, 종료월), rates(프로젝트 → 최대 투입률), total(최대 합산), excess(최대 초과)."""
    base_load = base_load or {}
    by: dict[str, list[Placement]] = {}
    for pl in placements:
        by.setdefault(pl.person_id, []).append(pl)
    out = []
    for pid, pls in by.items():
        if len({p.project_id for p in pls}) < 2:
            continue
        months = sorted({m for p in pls for m in p.rates})
        over = []
        for m in months:
            tot = sum(p.rates.get(m, 0.0) for p in pls) + base_load.get(pid, {}).get(m, 0.0)
            on = [p for p in pls if p.rates.get(m, 0.0) > EPS]
            if len({p.project_id for p in on}) >= 2 and tot > 1.0 + EPS:
                over.append((m, tot))
        if over:
            projs = sorted({p.project_id for p in pls if any(p.rates.get(m, 0) > EPS for m, _ in over)})
            out.append(dict(person_id=pid, projects=projs, period=(over[0][0], over[-1][0]),
                            rates={p.project_id: max((p.rates.get(m, 0.0) for m, _ in over), default=0.0) for p in pls
                                   if p.project_id in projs},
                            total=max(t for _, t in over), excess=max(t for _, t in over) - 1.0, months=len(over)))
    return out
