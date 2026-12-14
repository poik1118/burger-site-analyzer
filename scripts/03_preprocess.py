"""03. 원자료(data/raw) → 화성시 가공본(data/processed). 좌표는 모두 WGS84 위경도로 통일한다.

실행: python scripts/03_preprocess.py [단계 ...]   (단계 생략 시 전부)
단계: boundary grid parcels juso stores permits misc roads traffic
전처리 전용 라이브러리: pyproj, pyshp(shapefile) — 서비스 실행 코드는 pandas·scipy만 쓴다.
"""
import io
import json
import struct
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import shapefile
from matplotlib.path import Path as MplPath
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
RAW, OUT = ROOT / "data" / "raw", ROOT / "data" / "processed"

# 좌표계 → WGS84. EPSG:5174(인허가)는 Bessel 타원체라 7변수 변환값을 명시한다 (빠뜨리면 수백 m 어긋남).
TO_WGS = {
    "5179": Transformer.from_crs("EPSG:5179", "EPSG:4326", always_xy=True),
    "5186": Transformer.from_crs("EPSG:5186", "EPSG:4326", always_xy=True),
    "5174": Transformer.from_crs(
        "+proj=tmerc +lat_0=38 +lon_0=127.0028902777778 +k=1 +x_0=200000 +y_0=500000 +ellps=bessel "
        "+towgs84=-115.80,474.99,674.11,1.16,-2.31,-1.63,6.43 +units=m +no_defs", "EPSG:4326", always_xy=True),
}
# 화성시 경계 사각형 + 약 5km 여유 (경계 밖 고객도 3km 상권에 들어오므로)
AOI = dict(lon=(126.48, 127.21), lat=(36.98, 37.34))


def zname(i):
    return i.filename if i.flag_bits & 0x800 else i.filename.encode("cp437").decode("cp949", "ignore")


def zmember(z, suffix):
    return next(i for i in z.infolist() if zname(i).endswith(suffix))


def in_aoi(lon, lat):
    return (lon >= AOI["lon"][0]) & (lon <= AOI["lon"][1]) & (lat >= AOI["lat"][0]) & (lat <= AOI["lat"][1])


def dbf_iter(fobj, cols, enc="cp949"):
    """DBF를 앞에서부터 한 줄씩 읽는다 (토지특성 DBF는 풀면 2GB라 통째로 못 읽음). cols 만 꺼낸다."""
    h = fobj.read(32)
    nrec = struct.unpack("<I", h[4:8])[0]
    hlen, rlen = struct.unpack("<HH", h[8:12])
    rest, fields, pos = fobj.read(hlen - 32), {}, 1
    for k in range(0, len(rest) - 1, 32):
        if rest[k] == 0x0D:
            break
        name, ln = rest[k:k + 11].split(b"\0")[0].decode(), rest[k + 16]
        fields[name] = (pos, ln)
        pos += ln
    want = [(c, *fields[c]) for c in cols]
    for _ in range(nrec):
        b = fobj.read(rlen)
        yield [b[p:p + ln].decode(enc, "replace").strip("\x00 ") for _, p, ln in want]


def read_shapes(z, stem):
    """zip 안 shp/shx → 도형마다 고리(외곽선·구멍) 좌표 리스트."""
    r = shapefile.Reader(shp=io.BytesIO(z.read(zmember(z, stem + ".shp"))),
                         shx=io.BytesIO(z.read(zmember(z, stem + ".shx"))))
    rings = []
    for s in r.iterShapes():
        pts = np.asarray(s.points)
        parts = list(s.parts) + [len(pts)]
        rings.append([pts[parts[j]:parts[j + 1]] for j in range(len(parts) - 1)])
    return rings


