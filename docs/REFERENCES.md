# PR4 레퍼런스 조사 — 선행연구·유사 사례·데이터 (2026-12-04)

조사 범위: ① 학술 문헌 21편 ② 국내외 상권분석 서비스·오픈소스 프로젝트·맥도날드 실무 기준 ③ 화성시 공공데이터.
표기: ✅ = 페이지·원문 직접 확인, ⚠ = 검색 색인·2차 인용으로만 확인(인용 전 원문 재확인 필요).

---

## 1. 결론 — 추천 방식 한 장 요약

| 구분 | 추천 | 핵심 근거 |
|---|---|---|
| 지표 틀 | **수요 · 접근성 · 집객 · 경쟁 · 자기잠식** 5축 (+ 보조: 생존 환경) | 맥도날드 공식 임차조건 ✅, 국내 상권 서비스 5축 구조, 문헌 빈도 |
| 정규화 | **화성시 전역 격자 기준 백분위(0~100)** | Esri Suitability "Percentile" 전처리, 서울 상권변화지표(시 평균 대비), 왜도 큰 지표에 min-max 부적합 |
| 가중치 (주 모형) | **AHP** — 쌍대비교 근거를 맥도날드 공식 기준·문헌으로 대응, CR < 0.1 | Saaty 2008, Roig-Tierno 2013, Sipahi & Timor 2005, 과제 안내("근거 있는 AHP") |
| 경쟁·자기잠식 | 버거 경쟁점 수 + **Huff 점유율**(β=−1.5 기본, 민감도 제시), 최근접 맥도날드 거리 | Huff 1964, Esri Huff, 황수진 외 2014 |
| 검증 ① | **경기도 맥도날드(약 100곳+) vs 무작위 배경점** → AUC, 연속 Boyce 지수, NDCG@k(무작위 기준선 대비), **공간 블록 CV** | Warton & Shepherd 2010, Hirzel 2006, Karamshuk 2013, saulo1112 프로젝트 |
| 검증 ② | 같은 자료로 학습한 **출현-배경 로지스틱 가중치와 AHP 가중치 비교** (데이터 기반 교차확인) | Phillips 2006(MaxEnt), Grin 2020 |
| 검증 ③ | **인허가 휴게·일반음식점 장기생존 vs 조기폐업** — 점포 단위 AUC(기대치 0.6대) + **읍면동 단위 생존율과의 순위상관** | 김동준 외 2018, 민철기·강창덕 2021, 이용백·진장익 2020, 오픈소스 생존분석 3건 |
| 민감도 | 가중치 ±20~30% 무작위 반복, 반경 500m↔1km, AHP↔로지스틱 가중치 → 순위 Spearman·상위 10% 유지율 | Chen et al. 2010, jwoochoi2001 프로젝트 |

**계획(PLAN.md D절) 대비 바뀐 점**: 처음엔 "로지스틱 회귀로 가중치를 정한다"를 권했지만, **AHP로 가중치를 정하고 로지스틱은 독립 검증·비교용**으로 바꾸기를 권한다.
- 같은 매장으로 가중치를 학습하고 다시 그 매장으로 검증하면 **순환 검증**이 된다(유사 프로젝트들이 지적한 대표 함정).
- AHP 가중치는 매장 위치를 보지 않고 정하므로, 기존 매장 검증이 **진짜 외부 검증**이 된다.
- 둘이 비슷한 순위를 내면 "전문가 기준과 실제 출점 패턴이 일치"라는 강한 근거, 다르면 그 차이 자체가 매뉴얼의 분석거리.

---

## 2. 맥도날드 실무 기준 — 지표를 1:1로 대응시킬 가장 강한 근거

