"""인력 관리 두 화면(핵심 인력 관리 · 장기 인력 순환)이 함께 쓰는 후보 표 행(이름·사진 팝업).

팝업 칸(ui/cand_table.py)이 쓰는 값: id·name·photo·status·status_tone·job·role·long·avail_from·avail_note·run_months·key_roles·n_projects·exp.
exp는 최근 투입 이력 4건([프로젝트, 직책, 0, 기간] — 일치 표시는 쓰지 않음).
"""
from __future__ import annotations

import pandas as pd

from ui import common as C
from ui.common import ov

STATUS_TONE = {ov.ST_IDLE: "ok", ov.ST_RET: "soon"}       # 가용 인력 초록, Demob 예정 주황, 그 외 회색
FOOT = "사진은 가상 일러스트입니다."


def recent_exp(data, names: dict, as_of: int) -> dict:
    """사람별 최근 투입 이력 4건(시작 늦은 순)."""
    r = (data.assignments[data.assignments["start_month"] <= as_of].sort_values(["person_id", "start_month"], ascending=[True, False])
         .groupby("person_id").head(4))
    return {pid: [[str(names.get(x.project_id, x.project_id)), str(x.role), 0, f"{C.month_label(x.start_month)}~{C.month_label(x.end_month)}"]
                  for x in g.itertuples()] for pid, g in r.groupby("person_id")}


def base_row(pid: str, P: pd.DataFrame, pname: dict, exp: dict) -> dict:
    """한 사람의 표·팝업 기본 값. P = person_status를 person_id로 색인한 표."""
    p = P.loc[pid]
    cur = p["cur_project"] if isinstance(p["cur_project"], str) else ""
    nxt = p["next_project"] if isinstance(p["next_project"], str) else ""
    return {"id": pid, "name": pname.get(pid, ""), "photo": C.photo_uri(pid), "job": str(p["job"]),
            "role": "" if pd.isna(p["role"]) else str(p["role"]), "status": str(p["status"]), "status_tone": STATUS_TONE.get(p["status"], ""),
            "avail_from": "" if pd.isna(p["available_from"]) else C.month_label(p["available_from"]),
            "avail_note": f"현재 {cur}" if cur else "현재 미배치",
            "run_months": None if pd.isna(p["run_months"]) else int(p["run_months"]), "long": bool(p["long_flag"]),
            "key_roles": str(p["key_roles"] or ""), "n_projects": int(p["n_projects"]), "exp": exp.get(pid, []),
            "run": "" if pd.isna(p["run_months"]) else f"{int(p['run_months'])}개월",
            "cur": cur, "end": "" if pd.isna(p["cur_end"]) else C.month_label(p["cur_end"]),
            # 시작월을 앞에: 이름이 길어 칸 끝이 '…'로 잘려도 언제 시작하는지는 보인다
            "next": f"{C.month_label(p['next_start'])}~ {nxt}" if nxt else ""}