def polygons_contain(rings_list, x, y):
    """점(x,y 배열)이 다각형 목록 중 하나라도 안에 있으면 True. 다각형마다 짝홀 규칙: 점을 감싼 고리 수가 홀수면 안.
    → 외곽선 안이면서 구멍(예: 개발제한구역에서 해제된 취락) 안이면 밖으로 본다. 경계 걸친 필지는 중심점으로 판정."""
    pts, hit = np.column_stack([x, y]), np.zeros(len(x), bool)
    for rings in rings_list:
        lo = np.min([r.min(0) for r in rings], 0)
        hi = np.max([r.max(0) for r in rings], 0)
        m = (pts[:, 0] >= lo[0]) & (pts[:, 0] <= hi[0]) & (pts[:, 1] >= lo[1]) & (pts[:, 1] <= hi[1])
        if not m.any():
            continue
        idx = np.flatnonzero(m)
        cnt = np.zeros(len(idx), int)
        for ring in rings:
            cnt += MplPath(ring).contains_points(pts[idx])
        hit[idx[cnt % 2 == 1]] = True
    return hit


# ---------- 단계별 ----------
def boundary():
    gj = json.loads((RAW / "boundary/HangJeongDong_ver20261001.geojson").read_text(encoding="utf-8"))
    feats = [f for f in gj["features"] if f["properties"]["adm_cd2"].startswith("4159")]
    assert len(feats) == 29, len(feats)  # 화성시 행정동 29개 (2026-10 기준)
    (OUT / "hwaseong_admdong.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False), encoding="utf-8")
    print("boundary: 화성 행정동", len(feats))


def grid_origin(code):
    """SGIS 격자코드 → 왼쪽 아래 좌표(EPSG:5179). 100m: 다사111174, 500m: 다사35a63a."""
    letters = "가나다라마바사아"
    bx = 700000 + letters.index(code[0]) * 100000   # 다 → 900000 (경계 shp로 확인)
    by = 1300000 + letters.index(code[1]) * 100000  # 바 → 1800000, 사 → 1900000
    s = code[2:]
    if len(s) == 6 and s.isdigit():
        return bx + int(s[:3]) * 100, by + int(s[3:]) * 100, 100
    return bx + int(s[0:2]) * 1000 + (500 if s[2] == "b" else 0), by + int(s[3:5]) * 1000 + (500 if s[5] == "b" else 0), 500


def grid():
    z = zipfile.ZipFile(RAW / "sgis/_census_reqdoc_1796367159237.zip")
    theme = {"인구": "pop", "가구": "hh", "사업체": "biz", "종사자": "emp"}
    item = {"to_in_001": "", "to_ga_001": "", "to_fa_010": "", "to_em_020": ""}  # 총계만 (남녀 등은 버림)
    for size in ["100M", "500M"]:
        frames = []
        for i in z.infolist():
            n = zname(i)
            if not n.endswith(f"_{size}.csv"):
                continue
            yr, th = n.split("_")[0][:4], n.split("_")[1]
            yr = "2023" if yr == "9023" else yr  # SGIS가 2023년 11차 산업분류 자료를 '9023'으로 표기
            d = pd.read_csv(z.open(i), header=None, names=["yr", "grid", "item", "val"], encoding="cp949", dtype={"val": float})
            d = d[d["item"].isin(item)]
            frames.append(d.assign(col=f"{theme[th]}_{yr}")[["grid", "col", "val"]])
        wide = pd.concat(frames).pivot_table(index="grid", columns="col", values="val", aggfunc="sum").fillna(0)
        org = np.array([grid_origin(g) for g in wide.index])
        cx, cy = org[:, 0] + org[:, 2] / 2, org[:, 1] + org[:, 2] / 2
        lon, lat = TO_WGS["5179"].transform(cx, cy)
        wide.insert(0, "lat", lat)
        wide.insert(0, "lon", lon)
        wide = wide[in_aoi(wide.lon.values, wide.lat.values)].reset_index()
        wide.to_parquet(OUT / f"grid_{size.lower()}.parquet", index=False)
        print(f"grid {size}: 격자 {len(wide)}개, 열 {list(wide.columns)[:6]}…")


LAND_COLS = {"A1": "pnu", "A3": "addr", "A6": "jibun", "A11": "jimok", "A12": "area_m2", "A14": "zone1",
             "A16": "zone2", "A18": "landuse", "A20": "height", "A22": "shape", "A24": "road_side", "A25": "price_won_m2"}


def parcels():
    rows, cent, rings_all = [], [], []
    for f in sorted((RAW / "vworld/토지특성").glob("AL_D194_*.zip")):
        z = zipfile.ZipFile(f)
        stem = zname(zmember(z, ".dbf"))[:-4]
        with z.open(zmember(z, ".dbf")) as fo:
            rows += list(dbf_iter(fo, list(LAND_COLS)))
        rings = read_shapes(z, stem)
        cent += [r[0].mean(0) for r in rings]  # 첫 외곽선 꼭짓점 평균 = 근사 중심점
        rings_all += rings
        print("parcels:", f.name, len(rows))
    df = pd.DataFrame(rows, columns=list(LAND_COLS.values()))
    df["area_m2"] = pd.to_numeric(df["area_m2"], errors="coerce")
    df["price_won_m2"] = pd.to_numeric(df["price_won_m2"], errors="coerce")
    xy = np.array(cent)
    # 규제 구역 겹침 (5186 좌표 그대로 판정)
    for col, path, keep in [
        ("in_gb", "vworld/개발제한구역/LSMD_CONT_UD801_경기.zip", None),
        ("in_industrial", "vworld/산업단지/LSMD_CONT_UH101_경기.zip", None),
        ("in_agri_promo", "agri/한국농어촌공사_농업진흥지역도_20251231.zip", "UEA110"),
        ("in_agri_protect", "agri/한국농어촌공사_농업진흥지역도_20251231.zip", "UEA120"),
    ]:
        z = zipfile.ZipFile(RAW / path)
        stem = zname(zmember(z, ".dbf"))[:-4]
        with z.open(zmember(z, ".dbf")) as fo:
            meta = list(dbf_iter(fo, ["MNUM", "COL_ADM_SE"]))
        rings = read_shapes(z, stem)
        sel = [r for r, (mnum, sgg) in zip(rings, meta) if sgg.startswith("4159") and (keep is None or mnum[20:26] == keep)]
        df[col] = polygons_contain(sel, xy[:, 0], xy[:, 1])
        print(f"parcels: {col} 다각형 {len(sel)}개 → 필지 {int(df[col].sum())}개")
    df["lon"], df["lat"] = TO_WGS["5186"].transform(xy[:, 0], xy[:, 1])
    df.to_parquet(OUT / "parcels.parquet", index=False)
    # 주소/좌표 → 필지 찾기용 외곽선 (위경도 float32, 첫 외곽선만)
    flat = [TO_WGS["5186"].transform(r[0][:, 0], r[0][:, 1]) for r in rings_all]
    offs = np.cumsum([0] + [len(a) for a, _ in flat])
    np.savez_compressed(OUT / "parcel_rings.npz", offsets=offs,
                        lon=np.concatenate([a for a, _ in flat]).astype(np.float32),
                        lat=np.concatenate([b for _, b in flat]).astype(np.float32))
    print("parcels: 저장", len(df))


JUSO_COLS = ["sgg_cd", "entrc_sn", "bjd_cd", "sido", "sgg", "emd", "road_cd", "road", "underground",
             "bldg_main", "bldg_sub", "bldg_name", "zip", "bldg_use", "bldg_group", "adm_dong", "x", "y"]


def juso():
    z = zipfile.ZipFile(RAW / "juso/202611_위치정보요약DB_전체분.zip")
    d = pd.read_csv(z.open(zmember(z, "entrc_gyunggi.txt")), sep="|", header=None, names=JUSO_COLS,
                    encoding="cp949", dtype=str)
    d = d[d["sgg"].str.startswith("화성시", na=False)].copy()
    d["lon"], d["lat"] = TO_WGS["5179"].transform(d.x.astype(float).values, d.y.astype(float).values)
    d.drop(columns=["x", "y"]).to_parquet(OUT / "juso_hwaseong.parquet", index=False)
    print("juso: 화성 출입구", len(d))


STORE_COLS = ["상가업소번호", "상호명", "지점명", "상권업종대분류명", "상권업종중분류명", "상권업종소분류명", "표준산업분류명",
              "시군구명", "행정동코드", "행정동명", "지번주소", "도로명주소", "건물명", "층정보", "경도", "위도"]


def stores():
    z = zipfile.ZipFile(RAW / "store/sangga_20260930.zip")
    d = pd.read_csv(z.open(next(i for i in z.infolist() if "경기" in zname(i))), usecols=STORE_COLS, dtype=str)
    d["경도"], d["위도"] = d["경도"].astype(float), d["위도"].astype(float)
    d.to_parquet(OUT / "stores_gyeonggi.parquet", index=False)  # 경기 전체: 맥도날드 검증용
    print("stores: 경기", len(d), "| AOI 안", int(in_aoi(d["경도"], d["위도"]).sum()))


ROAD_ADDR_RE = r"([가-힣A-Za-z0-9.·]+(?:로|길))\s*(\d+)(?:-(\d+))?"


def juso_key(road, main, sub):
    return f"{road}|{int(main)}|{int(sub) if isinstance(sub, str) and sub else 0}"


def permits():
    """인허가 좌표(EPSG:5174) → 위경도. 좌표가 빈 곳은 도로명주소를 주소DB 출입구와 맞춰 채운다(coord_src로 표시)."""
    j = pd.read_parquet(OUT / "juso_hwaseong.parquet")
    jk = pd.Series([juso_key(r, m, s) for r, m, s in zip(j.road, j.bldg_main, j.bldg_sub)])
    jxy = pd.DataFrame({"k": jk, "lon": j.lon.values, "lat": j.lat.values}).groupby("k")[["lon", "lat"]].median()
    for api in ["rest_cafes", "general_restaurants"]:
        d = pd.read_csv(RAW / f"permits/hwaseong_{api}.csv", dtype=str)
        x, y = pd.to_numeric(d.CRD_INFO_X, errors="coerce"), pd.to_numeric(d.CRD_INFO_Y, errors="coerce")
        d["lon"], d["lat"] = TO_WGS["5174"].transform(x.values, y.values)
        d["coord_src"] = np.where(x.notna(), "인허가 좌표", "")
        m = d.ROAD_NM_ADDR.fillna("").str.extract(ROAD_ADDR_RE)
        key = pd.Series([juso_key(a, b, c) if isinstance(a, str) else None for a, b, c in zip(m[0], m[1], m[2])], index=d.index)
        fill = d.lon.isna() & key.isin(jxy.index)
        d.loc[fill, "lon"] = jxy.loc[key[fill], "lon"].values
        d.loc[fill, "lat"] = jxy.loc[key[fill], "lat"].values
        d.loc[fill, "coord_src"] = "도로명주소 출입구로 채움"
        d.to_parquet(OUT / f"permits_{api}.parquet", index=False)
        print(f"permits {api}: {len(d)}건, 좌표 있음 {int(x.notna().sum())} + 주소로 채움 {int(fill.sum())} → 없음 {int(d.lon.isna().sum())}")


def misc():
    bus = pd.read_csv(RAW / "transit/bus_stops.csv", encoding="cp949")
    bus[in_aoi(bus["경도"], bus["위도"])].to_csv(OUT / "bus_stops_aoi.csv", index=False)
    pop = pd.read_csv(RAW / "population/admdong_pop_age.csv", encoding="cp949", dtype={"행정기관코드": str})
    pop[pop["행정기관코드"].str.startswith("4159")].to_csv(OUT / "admdong_pop_hwaseong.csv", index=False)
    apt = pd.read_csv(RAW / "housing/apt_complex_id.csv", encoding="cp949", dtype=str)
    apt[apt["필지고유번호"].str.startswith("4159", na=False)].to_csv(OUT / "apt_complex_hwaseong.csv", index=False)
    sale = pd.read_csv(RAW / "housing/applyhome_apt_sale.csv", encoding="cp949", dtype=str)
    sale[sale["공급위치"].str.contains("화성시", na=False)].to_csv(OUT / "apt_sale_hwaseong.csv", index=False)
    print("misc: 버스", int(in_aoi(bus["경도"], bus["위도"]).sum()), "| 인구 동", int(pop["행정기관코드"].str.startswith("4159").sum()))


ROAD_KEEP = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential",
             "motorway_link", "trunk_link", "primary_link", "secondary_link", "tertiary_link"}


