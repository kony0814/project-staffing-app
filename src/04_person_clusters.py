"""04 인력 군집화 (직군별 k-means).

2025년 말 기준 경험 프로필(경험 폭·집중도·수행 프로젝트 수·경력·핵심 직책 경험·최근성)로 직군마다
인력을 묶고, 공통 이름(리더형·범용형·전문형·성장형·균형형·미투입·대기형)을 붙인다. 유형은 능력 순위가 아니다.
"""
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from common import DATA, END_MONTH, OUT

FEATURES = {"수행 프로젝트 수": "n_projects", "상품 경험 폭": "product_breadth",
            "발주처·지역 경험 폭": "context_breadth", "상품 집중도": "concentration",
            "경력연수": "tenure", "핵심 직책 경험": "key_role", "최근 투입 후 경과(월)": "recency"}
K_RANGE = {"사업": [3], "공사": [3, 4, 5], "설계": [3, 4]}


def profiles(people, a, projects):
    a = a.merge(projects[["project_id", "product", "client", "region"]], on="project_id")
    g = a.groupby("person_id")
    f = pd.DataFrame({
        "n_projects": g.project_id.nunique(),
        "product_breadth": g["product"].nunique(),
        "context_breadth": g.client.nunique() + g.region.nunique(),
        "concentration": g["product"].agg(lambda x: (x.value_counts(normalize=True) ** 2).sum()),
        "key_role": g.key_role.agg(lambda x: float((x != "").any())),
        "recency": g.end_month.max().map(lambda m: min(max(END_MONTH - m, 0), 60)),
    })
    f = people.set_index("person_id")[["group", "job", "hire_month", "pre_career_years"]].join(f)
    f = f.fillna({"n_projects": 0, "product_breadth": 0, "context_breadth": 0, "concentration": 0,
                  "key_role": 0, "recency": 60})
    f["tenure"] = (END_MONTH - f.hire_month) / 12 + f.pre_career_years
    return f


def name_clusters(centers):
    """군집 중심(원래 단위)의 여러 특성을 함께 보고 공통 유형 이름을 붙인다.

    프로젝트 수가 적으면 상품 집중도가 저절로 높아지므로, 전문형은 수행 프로젝트가 3개 이상일 때만 붙인다.
    """
    names = {}
    for c, r in centers.iterrows():
        if r.key_role >= 0.3:
            name = "리더형"
        elif r.recency >= 18:
            name = "미투입·대기형"
        elif r.tenure < 10 and r.n_projects < 3:
            name = "성장형"
        elif r.concentration >= 0.5 and r.n_projects >= 3:
            name = "전문형"
        elif r.context_breadth >= 7:
            name = "범용형"
        else:
            name = "균형형"
        dup = sum(n.startswith(name) for n in names.values())
        names[c] = name if dup == 0 else f"{name} {dup + 1}"
    return names


def main():
    people = pd.read_csv(DATA / "people.csv")
    a = pd.read_csv(DATA / "assignments.csv", keep_default_na=False)
    projects = pd.read_csv(DATA / "projects.csv")
    f = profiles(people, a, projects)
    cols = list(FEATURES.values())
    lines = ["# 인력 군집화 결과 (직군별 k-means, 2025년 말 기준)", "",
             "유형은 경험의 모양을 나타낼 뿐 능력 순위가 아니며, 후보 제외에 쓰지 않는다. "
             "성별·나이 등 업무와 무관한 속성은 넣지 않았다.", ""]
    out = []
    for group, ks in K_RANGE.items():
        g = f[f.group == group]
        Xs = StandardScaler().fit_transform(g[cols])
        fits = []
        for k in ks:
            km = KMeans(n_clusters=k, n_init=20, random_state=0).fit(Xs)
            fits.append((silhouette_score(Xs, km.labels_), k, km))
        sil, k, km = max(fits, key=lambda t: t[0])
        lab = pd.Series(km.labels_, index=g.index)
        centers = g[cols].groupby(lab).mean()
        names = name_clusters(centers)
        g = g.assign(type=lab.map(names))
        out.append(g)
        prof = g.groupby("type")[cols].mean().rename(columns={v: k_ for k_, v in FEATURES.items()})
        prof.insert(0, "인원", g.type.value_counts())
        tried = ", ".join(f"k={kk}: {s:.3f}" for s, kk, _ in fits)
        lines += [f"## {group} ({len(g)}명) — {k}개 유형 (실루엣 {tried})", "",
                  "| 유형 | " + " | ".join(prof.columns) + " |", "|---|" + "---|" * len(prof.columns)]
        for t, r in prof.iterrows():
            lines.append(f"| {t} | " + " | ".join(f"{v:.0f}" if c == "인원" else f"{v:.2f}"
                                                  for c, v in r.items()) + " |")
        lines.append("")
    types = pd.concat(out)
    types[["group", "job", "type"] + cols].to_csv(DATA / "person_types.csv", encoding="utf-8-sig")
    (OUT / "person_clusters.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
