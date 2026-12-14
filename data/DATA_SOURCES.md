# 데이터 목록 (출처·기준 시점·수집일·가공)

수집일은 한국 시간(KST) 기준이다. 원자료는 `data/raw/`, 가공본은 `data/processed/`에 둔다.
재현 순서: (사람이 받는 자료를 `data/raw/`에 둔 뒤) `python scripts/01_download.py` → `02_fetch_permits.py` → `03_preprocess.py` → `04_build_app_data.py` → `05_reference.py` → `06_validate.py` → `09_ahp_review.py`

## A. 사람이 로그인·신청해서 받은 자료

| 자료 | 제공기관 · 입수 경로 | 기준 시점 | 수집일 | 원자료 파일 | 좌표계 | 쓰는 곳 |
|---|---|---|---|---|---|---|
| 토지특성정보 (만세·효행·병점·동탄구) | 국토교통부 · vworld 공간정보 다운로드 "토지특성정보" (구별 SHP) | 2026-11-20 | 2026-12-04 | `vworld/토지특성/AL_D194_4159x_20261120_*.zip` | EPSG:5186 | 필지 면적·용도지역·도로접면·형상·경사·공시지가 |
| 연속지적도 (4개 구) | 국토교통부 · vworld "연속지적도" | 2026-11 | 2026-12-04 | `vworld/연속지적도/LSMD_CONT_LDREG_경기_화성시_*.zip` | EPSG:5186 | 지번 → 필지 찾기 |
| 개발제한구역 | 국토교통부 · vworld "개발제한구역" (경기) | 2026-11 | 2026-12-04 | `vworld/개발제한구역/LSMD_CONT_UD801_경기.zip` | EPSG:5186 | 탈락 검사 |
| 산업단지 경계 | 국토교통부 · vworld "산업단지" (경기) | 2026-11 | 2026-12-04 | `vworld/산업단지/LSMD_CONT_UH101_경기.zip` | EPSG:5186 | 직장인 수요(집객) |
| 농업진흥지역도 | 한국농어촌공사 · 공공데이터포털 "농업진흥지역도" | 2025-12-31 | 2026-12-04 | `agri/한국농어촌공사_농업진흥지역도_20251231.zip` | EPSG:5186 | 탈락 검사 (코드 UEA110 진흥구역 / UEA120 보호구역) |
| 도로명주소 위치정보요약DB (전체분) | 행정안전부 · business.juso.go.kr 주소정보 다운로드 | 2026-11 | 2026-12-07 | `juso/202611_위치정보요약DB_전체분.zip` (경기 파일만 사용) | EPSG:5179 | 도로명주소 → 좌표 |
| SGIS 격자 통계 100m·500m (인구·가구·사업체·종사자, 2019~2024) + 2025 격자 경계 | 국가데이터처 통계지리정보서비스 · sgis.mods.go.kr 자료신청 (다사·다바 도엽) | 각 연도 | 2026-12-04 | `sgis/_census_reqdoc_*.zip`, `sgis/_grid_border_*.zip` | EPSG:5179 | 상권 인구·세대·직장인, 인구 증가 |
| 음식점 인허가 (일반·휴게, 영업·폐업 포함) | 행정안전부 · 공공데이터포털 OpenAPI 15154916·15154921 (키 필요, `scripts/02_fetch_permits.py`) | 수집일 2일 전 | 2026-12-08 | `permits/hwaseong_*.csv` (페이지별 원본 `permits/_pages/`) | EPSG:5174 (Bessel) | 생존 검증, 경쟁점 |

※ SGIS 이용 조건: 출처 표기, 완성 결과물 사본 제출. 2023년 사업체·종사자(11차 산업분류)는 파일에 연도가 `9023`으로 표기되어 2023으로 처리.

| 화성시 경계 (SGIS 읍면동 2025-06-30, 29개 합침) | 통계청 SGIS 읍면동 경계 `bnd_dong_31_2025_2Q` (WGS84 변환·10m 간략화본) | 2025-06-30 | 2026-12-08 | `boundary/hwaseong_boundary_sgis_20250630.geojson` | WGS84 | 화성시 안/밖 판정(400) (수면·간척지 포함) |