def roads():
    """OSM 도로 → 선분 표(시작·끝 위경도, 도로 종류, 차로 수). 큰길 거리·교차로 계산용. (전처리 전용: osmium)"""
    import osmium
    rows = []
    fp = osmium.FileProcessor(str(RAW / "osm/south-korea-latest.osm.pbf")).with_locations().with_filter(
        osmium.filter.KeyFilter("highway"))
    for w in fp:
        if not isinstance(w, osmium.osm.Way) or w.tags.get("highway") not in ROAD_KEEP:
            continue
        pts = [(n.lon, n.lat) for n in w.nodes if n.location.valid()]
        if not pts or not any(in_aoi(x, y) for x, y in pts):
            continue
        lanes = w.tags.get("lanes", "")
        oneway = w.tags.get("oneway", "no") in ("yes", "1", "-1") or w.tags.get("highway") in ("motorway", "motorway_link")
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            rows.append((w.id, w.tags.get("highway"), w.tags.get("ref", ""), w.tags.get("name", ""),
                         lanes, oneway, x1, y1, x2, y2))
    d = pd.DataFrame(rows, columns=["way_id", "highway", "ref", "name", "lanes", "oneway", "lon1", "lat1", "lon2", "lat2"])
    d.to_parquet(OUT / "roads_aoi.parquet", index=False)
    print("roads: 선분", len(d), "| 도로(way)", d.way_id.nunique(), "| lanes 태그 있음", round((d.lanes != "").mean(), 3))


