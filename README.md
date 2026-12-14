# 화성시 맥도날드 입지 보고 서비스

경기도 화성시의 **주소나 위경도**를 넣으면, 그 자리에 맥도날드를 열기 좋은지 **등급(A~D)과 근거**를 담은 입지 보고서를 PDF·HTML·JSON으로 돌려주는 FastAPI 서비스입니다.

- 공공데이터(인구 격자, 토지특성, 용도지역, 상가정보, 인허가, 도로 등)를 미리 가공해 `app/data/`에 넣어 두었습니다. 그래서 **인터넷 없이** 동작합니다.
- 점수식은 법규 탈락 검사 → 12개 지표의 백분위 → AHP 가중 평균 → 화성시 음식점 자리 대비 등급 순서입니다. 모든 숫자는 매뉴얼의 수식으로 다시 계산할 수 있습니다.
- 기존 버거 프랜차이즈 매장을 얼마나 잘 골라내는지로 점수식을 검증했습니다 (AUROC 0.97).

> 수업 프로젝트로 만든 가상 분석입니다. 한국맥도날드와 관계가 없고, 실제 출점 판단에 쓰면 안 됩니다.

<p align="center"><img src="docs/report_sample.png" width="480" alt="입지 보고서 첫 쪽 예시"></p>

## 빠르게 실행하기

```bash
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 6000
```

브라우저에서 `http://localhost:6000/` 를 열면 콘솔 화면이 나옵니다. 주소를 넣으면 등급과 보고서 링크가 나오고, `/#map`은 지도 화면, `/#api`는 API 안내입니다.

- PDF는 WeasyPrint로 만들기 때문에 시스템에 **Pango**가 있어야 합니다 (Debian/Ubuntu: `apt install libpango-1.0-0 libpangoft2-1.0-0`).
- 서버가 `core` 자료를 읽는 데 메모리 약 1.1GB를 씁니다.

## API

| 요청 | 돌려주는 것 |
|---|---|
| `GET /` | 콘솔 · 지도 · API 안내 화면 |
| `GET /manual` | 매뉴얼 PDF: 데이터 출처, 수식, 가중치, 검증, 한계 (`?format=html`) |
| `GET /report/address?q=경기도 화성시 효행구 효행로 269` | 주소 → 좌표로 바꾼 뒤 분석한 보고서 PDF (`&format=html`·`json`) |
| `GET /report/coord?lat=37.2055&lon=127.0372` | 위경도를 **가장 가까운 상가 주소**로 바꿔 분석한 보고서. 바꾼 주소와 거리를 함께 표시합니다. |
| `GET /<주소 또는 위도,경도>` | 링크 뒤에 바로 붙여도 보고서를 돌려줍니다. |

화성시 밖이거나, 찾을 수 없는 주소이거나, 값이 잘못되면 `400 {"detail": "이유"}` 를 돌려줍니다.

```bash
curl -s "http://localhost:6000/report/address?q=경기도 화성시 동탄구 동탄순환대로 127-9&format=json" | python -m json.tool | head
```

<details>
<summary>리버스 프록시 뒤에서 한글 경로가 400 이 될 때</summary>

일부 프록시는 경로의 `%` 인코딩을 풀어서 넘깁니다. 그러면 uvicorn 이 한글·공백 경로를 거부합니다.
`cd app && python serve.py [포트]` 로 띄우면 요청 줄을 다시 인코딩한 뒤 앱에 넘깁니다.
</details>

## 점수 방법

| 단계 | 내용 |
|---|---|
| 0. 탈락 검사 | 용도지역, 개발제한구역, 농업진흥구역, 건축할 수 없는 지목(도로·공원·학교용지 등)이면 등급 **X** |
| 1. 지표 12개 | **상권 6개**: 3km·1km 인구, 3km 인구 증가, 1km 종사자, 500m 점포 수, 500m 버스정류장 수<br>**부지 6개**: 도로 접면, 큰길까지 거리, 교차로까지 거리, 대지 면적, 모양, 경사 |
| 2. 백분위 | 각 지표를 화성시의 출점 가능 필지 20,000곳과 비교해 0~100 점으로 바꿉니다. |
| 3. AHP 가중치 | 상권은 두 층(거주 수요·직장 수요·집객) 구조입니다. 근거 관점 3개의 기하평균을 썼고, 모든 일관성 비율(CR)이 0.1 미만입니다. 상권 0.5575 : 부지 0.4425 |
| 4. 등급 | 화성시에서 영업 중인 음식점 자리 5,000곳과 비교한 백분위로 정합니다: 상위 10% **A**, 30% **B**, 60% **C**, 나머지 **D**. 화성 전역 백분위도 함께 표시합니다. |
| 5. 조정 | DT 조건(대지 300평, 소로 이상 접면)에 못 미치는 경우, 기존 맥도날드와 1km 상권이 겹치는 경우(주의 10% · 경고 21%), 계획관리지역인 경우 등급을 조정합니다. |

자세한 수식과 가중치표는 [`outputs/manual_sample.pdf`](outputs/manual_sample.pdf)와 [`docs/AHP_검토표.html`](docs/AHP_검토표.html)에 있습니다.

## 검증