## A2. 원자료 무결성
모든 원자료 파일의 크기·SHA-256·행 수는 `data/raw_manifest.csv` (`python scripts/00_manifest.py`). 같은 판을 받았는지 해시로 확인한다.
서비스 자료가 원자료에서 그대로 다시 만들어지는지는 `python scripts/04_build_app_data.py --check` (2026-12-08: 14개 파일 모두 같음).

## B. 서버에서 자동으로 받는 자료 (`scripts/01_download.py`)

| 자료 | 제공기관 · 입수 경로 | 기준 시점 | 수집일 | 원자료 파일 | 쓰는 곳 |
|---|---|---|---|---|---|
| 상가 주소 색인 (화성시 상가 건물 15,002곳) | 소상공인시장진흥공단 상가(상권)정보 2026-09 → `scripts/04` 가 도로명주소별로 묶어 만듦 (좌표 = 점포 좌표 중앙값) | 2026-09-30 | 2026-12-14 | `store/sangga_20260930.zip` (위 상가정보와 같은 파일) | 위경도 입력 → 가장 가까운 상가 주소 (과제 규격) |
| 경기도 유동인구 행정동 단위 집계 2026-08 (통신 기반) | data.go.kr 15128449 (원본 경기데이터드림), 팀원이 원본 `T22_GG_ADMI_FLOWPOP_202608_화성시.csv` 를 행정동·시간·평일/주말 일평균으로 집계 | 2026-08 | 2026-12-10 | `flow/hwaseong_flow_dong_202608.csv` | 보고서 참고 정보(점수 제외): 행정동 10~21시 유동인구·밀도 순위 |
| 행정동 경계 ver20261001 (원본 통계청, CC BY 4.0) | github.com/vuski/admdongkor | 2026-10-01 | 2026-12-08 | `boundary/HangJeongDong_ver20261001.geojson` | 행정동 이름 표시(4개 구·29개 동). 화성시 안/밖 판정은 SGIS 경계 |
| 상가(상권)정보 경기 | 소상공인시장진흥공단 · 공공데이터포털 15083033 | 2026-09-30 | 2026-12-08 | `store/sangga_20260930.zip` | 기존 맥도날드·경쟁 버거·점포 밀도 |
| 행정동 성·연령별 주민등록 인구 | 행정안전부 · 공공데이터포털 15097972 | 2026-11-30 | 2026-12-08 | `population/admdong_pop_age.csv` | 연령 구성(격자에는 연령 없음) |
| 전국 버스정류장 위치 | 국토교통부 · 공공데이터포털 15067528 | 2026-11-09 | 2026-12-08 | `transit/bus_stops.csv` | 대중교통 접근 |
| 청약홈 APT 분양정보 | 한국부동산원 · 공공데이터포털 15101046 | 2025-11-28 | 2026-12-08 | `housing/applyhome_apt_sale.csv` | 입주 예정(미래 수요) |
| 공동주택 단지 식별정보 | 한국부동산원 · 공공데이터포털 15106861 | 2026-08-31 | 2026-12-08 | `housing/apt_complex_id.csv` | 단지 세대수·사용승인일 |
| 화성시 스마트 교통량 | 경기도 화성시 · 공공데이터포털 15161426 | 2026-01~2026-08 측정 (2026-08-19 등록) | 2026-12-08 | `traffic/hwaseong_smart_traffic.csv` | 교차로 교통량 — 203곳 중 71곳만 이름으로 위치 확정 → 점수 제외, 보고서 참고 정보 |
| SGIS 격자 통계 무료판 (1km) | 국가데이터처 · 공공데이터포털 15141768 | 2024 | 2026-12-08 | `sgis/sgis_free_grid_2024_1km_with_codebook.zip` | 항목 코드집(statistics_code.xlsx)만 사용 |
| OpenStreetMap 한국 | Geofabrik (ODbL, 출처 표기 필요) | 2026-12 | 2026-12-08 | `osm/south-korea-latest.osm.pbf` | 큰길(trunk·primary·secondary·4차로+)·큰길 교차로, 교통량 교차로 이름 찾기 |

## C. 확인했지만 쓸 수 없는 자료
- 전국신호등표준데이터(15028198): 화성시 미제출 → 신호교차로는 대체 지표.
- 표준노드링크(its.go.kr)·TMS 교통량(road.re.kr): 서버에서 접속 차단 → OSM으로 대체.