| 출처 | 내용 | 대응 지표 |
|---|---|---|
| 한국맥도날드 임차문의 (토지·DT) ✅ https://mcdonalds.co.kr/kor/store/rental | "안정적이고 지속적인 주거 인구 증가 지역 / 차량의 진출입 및 접근성이 좋은 위치 / 도로변에 위치하여 가시성이 좋은 입지 / 교통 통행량이 많은 지역", 대지 서울 200평·**경기도 300평**·그 외 400평. 건물 임대: 역세권, 사무실·아파트 밀집, 유동인구 | 인구·인구 증가율, 간선도로 접근, 도로변·교차로, 교통량, (선택) 필지 면적 필터 |
| 헤럴드경제 2025-12-19 ⚠ https://biz.heraldcorp.com/article/10640145 | 개발팀 이사: 인구 밀집도가 주요 지표. 인구 규모·지역 경제 성장·상권 규모·세대수·근로자수·경쟁 브랜드·차량 흐름 검토. 최근 3년 신규 30여 곳 중 90%가 DT | 수요(세대·종사자), 경쟁, 접근성 비중↑ |
| 비즈니스포스트 2026-05-06 ⚠ https://www.businesspost.co.kr/BP?command=article_view&num=437198 | 전국 401개 중 DT 66%(서울 23%) | 교외형 화성 = DT 기본 → 도로 지표 비중 근거 |
| 한국경제 2025-07-21 ⚠ (맘스터치 DT 기준) | 월 차량 80만 대, **왕복 4차선 이상 도로 접면**, 대지 300평 | "4차선 이상 간선도로 거리" 지표 정의 근거 |
| 이코노믹리뷰 2024-10-14 ⚠ (롯데리아) | "교통량이 많고 인근에 자사점이 없는 곳" | 자기잠식 지표 |
| 한상빈 2018 박사논문(강남대) ⚠ RISS | 버거 3사 905곳, 경기도 DT 매장 간 최근접 거리 3,536m, 경기 핫스팟에 화성 포함 | 자기잠식 반경(약 3.5km) 참고값 |

---

## 3. 학술 문헌 (매뉴얼 인용용)

### 3-1. 국내 — 패스트푸드·외식·편의점 입지와 생존
1. 안승우 (2003). 우리나라 외식산업의 지역적 분포패턴: 패스트푸드점의 경우. *한국도시지리학회지* 6(2). ✅ https://www.kci.go.kr/kciportal/landing/article.kci?arti_id=ART000997404 — 인구 규모·사업서비스업 발달이 입지 요인 → **인구·사업체 밀도** 근거.
2. 이희연·이정미 (1996). GIS기법을 활용한 패스트푸드점의 입지분석. *한국GIS학회지* 4(2), 131–146. ⚠ — 쇼핑센터·학원가·대학 등 수요유발시설 → **집객시설** 근거, 국내 패스트푸드 GIS 선례.
3. 김동준·김기중·안영수 (2018). 장기생존 상업 입지의 공간적 특성 연구. *국토계획* 53(2), 161–181. doi:10.17208/jkpa.2018.04.53.2.161 ✅ — 개·폐업 자료, 100m 육각 셀, 동종 업소 수·유동인구가 장기생존↑ → **생존 검증 설계 선례**.
4. 이정민·김동준·이승일 (2021). 상업시설 업종별 밀도가 음식점 폐업에 미치는 영향. *국토계획* 56(1), 108–120. ✅ — 음식점 밀도의 **U자형** 효과 → 경쟁을 선형 감점하지 않는 근거.
5. 민철기·강창덕 (2021). 상권의 공간적 확산에 따른 상업시설 생존율과 생존요인 비교. *서울도시연구* 22(2), 17–38. ✅ — **인허가 데이터** Kaplan-Meier·Cox.
6. 이용백·진장익 (2020). 젠트리피케이션지역 음식점업 생존율에 영향을 미치는 공간적 요인. *국토연구* 106, 83–106. ✅ — 인허가 생존분석, 접근성↑가 생존↑는 아니라는 반례(한계 논의).
7. 이하경·김흥순·남재형 (2019). 음이항 회귀분석을 이용한 서울시 편의점의 입지특성 분석. *국토지리학회지* 53(1). ⚠ — 400m 격자 + 공간자기상관을 줄이는 표본 간격 → **격자 분석·배경점 최소 거리** 근거.
8. 박소현·이금숙 (2021). 점포의 무인화와 소매점 입지. *한국경제지리학회지* 24(4). ✅ — 대중교통·청년층 인구·점포 밀도.
9. 황수진·임채근·배재호 (2014). AHP 기반의 수정 Huff 모형을 활용한 상권분석. *한국지식정보기술학회 논문지* 9(1). ⚠ — **AHP+Huff 결합** 국내 선례.

