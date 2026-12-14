"""인력 표시용 가상 이름·사진(일러스트) — 2026-12-14 사용자 요청: "사번에 가상 이름을 넣고, 검색 결과 팝업 이력에 사진도".

- 이름: 흔한 성·이름 음절로 만든 가상 이름(1,700명 모두 다름, 시드 고정). 실제 인물과 무관하다.
- 사진: 실제 얼굴 사진이 아니라 사번으로 정해지는 SVG 얼굴 일러스트다(피부·머리·옷·안경이 사람마다 다르고 늘 같다).
  실제 인물 사진이나 외부 서비스 얼굴 사진은 가상 직원에게 남의 얼굴을 붙이는 일이 돼 쓰지 않는다(AI 활용·윤리).
- 이름·사진·성별(그림 모양용)은 **화면 표시에만** 쓴다. 추천 점수·수급 계산·1부 분석에는 쓰지 않는다.

data_ops/person_profiles.csv(person_id, name, look)를 만든다. look = 그림 모양(m 남·f 여, 이름과 맞춤).
실행: src 폴더에서 `python person_profiles.py` (data_ops/people.csv를 읽음, 다른 데이터는 바꾸지 않음).
"""
from __future__ import annotations

import base64
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data_ops" / "person_profiles.csv"
SEED = 20261214
AS_OF = 2026 * 12 + 11            # 2026-12 (recommender.to_month와 같은 셈)

# 성: 흔한 성 위주(비중은 대략적인 값)
SURNAMES = [("김", 21), ("이", 15), ("박", 8.5), ("최", 4.7), ("정", 4.4), ("강", 2.4), ("조", 2.1), ("윤", 2.1), ("장", 2.0),
            ("임", 1.7), ("한", 1.5), ("오", 1.5), ("서", 1.5), ("신", 1.5), ("권", 1.4), ("황", 1.4), ("안", 1.4), ("송", 1.4),
            ("류", 1.2), ("전", 1.1), ("홍", 1.1), ("고", 0.9), ("문", 0.9), ("양", 0.9), ("손", 0.9), ("배", 0.8), ("백", 0.8),
            ("허", 0.6), ("유", 0.6), ("남", 0.5), ("심", 0.5), ("노", 0.5), ("하", 0.5), ("곽", 0.4), ("성", 0.4), ("차", 0.4),
            ("주", 0.4), ("우", 0.4), ("구", 0.4), ("민", 0.3), ("진", 0.3), ("나", 0.3), ("지", 0.3), ("엄", 0.3), ("채", 0.2),
            ("원", 0.2), ("천", 0.2), ("방", 0.2), ("공", 0.2), ("현", 0.2)]
MALE = ("민수 성호 영수 정훈 상현 준호 지훈 현우 동현 재훈 성민 진우 승현 태현 민재 도현 우진 성진 영호 종민 기현 재원 형준 상우 "
        "광수 정호 경민 준영 태호 용준 승우 민석 동욱 현석 재민 진호 대현 영진 성훈 지환 동훈 정민 창민 석진 병철 상훈 인호 경수 "
        "재석 원석 준혁 시우 건우 윤호 주원 세훈 형석 기태 영철 문수 태윤 한결 규현 상민 진혁 승민 재형 용호 철민 대호").split()
FEMALE = ("지은 수진 민정 은영 혜진 지현 서연 유진 소영 미경 선영 지영 은지 현정 수연 보람 다은 예진 하은 지원 민지 은정 혜원 "
          "슬기 정은 나연 윤정 수빈 주희 세영 가영 아름 지혜 유나 은비 소연 미진 효정 진아 서윤 채원 예린 지수 연주 혜린").split()
FEMALE_SHARE = {"사업": 0.20, "공사": 0.07, "설계": 0.25}     # 그림·이름 성별 비중(직군별, 가정값)


def build(people: pd.DataFrame | None = None, seed: int = SEED) -> pd.DataFrame:
    """사람마다 겹치지 않는 가상 이름과 그림 모양(m/f). 같은 시드면 늘 같은 결과."""
    if people is None:
        people = pd.read_csv(ROOT / "data_ops" / "people.csv")
    rng = np.random.default_rng(seed)
    sur = [s for s, _ in SURNAMES]
    w = np.array([x for _, x in SURNAMES], float)
    w /= w.sum()
    used, rows = set(), []
    for pid, grp in zip(people["person_id"], people["group"]):
        look = "f" if rng.random() < FEMALE_SHARE.get(grp, 0.15) else "m"
        pool = FEMALE if look == "f" else MALE
        while True:
            nm = sur[rng.choice(len(sur), p=w)] + pool[rng.integers(len(pool))]
            if nm not in used:
                used.add(nm)
                break
        rows.append((pid, nm, look))
    return pd.DataFrame(rows, columns=["person_id", "name", "look"])


def load(path: Path = OUT) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str)


# ------------------------------------------------------------------ 사진(얼굴 일러스트, SVG)
BG = ["#E7EEF9", "#E8F3EE", "#F5EEE4", "#EFEAF6", "#ECEFF3", "#F6ECEC"]
SKIN = [("#F6D9C2", "#E9C4A8"), ("#F1CFB2", "#E2B898"), ("#EBC3A2", "#D9AC88"), ("#E0B691", "#CC9D78")]   # (얼굴, 목 그늘)
HAIR = ["#1E1916", "#2A221D", "#3A2D24", "#252220"]
GRAY_HAIR = ["#8E8B87", "#6F6B67"]
SHIRT = {"사업": ["#2F4A7A", "#3E4652", "#36415A", "#4B5563"],       # 정장
         "공사": ["#2F5D8A", "#45607A", "#5A6B4E", "#3F4D63"],       # 작업복
         "설계": ["#4C78B5", "#7D8794", "#3E7C86", "#5B6E9E"]}       # 셔츠