| 검증 | 결과 |
|---|---|
| V1 화성 버거 프랜차이즈 76곳 vs 무작위 출점 가능 필지 | AUROC **0.971** |
| V1b 같은 매장 vs 영업 중 음식점 자리 5,000곳 | AUROC **0.837** |
| V2 경기 남부 맥도날드 28곳 상권 vs 사람이 사는 격자 | AUROC **0.829** |
| V5 가중치를 ±20% 무작위로 바꾸기 500회 | 순위 상관 ≥ **0.997** |
| V8 자기잠식 기준 (기존 맥도날드 35곳끼리 상권 겹침) | 주의 10% · 경고 21% |
| V9 버거 경쟁점 감점 여부 | 경쟁점 수와 폐업 사이에 관계가 없습니다 (p = 0.31). 그래서 감점하지 않습니다. |
| V3 음식점 3년 생존 | AUROC 0.46~0.57로 생존을 구분하지 못합니다. 한계로 보고했습니다. |

검증 결과는 `app/data/validation.json`과 `data/results/`에 있고, `scripts/06_validate.py`로 다시 만듭니다.

## 폴더 구조

```
.
├─ main.py                  # 루트 진입점 (app/main.py 를 불러옴)
├─ requirements.txt
├─ app/
│  ├─ main.py               # FastAPI 라우트
│  ├─ core.py               # 탈락 검사·지표·점수·등급
│  ├─ geo.py                # 주소 ↔ 좌표, 필지 찾기, 화성시 판정
│  ├─ report.py             # 보고서·매뉴얼 HTML/PDF
│  ├─ config.json           # 반경·가중치·기준값 (모델 버전)
│  ├─ data/                 # 서비스가 읽는 가공 자료 (scripts/04 결과)
│  ├─ static/               # 화면, Leaflet, Pretendard 글꼴
│  ├─ serve.py              # 프록시용 실행기
│  └─ tests/                # pytest 32개
├─ scripts/                 # 원자료 → 가공 → 서비스 자료 → 검증 재현 순서
├─ data/
│  ├─ DATA_SOURCES.md       # 자료 출처·기준 시점·수집일
│  ├─ raw_manifest.csv      # 원자료 파일별 크기·SHA-256
│  ├─ ahp_judgments.json    # AHP 쌍대비교 응답과 사전 채택 기준
│  └─ results/              # 검증·모델 비교 결과
├─ outputs/                 # 매뉴얼·보고서 예시 PDF, 예시 후보지 결과
└─ docs/                    # AHP 검토표, 참고문헌
```

## 테스트

```bash
cd app && python -m pytest -q
```

## 데이터 다시 만들기

1. `data/DATA_SOURCES.md` 목록대로 원자료를 `data/raw/` 에 받습니다.
   - `python scripts/01_download.py` 가 바로 받을 수 있는 자료를 받습니다.
   - vworld, SGIS, 도로명주소, 농업진흥지역도는 로그인이나 신청이 필요해 직접 받아야 합니다.
2. 인허가 API 를 쓰려면 `env.example.txt` 를 `env.txt` 로 복사하고 공공데이터포털 키를 넣은 뒤 `python scripts/02_fetch_permits.py` 를 실행합니다. `env.txt` 는 커밋되지 않습니다.
3. 나머지 스크립트를 순서대로 실행합니다.

```bash
python scripts/00_manifest.py          # 원자료 해시 확인
python scripts/03_preprocess.py        # 원자료 → data/processed
python scripts/04_build_app_data.py    # → app/data  (--check: 다시 만들어 기존과 같은지 비교)
python scripts/05_reference.py         # 백분위 기준 집합
python scripts/06_validate.py          # 검증 V1~V9
python scripts/09_ahp_review.py        # AHP 가중치 검토
python scripts/12_model_variants.py    # 구조 대안 비교
python scripts/13_ahp_select.py        # AHP 후보 30개 비교·채택
python scripts/07_candidates.py data/candidates_example.csv   # 예시 후보지 일괄 보고서
```

전처리 스크립트에는 `pyproj`, `pyshp`, `osmium`, `openpyxl`, `scikit-learn`, `statsmodels`, `fonttools` 가 더 필요합니다.

## 데이터 출처와 라이선스

전체 목록은 [`data/DATA_SOURCES.md`](data/DATA_SOURCES.md)에 있습니다. 주요 출처는 다음과 같습니다.

- 통계청 SGIS 100m 격자 통계, 읍면동 경계
- 국토교통부 토지특성정보, 개발제한구역 (vworld)
- 한국농어촌공사 농업진흥지역도
- 행정안전부 도로명주소 위치정보요약DB, 음식점 인허가, 주민등록 인구
- 소상공인시장진흥공단 상가(상권)정보
- 국토교통부 버스정류장
- 화성시 스마트교차로 교통량
- 경기도 유동인구 (공공데이터포털)
- 행정동 경계: [vuski/admdongkor](https://github.com/vuski/admdongkor) (CC BY 4.0)
- 도로: © [OpenStreetMap](https://www.openstreetmap.org/copyright) 기여자 (ODbL)
- 글꼴: Pretendard (SIL OFL 1.1, `app/static/fonts/LICENSE.txt`)
- 지도: Leaflet 1.9.4 (BSD-2)