### 3-2. 국외 — 패스트푸드·소매 입지
10. Sipahi & Timor (2005). Fast-food restaurant site selection factor evaluation by the AHP. *The Business Review, Cambridge* 4(1). ⚠ — 패스트푸드 AHP 7기준(비용·위치·가시성·교통·경쟁·장래성·물리적 특성). 학술지 등급 낮음 → 보조 인용.
11. Block, Scribner & DeSalvo (2004). Fast food, race/ethnicity, and income. *Am J Prev Med* 27(3). doi:10.1016/j.amepre.2004.06.007 — 간선도로·상업활동이 패스트푸드 밀도 설명, 1마일 버퍼.
12. Zhou et al. (2022). Mining the spatial distribution pattern of the typical fast-food industry based on POI data (Hangzhou). *ISPRS IJGI* 11(11), 559. doi:10.3390/ijgi11110559 — KFC·맥도날드 공동입지 → **경쟁점 근접 = 수요 신호** 가능성.
13. Roig-Tierno et al. (2013). The retail site location decision process using GIS and the AHP. *Applied Geography* 40, 191–198. doi:10.1016/j.apgeog.2013.03.005 — **GIS+AHP 소매 입지 대표 인용**.
14. Karamshuk et al. (2013). Geo-spotting: Mining online location-based services for optimal retail store placement. *KDD*. https://arxiv.org/abs/1306.1704 — 밀도·경쟁·업종 다양성(엔트로피), **무작위 기준선 대비 NDCG** 평가.
15. Parsa et al. (2005). Why restaurants fail. *Cornell HRA Quarterly* 46(3). doi:10.1177/0010880405275598 — 폐업을 성과 대리변수로 쓰는 근거.

### 3-3. 방법론
16. Saaty (2008). Decision making with the analytic hierarchy process. *Int J Services Sciences* 1(1). — AHP·일관성비율 CR < 0.1.
17. Malczewski (2006). GIS-based multicriteria decision analysis: a survey. *IJGIS* 20(7). doi:10.1080/13658810600661508 — 가중선형결합·표준화 총론.
18. Chen, Yu & Khan (2010). Spatial sensitivity analysis of multi-criteria weights in GIS-based land suitability evaluation. *Env Modelling & Software* 25(12). doi:10.1016/j.envsoft.2010.06.001 — **가중치 민감도(OAT)**.
19. Huff (1964). Defining and estimating a trading area. *J Marketing* 28(3). doi:10.1177/002224296402800307 — 확률적 상권모형.
20. Phillips, Anderson & Schapire (2006). Maximum entropy modeling of species geographic distributions. *Ecol Modelling* 190. — 출현자료만 있을 때의 적합도(MaxEnt).
21. Warton & Shepherd (2010). Poisson point process models solve the "pseudo-absence problem". *Ann Appl Stat* 4(3). doi:10.1214/10-AOAS331 — **매장 vs 무작위 배경점 로지스틱의 통계적 정당화**.
22. Hirzel et al. (2006). Evaluating the ability of habitat suitability models to predict species presences. *Ecol Modelling* 199(2). — **연속 Boyce 지수**: 부재 자료 없이 쓰는 검증 지표.
23. Grin (2020). Utilization of ML algorithms to support retail chain store location decisions. M.A. thesis, Univ. of Northern Iowa. ⚠ https://scholarworks.uni.edu/etd/1048/ — MaxEnt를 소매 체인에 적용(보조 인용).

※ 소상공인 상가정보·SGIS 격자인구를 직접 쓴 입지 논문은 찾지 못함 → 데이터 신뢰성은 공공데이터포털 공식 문서로 주장.

---

## 4. 유사 서비스·프로젝트에서 가져올 것

| 사례 | 가져올 점 |
|---|---|
| 소상공인365(구 상권정보시스템), 나이스비즈맵, BC카드 상권지수 | "축별 점수 + 5단계 등급" 보고서 형식. **산식 비공개가 공통 약점 → 우리는 산식 전부 공개로 차별화** |
| 서울시 상권분석서비스 상권변화지표 ✅ https://golmok.seoul.go.kr/introduce1.do | 운영·폐업 평균영업기간을 **시 평균 대비**로 4유형 → 인허가로 화성판 생존 지표 재현 가능 |
| 경기도 상권영향분석서비스 https://sbiz.gmr.or.kr | 시군·도 평균 대비 비율 정규화, **표본이 적으면 상위 행정구역 값으로 대체**하는 규칙(보고서에 명시) |
| Esri Business Analyst Suitability ✅ 문서 | Percentile 전처리·가중 Sum·0~100, Positive/Inverse 방향 → **매뉴얼에서 표준 용어로 기술** |
| saulo1112/Site_selection_engine (GitHub) | MCDA vs 닮은꼴 로지스틱을 **AUC·NDCG로 비교**, 공간 블록 CV, **자기 매장을 경쟁 변수에서 빼는 누수 수정** |
| jwoochoi2001/편의점 추천 (GitHub) | Σ(가중치×백분위), ±30% 3,000회 민감도, 한계 목록 |
| sangdeokWoo/고양시 편의점 (GitHub) | 같은 경기도 상가정보, 100m 격자, EPSG:5179, 2SFCA, "세대수 ÷ (기존점+1)" 수요 분할 |
| 인허가 생존분석 3건 (sungmin7723, fastpageson, Eunhye0407) | 임시영업 제외, 점주 교체(30m 내 1년 내 재등록) 제외, 일괄 폐업일 제외, **시간 분할 검증**, 입지 변수 단독 AUC 0.5~0.6 → 과장 금지 |

