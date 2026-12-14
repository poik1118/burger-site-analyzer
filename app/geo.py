"""위치 처리: 화성시 경계 검사, 주소 → 좌표, 좌표 → 주소, 좌표 → 필지. 인터넷 없이 app/data 파일만 쓴다.

좌표는 WGS84 위경도. 거리는 위도 37.2° 부근 평면 근사(KX, KY m/도)로 계산한다 — 화성시 안 3km 거리에서 오차 0.1% 미만.
"""
import json
import difflib
import re
from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.path import Path as MplPath
from scipy.spatial import cKDTree

D = Path(__file__).parent / "data"
KX, KY = 88_665.0, 110_950.0          # 경도 1도, 위도 1도의 m (위도 37.2° 기준)
LON0, LAT0 = 127.0, 37.2
NON_BUILD = {"도로", "하천", "구거", "제방", "유지", "철도용지", "수도용지",   # 건물을 지을 수 없는 지목
             "공원", "학교용지", "묘지", "사적지"}                          # 지목 변경 없이는 음식점을 낼 수 없는 지목


class InputError(ValueError):
    """화성시 밖·찾을 수 없는 주소 → API는 400으로 돌려준다."""


def to_xy(lon, lat):
    return np.column_stack([(np.asarray(lon, float) - LON0) * KX, (np.asarray(lat, float) - LAT0) * KY])


# ---------- 화성시 경계 (행정동 29개 다각형) ----------
_DONG = []
for f in json.loads((D / "boundary.geojson").read_text(encoding="utf-8"))["features"]:
    g = f["geometry"]
    polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
    name = f["properties"]["adm_nm"].split()[-1]
    gu = f["properties"]["sggnm"].replace("화성시", "")
    _DONG.append((name, gu, [MplPath(np.asarray(p[0])) for p in polys], [[MplPath(np.asarray(h)) for h in p[1:]] for p in polys]))


# 화성시 안/밖 판정: SGIS 읍면동 경계(2025-06-30, 수면·간척지 포함)
_CITY = []
for f in json.loads((D / "hwaseong_boundary.geojson").read_text(encoding="utf-8"))["features"]:
    g = f["geometry"]
    for p in (g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]):
        _CITY.append((MplPath(np.asarray(p[0])), [MplPath(np.asarray(h)) for h in p[1:]]))


_V = np.vstack([o.vertices for o, _ in _CITY])
CITY_BBOX = (_V[:, 0].min() - 0.01, _V[:, 0].max() + 0.01, _V[:, 1].min() - 0.01, _V[:, 1].max() + 0.01)   # lon0, lon1, lat0, lat1


def _in_bbox(lat, lon):
    """화성시 경계 사각형(±0.01°) 안 — 원자료 좌표가 잘못 기록된 필지(양감면 신왕리 6개, 위도 37.98)를 걸러 냄."""
    return CITY_BBOX[0] <= lon <= CITY_BBOX[1] and CITY_BBOX[2] <= lat <= CITY_BBOX[3]


def _in_city_polygon(lat, lon):
    return any(o.contains_point((lon, lat)) and not any(h.contains_point((lon, lat)) for h in hs) for o, hs in _CITY)


def which_dong(lat, lon):
    """좌표가 들어 있는 화성시 행정동 (구, 동). 밖이면 None."""
    for name, gu, outers, holes in _DONG:
        for o, hs in zip(outers, holes):
            if o.contains_point((lon, lat)) and not any(h.contains_point((lon, lat)) for h in hs):
                return gu, name
    return None


# ---------- 필지 (토지특성 + 경계) ----------
PARCELS = pd.read_parquet(D / "parcels.parquet")
_R = np.load(D / "parcel_rings.npz")
_OFF, _RLON, _RLAT = _R["offsets"], _R["lon"], _R["lat"]
_PTREE = cKDTree(to_xy(PARCELS.lon, PARCELS.lat))


def _ring(i):
    a, b = _OFF[i], _OFF[i + 1]
    return MplPath(np.column_stack([_RLON[a:b], _RLAT[a:b]]))


def parcel_at(lat, lon):
    """좌표가 들어 있는 필지 번호. 중심점이 가까운 필지 40개를 다각형 안 검사. 없으면 None."""
    _, idx = _PTREE.query(to_xy([lon], [lat])[0], k=40)
    for i in idx:
        if i < len(PARCELS) and _ring(i).contains_point((lon, lat)):
            return int(i)
    return None