M_HAIR = [
    "M21.3 27 C20.5 16 26 12.5 32.5 12.5 C39 12.5 44 16.5 42.7 27 C41.5 21.5 38 19 33 19.5 C28 19 23.5 21 21.3 27 Z",
    "M21.3 27 C20 15 27 12 33 12.3 C40 12.5 44.5 17 42.7 26 C40 20 36 18.5 30 19.5 C26.5 20.2 23 22.5 21.3 27 Z",
    "M21.6 25 C21 15.5 26.5 13 32 13 C38 13 43 15.5 42.4 25 C41 20.5 37.5 18.2 32 18.2 C26.5 18.2 23 20.5 21.6 25 Z",
]
F_BACK = [
    "M19.5 28 C19 15 25 11.5 32 11.5 C39 11.5 45 15 44.5 28 L45.5 47 C42 48.5 38.5 48 36.5 46.5 L27.5 46.5 C25.5 48 22 48.5 18.5 47 Z",
    "M19.8 27 C19.5 15 25.5 11.8 32 11.8 C38.5 11.8 44.5 15 44.2 27 L44.6 38.6 C42.6 40.2 40.6 40.2 39.6 38.6 L24.4 38.6 C23.4 40.2 21.4 40.2 19.4 38.6 Z",
]
F_FRONT = [
    "M21 28 C20 16 26 12.5 32 12.5 C38.5 12.5 44 16 43 28 C41 22 37 19.5 31 20 C27 20.5 24 23 21 28 Z",
    "M21 27 C20.5 15.5 26 12.8 32 12.8 C38 12.8 43.5 15.5 43 27 C40.5 23.5 38 21.5 35 20.2 C33 22.5 27 23.5 21 27 Z",
]


def _h(pid: str) -> int:
    return int(hashlib.md5(pid.encode("utf-8")).hexdigest(), 16)


def avatar_svg(pid: str, look: str = "m", group: str = "사업", older: bool = False) -> str:
    """사번으로 정해지는 얼굴 일러스트(64×64 SVG 문자열). older=True면 일부는 흰머리."""
    h = _h(pid)
    pick = lambda seq, s: seq[(h >> s) % len(seq)]  # noqa: E731
    bg, (skin, shade) = pick(BG, 0), pick(SKIN, 5)
    hair = pick(GRAY_HAIR, 12) if older and (h >> 15) % 3 == 0 else pick(HAIR, 17)
    shirt = pick(SHIRT.get(group, SHIRT["사업"]), 9)
    glasses = (h >> 21) % 4 == 0
    if look == "f":
        back = f'<path d="{pick(F_BACK, 24)}" fill="{hair}"/>'
        front = f'<path d="{pick(F_FRONT, 26)}" fill="{hair}"/>'
    else:
        back, front = "", f'<path d="{pick(M_HAIR, 24)}" fill="{hair}"/>'
    gl = ('<g fill="none" stroke="#3B3B3B" stroke-width="1.1"><circle cx="28" cy="29" r="3.3"/>'
          '<circle cx="36" cy="29" r="3.3"/><path d="M31.3 29h1.4"/></g>') if glasses else ""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">'
        f'<rect width="64" height="64" rx="12" fill="{bg}"/>{back}'
        f'<path d="M8 64C8 50.5 18 44.5 32 44.5S56 50.5 56 64Z" fill="{shirt}"/>'
        f'<path d="M27 36h10v8.5q-5 3.5-10 0Z" fill="{shade}"/>'
        '<path d="M26.6 45 32 51.5 37.4 45" fill="none" stroke="#FFFFFF" stroke-width="1.8" stroke-linejoin="round" opacity=".9"/>'
        f'<ellipse cx="21.6" cy="29" rx="2.2" ry="3" fill="{skin}"/><ellipse cx="42.4" cy="29" rx="2.2" ry="3" fill="{skin}"/>'
        f'<ellipse cx="32" cy="28" rx="10.5" ry="12.5" fill="{skin}"/>{front}'
        '<ellipse cx="28" cy="29" rx="1.15" ry="1.35" fill="#2A211C"/><ellipse cx="36" cy="29" rx="1.15" ry="1.35" fill="#2A211C"/>'
        f'<path d="M26.2 25.8q1.9-1 3.8 0M34 25.8q1.9-1 3.8 0" fill="none" stroke="{hair}" stroke-width="1" stroke-linecap="round"/>'
        '<path d="M29.6 34.4q2.4 1.7 4.8 0" fill="none" stroke="#9A5B4A" stroke-width="1.2" stroke-linecap="round"/>'
        f'{gl}</svg>')


def avatar_uri(pid: str, look: str = "m", group: str = "사업", older: bool = False) -> str:
    """<img src>에 바로 넣는 data URI."""
    return "data:image/svg+xml;base64," + base64.b64encode(avatar_svg(pid, look, group, older).encode("utf-8")).decode("ascii")


def is_older(hire_month: float, pre_career_years: float, as_of: int = AS_OF) -> bool:
    """대략 경력 25년 이상(입사 전 경력 포함)이면 '나이 든 편'으로 보고 일부에 흰머리를 그린다(그림용)."""
    yrs = (as_of - float(hire_month)) / 12 + float(pre_career_years or 0)
    return yrs >= 25


if __name__ == "__main__":
    df = build()
    assert df["name"].is_unique and len(df) == len(pd.read_csv(ROOT / "data_ops" / "people.csv"))
    df.to_csv(OUT, index=False, encoding="utf-8-sig")
    print("saved", OUT, len(df), "명, 여", int((df["look"] == "f").sum()))