def traffic():
    """화성시 스마트 교차로 교통량(좌표 없음) → 교차로 이름을 OSM 지명·버스정류장 이름과 '정확히' 맞춰 위치를 찾는다.
    후보 점들이 300m 넘게 흩어져 있으면(같은 이름이 여러 곳) 버린다. 느슨한 일치는 '마도교차로→마도IC' 같은 오류를 내서 쓰지 않는다."""
    import osmium
    t = pd.read_csv(RAW / "traffic/hwaseong_smart_traffic.csv", encoding="utf-8-sig")
    daily = t.groupby(["교차로ID", "교차로명", "날짜"])["교통량"].sum().reset_index()   # 하루 = 모든 접근로 합
    agg = daily.groupby(["교차로ID", "교차로명"]).agg(vol_day=("교통량", "mean"), days=("날짜", "nunique"),
                                                   d0=("날짜", "min"), d1=("날짜", "max")).reset_index()
    pts = []
    fp = osmium.FileProcessor(str(RAW / "osm/south-korea-latest.osm.pbf"), osmium.osm.NODE).with_filter(osmium.filter.KeyFilter("name"))
    named = []
    for n in fp:
        if in_aoi(n.location.lon, n.location.lat):
            pts.append((n.tags.get("name").replace(" ", ""), n.location.lon, n.location.lat))
            named.append((n.id, n.tags.get("name"), n.tags.get("highway", ""), n.tags.get("junction", ""), n.location.lon, n.location.lat))
    pd.DataFrame(named, columns=["id", "name", "highway", "junction", "lon", "lat"]).to_parquet(OUT / "osm_named_nodes.parquet", index=False)
    bus = pd.read_csv(OUT / "bus_stops_aoi.csv")
    pts += [(str(a).replace(" ", ""), b, c) for a, b, c in zip(bus["정류장명"], bus["경도"], bus["위도"])]
    cand = pd.DataFrame(pts, columns=["name", "lon", "lat"])
    out = []
    for r in agg.itertuples():
        c = cand[cand.name == r.교차로명.replace(" ", "")]
        if not len(c):
            out.append((np.nan, np.nan, "이름 일치 없음"))
            continue
        lon, lat = c.lon.median(), c.lat.median()
        spread = np.hypot((c.lon - lon) * 88_700, (c.lat - lat) * 111_000).max()
        out.append((lon, lat, f"일치 {len(c)}점") if spread <= 300 else (np.nan, np.nan, f"같은 이름이 흩어짐 {spread:.0f}m"))
    agg[["lon", "lat", "match"]] = pd.DataFrame(out, index=agg.index)
    agg.to_csv(OUT / "traffic_intersections.csv", index=False)
    print(f"traffic: 교차로 {len(agg)}곳 중 위치 찾음 {int(agg.lon.notna().sum())}")


STEPS = dict(boundary=boundary, grid=grid, parcels=parcels, juso=juso, stores=stores, permits=permits, misc=misc,
             roads=roads, traffic=traffic)

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name in sys.argv[1:] or STEPS:
        STEPS[name]()