### 선례에서 확인된 함정 (매뉴얼 한계 절에도 활용)
1. **순환 검증** — 매장 위치로 지표·가중치를 고르고 같은 매장으로 검증
2. **자기 매장 누수** — 맥도날드를 경쟁·집객 변수에 포함
3. **공간 자기상관** — 무작위 분할 CV는 성능 부풀림 → 시·군 블록 CV
4. **배경점 편향** — 산·논·하천 점은 너무 쉬운 음성 → 도로 근접·주거/상업 지역에서 추출
5. **경쟁 = 단순 감점 아님** — 버거 동종 경쟁(−)과 음식점 집적(+)을 분리, 경쟁 0곳은 "수요 미검증" 경고
6. **희소 지역** — 농촌 격자는 반경 내 점포 0~2개 → 대체 규칙과 외삽 경고
7. **기준 시점 불일치** — 인구·상가·인허가 기준일을 보고서에 각각 표기

---

## 5. 데이터 — 무엇을 어디서 (2026-12-04 확인 기준)

### 바로 받을 수 있는 것 (승인 불필요)
| 용도 | 데이터 | URL | 기준 시점 | 좌표 | 메모 |
|---|---|---|---|---|---|
| 경계 | **admdongkor 행정동 경계 ver20261001** (원본 SGIS, CC BY 4.0) ✅ | https://github.com/vuski/admdongkor | 2026-10-01 | WGS84 | **4개 구(만세·효행·병점·동탄)·29개 동 반영본은 사실상 이것뿐**. SGIS 공식 경계(2025-06)는 구 개편 미반영 |
| 상권·경쟁·매장 | 소상공인 상가(상권)정보 경기 | data.go.kr 15083033 | 2026-09-30 | WGS84 | 예시 앱 자료. 경기 전역 맥도날드·버거 경쟁점 추출 |
| 격자 인구 | **SGIS 격자 통계 및 경계** | data.go.kr 15141768 | 통계 2024, 경계 2025-06 | EPSG:5179 | 승인 없이 받는 유일한 격자 인구. 격자 크기·연령 항목은 파일 코드집 확인 |
| 행정동 인구 | 행안부 행정동별 성·연령별 주민등록 인구 | data.go.kr 15097972 | 2026-10-31 | 없음 | 인구 증가율(연도별 비교) 계산 가능 |
| 버스정류장 | 국토부 전국 버스정류장 위치 | data.go.kr 15067528 | 2026-11-09 | WGS84 | **화성 포함 여부 받은 뒤 즉시 확인** |
| 철도역 | 국가철도공단 도시광역철도 역사정보 | data.go.kr 15093755 | 2026-11-20 | WGS84 | 동탄(SRT·GTX-A)·서해선 역 누락 시 수작업 보완 |
| IC | 한국도로공사 고속도로 출입시설 | data.go.kr 15045551 | 2025-07-10 | WGS84 | 민자고속도로 IC 누락 가능 → 보완 |
| 교통량 | 화성시 스마트 교통량(교차로·방향별) | data.go.kr 15161426 | 2026-09-04 | ⚠ 좌표 확인 | 주요 교차로만 |
| 학교 | 전국초중등학교위치표준데이터 | data.go.kr 15021148 | 2026-10-06 | WGS84 | |
| 병원 | 심평원 병의원·약국 현황 | data.go.kr 15051059 | 2026-09-30 | ⚠ | |
| 대형점포 | 행안부 생활_대규모점포 | data.go.kr 15045013 | 2026-02-12 | **EPSG:5174** | |

