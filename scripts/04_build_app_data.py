"""04. 가공본(data/processed) → 서비스가 읽는 작은 파일(app/data). 열을 줄이고, 큰길·교차로를 미리 뽑는다.

실행: python scripts/04_build_app_data.py            (app/data 에 만들기)
      python scripts/04_build_app_data.py --check    (임시 폴더에 다시 만들어 app/data 와 내용이 같은지 비교만)
서비스(app/)는 이 결과만 읽는다 → 채점 PC에 인터넷·전처리 라이브러리가 없어도 동작.
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
P, OUT = ROOT / "data" / "processed", ROOT / "app" / "data"
KX, KY = 88_665.0, 110_950.0  # 위도 37.2° 부근 경도·위도 1도의 m (core.py와 같은 값)


def build(OUT):
    OUT.mkdir(parents=True, exist_ok=True)
    shutil.copy(P / "hwaseong_admdong.geojson", OUT / "boundary.geojson")          # 행정동 이름(29개)용
    # 화성시 안/밖 판정용 공식 경계: SGIS 읍면동 경계 2025-06-30 29개 합침 (수면·간척지 포함)
    shutil.copy(ROOT / "data" / "raw" / "boundary" / "hwaseong_boundary_sgis_20250630.geojson", OUT / "hwaseong_boundary.geojson")

    g = pd.read_parquet(P / "grid_100m.parquet")
    g[["grid", "lon", "lat", "pop_2019", "pop_2024", "hh_2024", "emp_2024"]].to_parquet(OUT / "grid_100m.parquet", index=False)

    s = pd.read_parquet(P / "stores_gyeonggi.parquet")
    aoi = s["경도"].between(126.48, 127.21) & s["위도"].between(36.98, 37.34)
    s = s[aoi & s["상권업종대분류명"].isin(["음식", "소매"])].rename(columns={"경도": "lon", "위도": "lat"})
    s = s.assign(_x=s.lon.round(6), _y=s.lat.round(6)).drop_duplicates(["상호명", "지점명", "_x", "_y"]).drop(columns=["_x", "_y"])  # 같은 점포 중복 등록(1,282행) 제거
    s[["상호명", "지점명", "상권업종대분류명", "상권업종중분류명", "상권업종소분류명", "시군구명", "도로명주소", "lon", "lat"]] \
        .to_parquet(OUT / "stores_aoi.parquet", index=False)
    m = s[s["상호명"].str.contains("맥도날드", na=False)].copy()
    m = m.assign(k=m.lon.round(4).astype(str) + m.lat.round(4).astype(str)).drop_duplicates("k")  # 같은 매장 중복 등록 제거
    m["name"] = (m["상호명"].str.replace("한국맥도날드", "").str.replace("(유)", "").str.replace("맥도날드", "").str.strip()
                 + m["지점명"].fillna("")).str.replace(" ", "")
    m["name"] = m["name"].str.replace("디티", "DT").str.replace(r"^DT점(.+)$", r"\1DT점", regex=True)   # '오산세교디티점'·'DT점화성봉담' 정리
    m["is_dt"] = m["name"].str.contains("DT|디티", regex=True)
    m["in_hwaseong"] = m["시군구명"].str.startswith("화성시")
    m[["name", "시군구명", "도로명주소", "is_dt", "in_hwaseong", "lon", "lat"]].to_csv(OUT / "mcdonalds.csv", index=False)

    b = pd.read_csv(P / "bus_stops_aoi.csv")
    b.rename(columns={"경도": "lon", "위도": "lat"})[["정류장명", "lon", "lat"]].to_parquet(OUT / "bus_stops.parquet", index=False)

    j = pd.read_parquet(P / "juso_hwaseong.parquet")
    j = j[j.lon.notna() & j.lat.notna()]  # 출입구 좌표가 빈 주소(공사 중 등)는 뺀다
    j[["sgg", "emd", "road", "underground", "bldg_main", "bldg_sub", "bldg_name", "zip", "adm_dong", "lon", "lat"]] \
        .to_parquet(OUT / "juso.parquet", index=False)

    # 상가 주소 색인 (상가정보 2026-09 화성시 도로명주소별 건물 15,002곳) — 위경도 입력을 '가장 가까운 상가 주소'로 바꿀 때
    #   좌표는 같은 주소 점포들의 중앙값 (점포마다 좌표가 조금씩 다름)
    h = pd.read_parquet(P / "stores_gyeonggi.parquet")
    h = h[h["시군구명"].str.startswith("화성", na=False) & h["도로명주소"].notna()]
    (h.groupby("도로명주소").agg(jibun_address=("지번주소", "first"), building=("건물명", "first"),
                              lat=("위도", "median"), lon=("경도", "median"))
     .rename_axis("road_address").reset_index().round({"lat": 6, "lon": 6})
     .to_csv(OUT / "store_address_index.csv", index=False))
    shutil.copy(P / "parcels.parquet", OUT / "parcels.parquet")
    shutil.copy(P / "parcel_rings.npz", OUT / "parcel_rings.npz")

    # 큰길 = OSM trunk·primary·secondary(+연결로) 또는 차로 4개 이상. 고속도로(motorway)는 매장이 직접 붙을 수 없어 뺀다.
    r = pd.read_parquet(P / "roads_aoi.parquet")
    lanes = pd.to_numeric(r.lanes.str.split(";").str[0], errors="coerce")
    major = r.highway.str.replace("_link", "").isin(["trunk", "primary", "secondary"]) | \
        (~r.highway.str.startswith("motorway") & (lanes >= 4))
    r = r[major].copy()
    # 선분을 25m 간격 점으로 잘게 나눔 → 점까지의 최근접 거리 ≈ 선까지의 거리 (오차 ≤ 12.5m)
    pts = []
    for w, x1, y1, x2, y2 in zip(r.way_id, r.lon1, r.lat1, r.lon2, r.lat2):
        n = max(1, int(np.hypot((x2 - x1) * KX, (y2 - y1) * KY) // 25))
        t = np.linspace(0, 1, n + 1)
        pts.append(np.column_stack([np.full(n + 1, w), x1 + (x2 - x1) * t, y1 + (y2 - y1) * t]))
    pts = np.vstack(pts)
    np.savez_compressed(OUT / "major_roads.npz", way_id=pts[:, 0].astype(np.int64), lon=pts[:, 1], lat=pts[:, 2])
    # 큰길 교차로 = 서로 다른 큰길(이름·노선번호가 다른 도로) 둘 이상이 만나는 꼭짓점 (신호교차로 대체 지표)
    #   이름·번호 없는 도로는 같은 길이 여러 조각(way)으로 나뉜 곳까지 교차로로 잡혀서 뺀다.
    r["keys"] = [frozenset([n] if n else []) | frozenset(x for x in f.split(";") if x) for n, f in zip(r["name"], r["ref"])]
    r = r[r["keys"].map(len) > 0]
    #   이름과 노선번호 중 하나라도 같으면 같은 도로 → 서로 겹치는 게 없는 도로 둘이 만나는 점만 교차로
    ends = pd.concat([r[["keys", "lon1", "lat1"]].set_axis(["keys", "lon", "lat"], axis=1),
                      r[["keys", "lon2", "lat2"]].set_axis(["keys", "lon", "lat"], axis=1)])
    ends["k"] = ends.lon.round(6).astype(str) + "," + ends.lat.round(6).astype(str)
    rows = []
    for _, grp in ends.groupby("k"):
        ks = list(set(grp["keys"]))
        if any(not (ks[i] & ks[j]) for i in range(len(ks)) for j in range(i + 1, len(ks))):
            rows.append((grp.lon.iloc[0], grp.lat.iloc[0], " × ".join(sorted({min(k) for k in ks}))))
    jn = pd.DataFrame(rows, columns=["lon", "lat", "roads"])
    jn.to_csv(OUT / "major_junctions.csv", index=False)

    t = pd.read_csv(P / "traffic_intersections.csv")
    t[t.lon.notna()].to_csv(OUT / "traffic.csv", index=False)

    a = pd.read_csv(P / "admdong_pop_hwaseong.csv", dtype={"행정기관코드": str})
    age = lambda lo, hi: sum(a[f"{k}세{s}"] for k in range(lo, hi + 1) for s in ["남자", "여자"])
    out = pd.DataFrame({"읍면동명": a["읍면동명"], "기준연월": a["기준연월"], "인구": a["계"],
                        "10_39세": age(10, 39)})
    out["10_39세_비율"] = (out["10_39세"] / out["인구"]).round(4)
    out.to_csv(OUT / "admdong_age.csv", index=False)

    # 행정동 유동인구 (경기도 통신 기반 2026-08, 학생 C가 원본 T22_GG_ADMI_FLOWPOP_202608_화성시.csv 를 시간대별로 집계한 파일)
    # → 점수에는 넣지 않는 참고 정보: 10~21시 시간당 평균(평일:주말 = 5:2), 행정동 면적당 밀도, 29개 중 순위
    fl = pd.read_csv(ROOT / "data" / "raw" / "flow" / "hwaseong_flow_dong_202608.csv", dtype={"admi_cd": str})
    day = fl[fl.hour.between(10, 21)].groupby(["admi_cd", "dong", "daytype"]).avg_people.mean().unstack().reset_index()
    day["flow_10_21"] = (5 * day["weekday"] + 2 * day["weekend"]) / 7
    area = {}
    for f in json.loads((P / "hwaseong_admdong.geojson").read_text(encoding="utf-8"))["features"]:
        g = f["geometry"]
        a_m2 = 0.0
        for pl in (g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]):
            for k, ring in enumerate(pl):   # 바깥 고리 − 구멍, 평면 근사(경도·위도 1도의 m)로 신발끈 공식
                r_ = np.asarray(ring)
                x, y = r_[:, 0] * KX, r_[:, 1] * KY
                a_m2 += (1 if k == 0 else -1) * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2
        area[f["properties"]["adm_cd2"][:8]] = a_m2 / 1e6
    day["area_km2"] = day.admi_cd.map(area)
    assert day.area_km2.notna().all() and len(day) == 29, "유동인구 행정동 코드가 경계와 맞지 않음"
    day["flow_per_km2"] = day.flow_10_21 / day.area_km2
    day["rank_density"] = day.flow_per_km2.rank(ascending=False, method="min").astype(int)
    day = day.rename(columns={"dong": "읍면동명"}).assign(기준연월="2026-08")
    day[["읍면동명", "admi_cd", "기준연월", "flow_10_21", "area_km2", "flow_per_km2", "rank_density"]].round(2) \
        .to_csv(OUT / "flow_dong.csv", index=False)

    # 건물·장소 이름 색인 (주소 대신 '화성시청', '동탄역 롯데캐슬'처럼 이름을 넣을 때) — 화성시 경계 안만
    from matplotlib.path import Path as MplPath
    gj = json.loads((P / "hwaseong_admdong.geojson").read_text(encoding="utf-8"))
    polys = [MplPath(np.asarray(pl[0])) for f in gj["features"]
             for pl in (f["geometry"]["coordinates"] if f["geometry"]["type"] == "MultiPolygon" else [f["geometry"]["coordinates"]])]
    sg = pd.read_parquet(P / "stores_gyeonggi.parquet", columns=["건물명", "시군구명", "경도", "위도"])
    sg = sg[sg["시군구명"].str.startswith("화성", na=False) & sg["건물명"].notna()]
    osm = pd.read_parquet(P / "osm_named_nodes.parquet")
    places = pd.concat([
        pd.DataFrame({"name": j.bldg_name, "lon": j.lon, "lat": j.lat, "src": "도로명주소DB 건물명"}).dropna(),
        pd.DataFrame({"name": sg["건물명"], "lon": sg["경도"], "lat": sg["위도"], "src": "상가정보 건물명"}),
        pd.DataFrame({"name": osm["name"], "lon": osm.lon, "lat": osm.lat, "src": "OpenStreetMap 지명"}),
    ])
    places["key"] = places["name"].str.replace(r"\s", "", regex=True)
    places = places[places.key.str.len() >= 2]
    places = places.groupby(["key", "src"], as_index=False).agg(name=("name", "first"), lon=("lon", "median"), lat=("lat", "median"), n=("lon", "size"))
    xy = places[["lon", "lat"]].to_numpy()
    inside = np.zeros(len(places), bool)
    for pth in polys:
        inside |= pth.contains_points(xy)
    places[inside].to_parquet(OUT / "places.parquet", index=False)

    print("app/data:", {f.name: f"{f.stat().st_size / 1e6:.1f}MB" for f in sorted(OUT.iterdir())})
    print("맥도날드", len(m), "| 큰길 점", len(pts), "| 큰길 교차로", len(jn), "| 교통량 교차로", int(t.lon.notna().sum()))


def same(a, b):
    """파일 내용 비교: parquet 은 표 내용, npz 는 배열, 그 밖은 바이트."""
    if a.suffix == ".parquet":
        return pd.read_parquet(a).equals(pd.read_parquet(b))
    if a.suffix == ".npz":
        x, y = np.load(a), np.load(b)
        return set(x.files) == set(y.files) and all(np.array_equal(x[k], y[k]) for k in x.files)
    return a.read_bytes() == b.read_bytes()


def check():
    """다시 만들어 비교한다. 04 가 만드는 파일만 본다 (05·06 결과와 sources.json·fonts 는 제외)."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        build(tmp)
        bad = 0
        for f in sorted(tmp.iterdir()):
            ok = (OUT / f.name).exists() and same(f, OUT / f.name)
            bad += not ok
            print(("같음 " if ok else "다름 ") + f.name)
        print("결과:", "모두 같음" if not bad else f"{bad}개 다름 — python scripts/04_build_app_data.py 로 다시 만드세요")
        return bad == 0


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(0 if check() else 1)
    build(OUT)