def in_hwaseong(lat, lon):
    """화성시 안인가: SGIS 경계 안이거나, 화성시 필지(토지특성) 안이면 화성시로 본다 (경계 간략화로 가장자리 필지가 빠지는 것 방지)."""
    return _in_city_polygon(lat, lon) or (_in_bbox(lat, lon) and parcel_at(lat, lon) is not None)


def locate(lat, lon):
    """(구, 동, 설명). 행정동 경계 안이면 그 행정동, 아니면 가장 가까운 필지의 법정 읍·면·동, 그것도 3km 밖이면 수면·간척지."""
    d = which_dong(lat, lon)
    if d:
        return d[0], d[1], "행정동 경계(2026-10)"
    dist, i = _PTREE.query(to_xy([lon], [lat])[0])
    if dist <= 3000:
        t = PARCELS.addr.iat[int(i)].split()
        return t[2], t[3], f"행정동 경계 밖(수면·간척지·경계선 부근) — {dist:,.0f}m 떨어진 가장 가까운 필지의 법정 읍·면·동"
    return "", "수면·간척지", "행정동 경계 밖이고 3km 안에 필지 없음"


def _usable(j):
    """평가에 쓸 수 있는 필지: 건축 가능 지목이고 토지특성(용도지역) 정보가 있음."""
    return PARCELS.jimok.iat[j] not in NON_BUILD and PARCELS.jimok.iat[j] != "" and PARCELS.zone1.iat[j] != ""


def site_parcel(lat, lon):
    """평가할 필지와 그 방법. 도로·하천·공원 위 좌표이거나 토지특성 정보가 없는 필지(역사 등)면
    가장 가까운 평가 가능 필지(중심점 50m 안, 정보 없는 필지면 150m 안)로 옮기고 밝힌다."""
    i = parcel_at(lat, lon)
    if i is not None and _usable(i):
        return i, "좌표가 들어 있는 필지"
    d, idx = _PTREE.query(to_xy([lon], [lat])[0], k=200)
    # 토지특성이 아예 없는 필지(신규 개발지 등, 1만여 곳)면 큰 필지가 많아 150m까지 넓혀 찾고 '근사'로 밝힘
    reach = 150 if (i is None or PARCELS.zone1.iat[i] == "") else 50
    for dist, j in zip(d, idx):
        if dist <= reach and _usable(j):
            if i is None:
                what = "필지 경계 밖"
            elif PARCELS.zone1.iat[i] == "":
                what = "토지특성 정보가 없는 필지"
            else:
                what = f"지목 '{PARCELS.jimok.iat[i]}' 필지"
            approx = " (근사 — 현장 필지와 다를 수 있음)" if dist > 50 else ""
            return int(j), f"입력 좌표가 {what} → 중심점이 {dist:.0f}m 떨어진 가장 가까운 평가 가능 필지{approx}"
    if i is not None:
        return i, "좌표가 들어 있는 필지 (건축 가능 지목 아님 또는 토지특성 정보 없음 · 가까이 대신할 필지 없음)"
    return None, "50m 안에 필지 없음"


def parcel_info(i):
    r = PARCELS.iloc[i]
    return {"pnu": r.pnu, "address": f"{r.addr} {'산 ' if r.pnu[10] == '2' else ''}{r.jibun}", "jimok": r.jimok,
            "area_m2": None if pd.isna(r.area_m2) else float(r.area_m2), "zone1": r.zone1, "zone2": r.zone2,
            "landuse": r.landuse, "height": r.height, "shape": r["shape"], "road_side": r.road_side,
            "price_won_m2": None if pd.isna(r.price_won_m2) else float(r.price_won_m2),
            "in_gb": bool(r.in_gb), "in_industrial": bool(r.in_industrial),
            "in_agri_promo": bool(r.in_agri_promo), "in_agri_protect": bool(r.in_agri_protect),
            "lat": float(r.lat), "lon": float(r.lon)}


# ---------- 도로명주소 (주소DB 출입구 좌표) ----------
JUSO = pd.read_parquet(D / "juso.parquet")
JUSO["bldg_sub"] = JUSO.bldg_sub.fillna("0")
JUSO["key"] = JUSO.road + "|" + JUSO.bldg_main.astype(int).astype(str) + "|" + JUSO.bldg_sub.astype(int).astype(str)
_JTREE = cKDTree(to_xy(JUSO.lon, JUSO.lat))

ROAD_RE = re.compile(r"([가-힣A-Za-z0-9·.]+(?:로|길))\s*(\d+)(?:\s*-\s*(\d+))?")
JIBUN_RE = re.compile(r"([가-힣0-9]+(?:동|리|가))\s+(산\s*)?(\d+)(?:\s*-\s*(\d+))?")
HWASEONG_GU = {"만세구", "효행구", "병점구", "동탄구"}