### 키·신청이 필요한 것 (오늘 신청)
| 데이터 | 경로 | 소요 | 메모 |
|---|---|---|---|
| **휴게음식점·일반음식점 인허가 API** ✅ | data.go.kr 15154921 / 15154916 | 키 자동승인(활성화 1~2시간) | **LOCALDATA는 2026-04-16 폐쇄** → 이 API만 사용 가능. 인허가일·폐업일·업태·좌표(**EPSG:5174**). 받아서 CSV로 고정 |
| SGIS 자료신청 (100m/500m 격자 인구·사업체·종사자) | sgis.mods.go.kr 자료제공 | 1~2일, 승인 후 7일 안에 다운로드 | 종사자(낮 시간 수요) 지표용 |
| 도로명주소 위치정보요약DB (경기) | business.juso.go.kr | 본인인증, 즉시~수일 ⚠ | 주소→좌표를 화성 모든 건물로 확대. EPSG:5179 |

### 컨테이너에서 접속이 안 되는 곳 → 개인 PC에서 받아 업로드
- its.go.kr (표준노드링크 — 도로 위계·간선도로 거리 계산용, **접근성 핵심**)
- road.re.kr (TMS 지점 교통량)
- openapi.gg.go.kr (경기 패스트푸드 인허가 현황 — WGS84 좌표라 변환 불필요한 대안)
- map.ngii.go.kr 국토통계지도 (Windows 전송 프로그램 필요)

### 쓰지 않거나 미루는 것
- 개별공시지가 전국 파일(1.6억 행, 메모리 4GB 초과 위험), 도로명주소 전자지도(기관장 승인), 전국사업체조사 원자료(MDIS 심사), KT/SKT 생활인구(유료), 맥도날드 공식 매장찾기(재배포 근거 없음 → 매장 수 수작업 대조만)
- 경기 유동인구(50m 셀)는 2023-12~2024-01 수집·갱신 중단·행 수 적음 → 쓰면 "대체·보조 지표"로 명시

### 기술 리스크
- **좌표계 4종 혼재**: WGS84(상가·정류장·학교·경계) / EPSG:5174(인허가·대규모점포) / EPSG:5179(SGIS·주소DB) / EPSG:5186 추정(노드링크). `pip install --user pyproj`, `always_xy=True`. **변환은 전처리 단계에서 끝내고 WGS84 CSV로 저장**(채점 환경 오프라인 대비). 5174를 2097로 잘못 지정하면 수백 m 어긋남.
- **구 개편 불일치**: 2026년 이전 자료는 "화성시" 단일, 이후는 구 체계 → 행정동 코드 매핑표 필요. 인허가 API의 화성 자치단체 코드(5530000 또는 구별 코드) ⚠ → 도로명주소의 "화성시" 문자열로 거르는 방식이 안전.

---

## 6. 전문가 실무 교차검증에서 추가된 출처 (2026-12-04)
상세 대조표와 출처 목록은 **CROSSCHECK.md** 참고. 핵심:
- 헤럴드경제 2025-12-19 한국맥도날드 백한수 개발이사 인터뷰 ✅ https://v.daum.net/v/20251219080157160 — "DT 대지 최소 400평", "반경 1~3㎞ 인구·근로자 수"
- Fildes, Ma & Kolassa, *Retail forecasting: research and practice* ✅ https://eprints.lancs.ac.uk/id/eprint/128587/ — 체크리스트는 선별 도구, 매출 예측 불가, 선택편향
- 토지특성정보 2026-11-20 (data.go.kr 15048121) ✅ — 도로측면(접면·각지)·형상·용도지역
- 전국신호등표준데이터 (15028198) ✅, OpenStreetMap 한국(Geofabrik, 293MB, 서버에서 다운로드 가능) ✅

## 추가 (2026-12-12) — 패스트푸드·외식 입지 AHP 가중치
- Chemaly, J. (2012). *An analytical hierarchy approach for selecting restaurant locations in Lebanon*. MBA project, American University of Beirut. 표 5.5 경영자 관점: 고객 기반 0.139(2위), 교통 패턴 0.138(3위), 경쟁 0.060(6위). https://scholarworks.aub.edu.lb/items/68cbff09-9f49-42f3-beb4-36a6532871a7
- Alwedyan, S. (2024). Optimal location selection of a casual-dining restaurant using a multi-criteria decision-making (MCDM) approach. *International Review for Spatial Planning and Sustainable Development*, 12(1), 156–172. 교통 패턴·접근성 0.132(3위), 경쟁 0.052(5위). https://www.jstage.jst.go.jp/article/irspsd/12/1/12_9/_article
- 쓰는 곳: 매뉴얼 4.2절 '선행연구와 견주기' — 경쟁을 하위 기준으로 둔 문헌과 V9(경쟁점 감점 안 함)의 방향이 같음을 보임.
