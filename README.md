# 프로젝트 인력운영 시스템 (Project Staffing System)

EPC 프로젝트 본부의 인사담당자·경영진이 **유사경험 인력을 찾아 배치하고, 6개월 안의 인력 수급을 점검**하는 Streamlit 웹앱입니다.
피플애널리틱스 기말 개인프로젝트 결과물이며, 분석 결과는 앱의 **분석 › 분석 결과** 화면에서, 사용법은 **도움말 › 사용 설명서** 화면에서 볼 수 있습니다.

> **모든 데이터는 이 과제를 위해 만든 가상데이터입니다.** 프로젝트명·발주처·인력 이름·투입·일정·규모·성과는 규칙과 고정 시드로 만든 값이며
> 실제 기업·프로젝트·인물과 무관합니다. 인력 사진은 사번으로 정해지는 SVG 일러스트입니다(실제 인물 사진 아님).

## 실무질문

1. 비슷한 프로젝트 경험(상품·발주처·지역)이 있는 인력을 더 많이 투입하면 프로젝트 원가 성과(CPI)가 좋아지는가?
2. 그렇다면 예정 프로젝트에 그런 인력을 적기에 찾아 배치하고, 모자라는 직무를 미리 알 수 있는가?

## 화면 (왼쪽 메뉴)

| 구역 | 화면 | 하는 일 |
|---|---|---|
| 인력 찾기 | 신규 프로젝트 추천 | 예정 프로젝트를 고르면 공종별 요청 인원·투입 계획(S-curve)과 유사경험 후보를 보여 주고, 후보를 골라 확보 M/M·충원율을 점검 |
| | 경험 조건 검색 | 상품·발주처·지역·공종 경험으로 인력 검색 |
| 현황판 | 프로젝트 현황판 | 종료·진행·예정 프로젝트 상태·일정·투입 |
| | 인력 현황판 (› 핵심 인력, 장기 인력) | 직무별 가동률·가용 인력·Demob 예정, 핵심직책 승계 후보, 장기 연속 투입자 순환 |
| 수급·채용 | 인력 수급·채용 검토 | 6개월 소요 대비 가용을 직무별로 비교하고 경력 채용 검토 요청서 초안(CSV) 작성 |
| 분석 | 분석 결과 | 1부 가설 검증(통제 회귀·강건성·검출력 모의 실험)과 2부 추천 백테스트 |
| 도움말 | 사용 설명서 | 화면별 사용 순서·화면 구성·알아둘 점(탭), 업무별 시작 순서, 용어, 자주 묻는 질문, 사용 원칙 |

## 로컬 실행

```
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\streamlit.exe run app.py
.venv\Scripts\python.exe -m unittest discover -s tests        # 테스트
```

## 분석 재현 (src, 시드 고정)

```
python src/01_generate_data.py     # 1부 가상데이터 생성(효과 시나리오 봉인)
python src/02_part1_analysis.py    # 프로젝트 군집화, 군집 안 비교, 통제 회귀(HC3), 탐색 분석 → output/part1_results.md
python src/03_simulation.py        # 시나리오 3개 × 1,000회 검출력 모의 실험, 봉인 공개 → output/part1_simulation.md
python src/04_person_clusters.py   # 직군별 인력 군집화 → output/person_clusters.md
python src/05_backtest.py          # 2부 추천 백테스트 → output/part2_backtest.md
python src/06_power_by_n.py        # 보충: 표본 크기별(80·135·190·300건) 검출률 모의 실험 → output/part1_power_by_n.md
python src/ops_data.py             # 2부 운영 데이터(기준월 2026-12) → data_ops/
```

## 폴더

- `app.py` 메뉴 · `ui/` 화면 · `src/` 데이터 생성·분석·추천·인력 확보 산정 로직
- `data/` 1부 분석 데이터 · `data_ops/` 2부 운영 데이터 · `output/` 분석 결과 · `docs/` 지표 정의·변경 기록·테스트 보고
- `static/fonts/` Pretendard (SIL Open Font License 1.1, `Pretendard-LICENSE.txt`)

## 사용 원칙

추천과 수급 판정은 의사결정 보조 정보입니다. 최종 배치·채용 판단은 담당자가 하며, 인력 유형·점수는 능력 순위가 아니고 후보 제외에 쓰지 않습니다.