def _road_text(r):
    sub = f"-{r.bldg_sub}" if str(r.bldg_sub) not in ("0", "") else ""
    name = f" ({r.bldg_name})" if isinstance(r.bldg_name, str) and r.bldg_name else ""
    return f"경기도 {r.sgg} {r.emd if r.emd.endswith(('읍', '면')) else ''} {r.road} {r.bldg_main}{sub}{name}".replace("  ", " ")


def _outside_reason(q):
    """'오산시', '수원시 영통구'처럼 화성시가 아닌 시·군·구가 적혀 있으면 그 이름."""
    toks = re.findall(r"[가-힣]+(?:특별시|광역시|특별자치시|시|군|구)(?=\s|$|\d)", q)
    toks += re.findall(r"([가-힣]{1,4}(?:시|군|구))(?:청|청사)(?=\s|$)", q)      # '오산시청' 같은 관공서 이름
    for tok in toks:
        if tok in ("화성시", "경기도") or tok in HWASEONG_GU or tok.endswith("도시"):
            continue
        return tok
    for tok in q.split():   # '서울', '수원 영통'처럼 시·군을 접미사 없이 단독으로 적은 경우 (부분 문자열은 보지 않음 → '오산동'·'금오산' 영향 없음)
        if tok in OTHER_CITIES:
            return tok
    return None


OTHER_CITIES = {"서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "수원", "성남", "의정부", "안양", "부천", "광명", "평택",
                "동두천", "안산", "고양", "과천", "구리", "남양주", "오산", "시흥", "군포", "의왕", "하남", "용인", "파주", "이천", "안성",
                "김포", "양주", "포천", "여주", "연천", "가평", "양평", "천안", "아산", "당진", "청주", "춘천", "강릉", "원주", "제주"}


# 색인 (요청마다 51만 필지를 훑지 않도록 미리 만든다)
_norm_road = lambda r: re.sub(r"[.·ㆍ]", "", r)          # '3.1만세로' = '3·1만세로' = '31만세로'
JUSO["nkey"] = JUSO.road.map(_norm_road) + "|" + JUSO.bldg_main.astype(int).astype(str) + "|" + JUSO.bldg_sub.astype(int).astype(str)
_JUSO_BY_ROAD = {k: v for k, v in JUSO.groupby(JUSO.road.map(_norm_road)).groups.items()}
_JUSO_BY_KEY = {k: i for i, k in zip(JUSO.index[::-1], JUSO.nkey[::-1])}
OLD_PLACE = {"오산동": "여울동"}   # 2026 동탄구 신설 때 바뀐 법정동 이름 (상가정보 2026-09는 옛 이름 사용 — 필지 대조로 확인)
_PLACE = PARCELS.addr.str.split().str[-1]
_JIBUN_IDX = pd.Series(PARCELS.index, index=pd.MultiIndex.from_arrays([_PLACE, PARCELS.jibun, PARCELS.pnu.str[10] == "2"])).sort_index()
PLACES = pd.read_parquet(D / "places.parquet")
_PLACE_KEYS = sorted(set(PLACES.key))
_DONG_NAMES = {n for n, *_ in _DONG} | set(_PLACE.unique()) | {"오산동"}
COORD_RE = re.compile(r"^\s*\(?\s*(-?\d{1,3}(?:\.\d+)?)\s*([,/ ])\s*(-?\d{1,3}(?:\.\d+)?)\s*\)?\s*$")
SRC_RANK = {"도로명주소DB 건물명": 0, "상가정보 건물명": 1, "OpenStreetMap 지명": 2}


def parse_coords(q):
    """'37.2, 126.83' · '126.83,37.2'(순서 바뀜) · '(37.2 126.83)' → (lat, lon). 좌표 모양이 아니면 None."""
    m = COORD_RE.match(q or "")
    if not m:
        return None
    if m.group(2) == " " and "." not in m.group(1) + m.group(3):
        return None                       # '372 1' 처럼 정수 두 개를 띄어 쓴 것은 좌표로 보지 않음
    a, b = float(m.group(1)), float(m.group(3))
    return (b, a) if 120 < a < 135 and 30 < b < 45 else (a, b)