## D. 가공 결과 (`data/processed/`, `scripts/03_preprocess.py`)
| 파일 | 내용 |
|---|---|
| `hwaseong_admdong.geojson` | 화성시 29개 행정동 경계 |
| `grid_100m.parquet`, `grid_500m.parquet` | 화성시+5km 범위 격자 중심 위경도, 연도별 pop/hh/biz/emp |
| `parcels.parquet`, `parcel_rings.npz` | 화성시 모든 필지: 토지특성 + 개발제한·농업진흥/보호·산단 포함 여부(필지 중심점 기준) + 중심 위경도 / 필지 외곽선 |
| `juso_hwaseong.parquet` | 화성시 도로명주소 출입구 좌표 |
| `stores_gyeonggi.parquet` | 경기 전체 상가 (검증용 맥도날드 98곳 포함) |
| `permits_*.parquet` | 화성시 음식점 인허가 + 위경도. 휴게 9,186건(영업 3,556·폐업 5,630, 좌표 8,695 + 주소로 채움 324) / 일반 27,525건(영업 10,198·폐업 17,327, 좌표 25,745 + 주소로 채움 643). `coord_src` 열에 좌표 출처. 맥도날드 좌표는 상가정보와 3~23m 차이로 확인 |
| `bus_stops_aoi.csv`, `admdong_pop_hwaseong.csv`, `apt_*_hwaseong.csv` | 범위·화성시만 자른 보조 자료 |
| `traffic_intersections.csv` | 교차로별 하루 평균 교통량(모든 접근로 합) + 이름으로 찾은 위치(71/203) |

## D2. 서비스 자료 (`app/data/`, `scripts/04~06`)
| 파일 | 내용 |
|---|---|
| `grid_100m.parquet`, `stores_aoi.parquet`, `bus_stops.parquet`, `juso.parquet`, `parcels.parquet`, `parcel_rings.npz` | 위 가공본에서 필요한 열만 |
| `mcdonalds.csv` | 분석 범위 안 맥도날드 35곳 (같은 좌표 중복 제거, DT 여부) |
| `major_roads.npz`, `major_junctions.csv` | 큰길 25m 간격 점 174,912개, 서로 다른 큰길 교차점 1,158곳 |
| `reference.parquet` | 백분위 기준 집합: 출점 가능 필지 223,999곳 중 무작위 2만 곳(seed 42)의 지표 원값·점수 |
| `reference_commercial.parquet` | 등급 기준: 지금 영업 중인 화성시 음식점 자리(인허가, 버거 프랜차이즈 제외) 무작위 5,000곳의 종합 점수 (`05_reference.py`) |
| `../data/ahp_judgments.json` | AHP 쌍대비교 응답(AI가 근거 관점 3개로 작성, 팀 검토) → `09_ahp_review.py`가 기하평균으로 config.json 가중치를 만듦. 검토 전 config는 `data/results/config_before_ahp_review.json` |
| `cannibal_calib.json` | 자기잠식 기준값: 기존 맥도날드 35곳끼리의 Huff 겹침(자기 제외) → 중앙값=주의, 90백분위=경고 (`05_reference.py`) |
| `mcd_scores.csv` | 맥도날드 35곳 상권 지표 점수 (닮은 매장 찾기) |
| `validation.json` | 검증 V1~V6 결과 (매뉴얼 5장이 그대로 읽음). 매장별·음식점별 점수는 `data/results/*.csv` |
| `sources.json` | 매뉴얼 1장 데이터 표 |
| `places.parquet` | 건물·장소 이름 색인 9,720개 (주소DB 건물명·상가정보 건물명·OSM 지명, 화성시 경계 안) — 이름으로 넣은 주소의 근사 위치 |
| `fonts/` | 나눔고딕 (SIL OFL) — 채점 PC에 한글 글꼴이 없을 때 |

## E. 재배포
원자료는 용량(약 1.3GB)과 각 기관 이용 조건 때문에 제출물에 넣지 않고 위 입수 경로로 대신한다. 제출물에는 `data/processed/`의 화성시 가공본만 넣는다 (SGIS·vworld 이용 조건 확인 후 최종 결정).