def _road_hit(road, main, sub):
    road = _norm_road(road)
    idx = _JUSO_BY_ROAD.get(road)
    if idx is None:
        near = difflib.get_close_matches(road, list(_JUSO_BY_ROAD), n=3, cutoff=0.6)
        return None, f"도로명 '{road}'이(가) 화성시 도로명주소DB(2026-11)에 없습니다" + (f" — 비슷한 도로명: {', '.join(near)}" if near else "")
    k = _JUSO_BY_KEY.get(f"{road}|{main}|{sub}")
    if k is not None:
        r = JUSO.loc[k]
        return {"lat": float(r.lat), "lon": float(r.lon), "matched": _road_text(r),
                "method": "도로명주소 위치정보요약DB(2026-11) 정확 일치 — 건물 출입구 좌표"}, None
    same = JUSO.loc[idx]
    nums = same.bldg_main.astype(int) * 10000 + same.bldg_sub.astype(int)
    r = same.loc[(nums - (main * 10000 + sub)).abs().idxmin()]
    if abs(int(r.bldg_main) - main) <= 10:
        return {"lat": float(r.lat), "lon": float(r.lon), "matched": _road_text(r),
                "method": f"근사: '{road} {main}{'-' + str(sub) if sub else ''}'이 주소DB에 없어 같은 도로에서 번호가 가장 가까운 건물({_road_text(r)})의 출입구 좌표"}, None
    return None, f"'{road}'에 {main}번 근처(±10) 건물이 주소DB에 없습니다"


def _jibun_hit(q0, place, san, main, sub):
    jb = main + (f"-{sub}" if sub else "")
    renamed = place in OLD_PLACE
    place = OLD_PLACE.get(place, place)
    try:
        cand = PARCELS.loc[np.atleast_1d(_JIBUN_IDX.loc[(place, jb, san)])]
    except KeyError:
        other = (place, jb, not san) in _JIBUN_IDX.index
        hint = (f" — '{place} {'' if san else '산 '}{jb}'은(는) 있습니다. {'일반 지번' if san else '임야(산)'}을 말씀하신 건가요?" if other else "")
        return None, f"화성시 '{place}'에 지번 {'산 ' if san else ''}{jb}이 없습니다" + hint
    cand = cand[[_in_bbox(a, b) for a, b in zip(cand.lat, cand.lon)]]
    if not len(cand):
        return None, f"화성시 '{place} {'산 ' if san else ''}{jb}' 필지는 원자료(토지특성) 좌표가 화성시 밖으로 잘못 기록되어 있어 분석할 수 없습니다 — 근처 도로명주소나 위경도로 입력해 주세요"
    toks = [t for t in q0.split() if t.endswith(("읍", "면"))]
    if len(cand) > 1 and toks:  # 같은 리 이름이 다른 읍·면에도 있으면(내리·덕우리 등) 입력의 읍·면으로 고른다
        narrowed = cand[[all(t in a.split() for t in toks) for a in cand.addr]]
        cand = narrowed if len(narrowed) else cand
    r, i = cand.iloc[0], int(cand.index[0])
    note = f" (같은 지번 {len(cand)}곳 중 첫 번째 — 읍·면을 함께 적으면 정확해집니다)" if len(cand) > 1 else ""
    if renamed:
        note += f" · 옛 법정동 이름을 현재 이름({place})으로 바꿔 찾음"
    return {"lat": float(r.lat), "lon": float(r.lon), "matched": f"{r.addr} {'산 ' if san else ''}{jb}",
            "method": "토지특성정보·연속지적도(2026-11) 지번 정확 일치 — 필지 중심점" + note, "parcel": i}, None


def _name_hit(q0):
    """건물·장소 이름: 공백을 뺀 이름이 정확히 같은 곳 → 없으면 이름에 입력이 들어 있는 곳 중 가장 짧은 이름."""
    key = re.sub(r"\s", "", re.sub(r"^(경기도\s+|경기\s+)?(화성시\s+)?((만세|효행|병점|동탄)구\s+)?", "", q0.strip()))
    key = re.sub(r"(읍|면|동)(사무소|주민센터)$", r"\1행정복지센터", key)      # 옛 이름 → 지금 이름
    if len(key) < 2:
        return None
    exact = PLACES[PLACES.key == key]
    how = "정확 일치"
    if not len(exact):
        exact = PLACES[PLACES.key.str.contains(key, regex=False)]
        how = f"이름에 '{key}'가 들어간 {len(exact)}곳 중 가장 짧은 이름"
    if not len(exact):
        return None
    exact = exact.assign(L=exact.key.str.len(), R=exact.src.map(SRC_RANK)).sort_values(["L", "R"])
    r = exact.iloc[0]
    return {"lat": float(r.lat), "lon": float(r.lon), "matched": f"{r['name']} (건물·장소 이름)",
            "method": f"근사: 주소 대신 이름으로 찾음 — {r.src} {how}. 정확한 평가는 도로명·지번 주소를 넣으세요"}


def geocode(q):
    """주소 → 좌표. 순서: 좌표 모양 → 도로명(도로명+건물번호) → 지번(동·리+번지) → 건물·장소 이름. 층·호·상호가 붙어도 된다."""
    q0 = re.sub(r"\s+", " ", (q or "").strip())
    c = parse_coords(q0)
    if c:
        return {"lat": c[0], "lon": c[1], "matched": None, "method": "입력이 좌표 모양이라 그대로 사용", "is_coord": True}
    other = _outside_reason(q0)
    if other:
        raise InputError(f"화성시 밖 주소입니다: '{other}'가 적혀 있습니다. 이 서비스는 경기도 화성시만 분석합니다.")
    q1 = re.sub(r"(\S+(?:로|길))\s+(\d+번길)", r"\1\2", q0)       # '경기대로 1004번길' → '경기대로1004번길'
    q1 = re.sub(r"(\d+)\s*번지", r"\1", q1)
    why = []
    for m in ROAD_RE.finditer(q1):
        hit, err = _road_hit(m.group(1), int(m.group(2)), int(m.group(3) or 0))
        if hit:
            return hit
        why.append(err)
    for m in JIBUN_RE.finditer(q1):
        if m.group(1) not in _DONG_NAMES:
            continue
        hit, err = _jibun_hit(q0, m.group(1), bool(m.group(2)), m.group(3), m.group(4))
        if hit:
            return hit
        why.append(err)
    if not why:
        toks = [t for t in q0.split() if t in _DONG_NAMES or t in HWASEONG_GU or t in ("화성시", "경기도", "경기")]
        if len(toks) == len(q0.split()):   # 행정구역 이름만 적힌 경우 (예: '봉담읍', '화성시 동탄구')
            raise InputError(f"주소가 너무 넓습니다: '{q0}'만으로는 위치를 정할 수 없습니다. 도로명+건물번호(예: 효행로 269)나 지번(예: 병점동 372-1)을 넣어 주세요.")
        hit = _name_hit(q0)
        if hit:
            return hit
        if toks:
            raise InputError(f"주소가 너무 넓습니다: '{toks[-1]}'만으로는 위치를 정할 수 없습니다. 도로명+건물번호(예: 효행로 269)나 지번(예: 병점동 372-1)을 넣어 주세요.")
    if why:
        raise InputError("주소를 찾지 못했습니다: " + " / ".join(why))
    key = re.sub(r"\s", "", q0)
    near = difflib.get_close_matches(key, _PLACE_KEYS, n=3, cutoff=0.6) if 2 <= len(key) <= 30 else []
    for tok in re.findall(r"[가-힣0-9·.]*[가-힣][가-힣0-9·.]*", q0):     # '효행료 269' 처럼 도로명 끝 글자가 틀린 경우
        near += [r for r in difflib.get_close_matches(_norm_road(tok), list(_JUSO_BY_ROAD), n=2, cutoff=0.6) if r not in near]
    raise InputError("주소를 좌표로 바꾸지 못했습니다: '도로명 + 건물번호'(예: 효행로 269), '동·리 + 지번'(예: 병점동 372-1), 건물 이름, 또는 '위도, 경도'가 필요합니다."
                     + (f" 비슷한 이름·도로명: {', '.join(near[:4])}" if near else ""))


STORE_ADDR = pd.read_csv(D / "store_address_index.csv").fillna("")   # 상가 주소 색인 (상가정보 2026-09 화성시 건물별, scripts/04 가 만듦)
_STREE = cKDTree(to_xy(STORE_ADDR.lon, STORE_ADDR.lat))


def nearest_store_address(lat, lon):
    """좌표 → 가장 가까운 상가 주소 (주소 문자열, 색인 좌표, 거리 m)."""
    d, k = _STREE.query(to_xy([lon], [lat])[0])
    r = STORE_ADDR.iloc[int(k)]
    return (r.road_address or r.jibun_address), float(r.lat), float(r.lon), round(float(d))


def reverse_geocode(lat, lon):
    """좌표 → 가장 가까운 도로명주소 건물 출입구와 거리."""
    d, k = _JTREE.query(to_xy([lon], [lat])[0])
    r = JUSO.iloc[int(k)]
    return {"matched": _road_text(r), "distance_m": round(float(d)), "method": "입력 좌표 그대로 사용 (주소는 가장 가까운 건물 출입구)"}
