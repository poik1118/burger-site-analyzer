"""지표 계산·점수. FastAPI·matplotlib을 import하지 않는다 (pytest로 바로 테스트, 배치 스크립트에서 그대로 재사용).

흐름: 좌표 → 필지 찾기 → 0단계 탈락 검사 → 상권 지표 6개 + 부지 지표 6개(원값) → 지표 점수(0~100)
      → AHP 가중합 = 종합 점수 → 화성시 기준 집합 대비 백분위 → 등급·매장 형태·자기잠식 → 의견·이유.
수식은 매뉴얼(/manual)과 config.json이 같은 값을 쓴다.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

import geo
from geo import InputError, to_xy

HERE = Path(__file__).parent
D = HERE / "data"
CFG = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
RI = {1: 0.0, 2: 0.0, 3: 0.58, 4: 0.90, 5: 1.12, 6: 1.24, 7: 1.32, 8: 1.41, 9: 1.45}   # Saaty 무작위 지수


# ---------- AHP ----------
def ahp(matrix):
    """쌍대비교 행렬 → (가중치, λmax, CI, CR). 최대 고유값의 고유벡터를 합 1로 정규화 (Saaty 2008)."""
    a = np.asarray(matrix, float)
    vals, vecs = np.linalg.eig(a)
    i = int(np.argmax(vals.real))
    w = np.abs(vecs[:, i].real)
    w = w / w.sum()
    n = len(a)
    lam = float(vals[i].real)
    ci = (lam - n) / (n - 1) if n > 2 else 0.0
    cr = ci / RI[n] if RI[n] else 0.0
    return w, lam, ci, cr


def part_weights(ah):
    """AHP 설정 하나 → {'weights', 'lambda_max', 'CI', 'CR', 'levels'}.
    평평한 구조: order + matrix. 두 층 구조: groups(묶음 비교) + members(묶음 안 비교) → 지표 가중치 = 묶음 가중치 × 묶음 안 가중치.
    두 층이면 CR은 모든 행렬 중 가장 큰 값(하나라도 0.1 넘으면 실패)."""
    if "groups" not in ah:
        w, lam, ci, cr = ahp(ah["matrix"])
        lv = [{"name": "all", "order": ah["order"], "weights": np.round(w, 4).tolist(), "lambda_max": round(lam, 4), "CI": round(ci, 4), "CR": round(cr, 4)}]
        return {"weights": dict(zip(ah["order"], np.round(w, 4).tolist())), "lambda_max": round(lam, 4), "CI": round(ci, 4), "CR": round(cr, 4), "levels": lv}
    g = ah["groups"]
    gw, lam, ci, cr = ahp(g["matrix"])
    lv = [{"name": "groups", "order": g["order"], "weights": np.round(gw, 4).tolist(), "lambda_max": round(lam, 4), "CI": round(ci, 4), "CR": round(cr, 4)}]
    glob = {}
    for name, x in zip(g["order"], gw):
        m = ah["members"][name]
        w2, l2, c2, r2 = ahp(m["matrix"])
        lv.append({"name": name, "order": m["order"], "weights": np.round(w2, 4).tolist(), "lambda_max": round(l2, 4), "CI": round(c2, 4), "CR": round(r2, 4)})
        glob.update({k: x * y for k, y in zip(m["order"], w2)})
    assert set(glob) == set(ah["order"]), "AHP members 가 order 의 지표와 다름"
    return {"weights": {k: round(float(glob[k]), 4) for k in ah["order"]}, "lambda_max": round(lam, 4), "CI": round(ci, 4),
            "CR": max(x["CR"] for x in lv), "levels": lv}


def weights():
    out = {part: part_weights(CFG[part]["ahp"]) for part in ["trade", "site"]}
    w, *_ = ahp(CFG["top"]["matrix"])
    out["top"] = {"weights": dict(zip(CFG["top"]["order"], np.round(w, 4).tolist()))}
    return out


W = weights()
IND = {i["key"]: i for part in ["trade", "site"] for i in CFG[part]["indicators"]}


# ---------- 데이터 ----------
GRID = pd.read_parquet(D / "grid_100m.parquet")
_GXY = to_xy(GRID.lon, GRID.lat)
_GTREE = cKDTree(_GXY)
_POP = GRID.pop_2024.to_numpy(float)
_GROW = (GRID.pop_2024 - GRID.pop_2019).to_numpy(float)
_EMP = GRID.emp_2024.to_numpy(float)
_HH = GRID.hh_2024.to_numpy(float)

STORES = pd.read_parquet(D / "stores_aoi.parquet")
BRANDS = {"롯데리아": "롯데리아", "버거킹": "버거킹", "맘스터치": "맘스터치", "KFC": "KFC|케이에프씨", "노브랜드버거": r"노브랜드\s?버거",
          "프랭크버거": r"프랭크\s?버거", "맥도날드": "맥도날드"}
BURGER_BRAND_RE = "|".join(BRANDS.values())     # 버거 프랜차이즈 상호 (인허가·상가정보 공통 — 05·06 스크립트도 이 값을 씀)
# 버거집 = 소분류 '버거'(피자 오분류 제외) + 다른 업종으로 등록된 버거 브랜드(맥도날드 '경양식' 등)
_BURGER = (STORES["상권업종소분류명"].eq("버거") & ~STORES["상호명"].str.contains("피자|파파존스", na=False)) \
    | STORES["상호명"].str.contains(BURGER_BRAND_RE, na=False)
_FR = STORES[~_BURGER]                           # 500m 음식·소매 점포 수 (버거집은 경쟁점이라 뺌)
_FRTREE = cKDTree(to_xy(_FR.lon, _FR.lat))
_BG = STORES[_BURGER].copy()
_BG["brand"] = "기타 버거"
for b, pat in BRANDS.items():
    _BG.loc[_BG["상호명"].str.contains(pat, na=False), "brand"] = b
_BG = _BG[_BG.brand != "맥도날드"]   # 맥도날드는 아래 MCD(중복 제거본)로 따로 본다
_BGTREE = cKDTree(to_xy(_BG.lon, _BG.lat))

BUS = pd.read_parquet(D / "bus_stops.parquet")
_BUSTREE = cKDTree(to_xy(BUS.lon, BUS.lat))
MCD = pd.read_csv(D / "mcdonalds.csv")
_MXY = to_xy(MCD.lon, MCD.lat)
_MTREE = cKDTree(_MXY)
_R = np.load(D / "major_roads.npz")
_ROADTREE = cKDTree(to_xy(_R["lon"], _R["lat"]))
JUNC = pd.read_csv(D / "major_junctions.csv")
_JTREE = cKDTree(to_xy(JUNC.lon, JUNC.lat))
TRAFFIC = pd.read_csv(D / "traffic.csv")
_TTREE = cKDTree(to_xy(TRAFFIC.lon, TRAFFIC.lat))
AGE = pd.read_csv(D / "admdong_age.csv")
FLOW = pd.read_csv(D / "flow_dong.csv")          # 행정동 유동인구 (경기도 통신 2026-08) — 점수 제외, 보고서 참고
_REF_PATH = D / "reference.parquet"
REF = pd.read_parquet(_REF_PATH) if _REF_PATH.exists() else None
_COMM_PATH = D / "reference_commercial.parquet"     # 등급의 분모: 영업 중 음식점 자리 (05_reference.py)
COMM = pd.read_parquet(_COMM_PATH) if _COMM_PATH.exists() else None
_CAL_PATH = D / "cannibal_calib.json"                # 자기잠식 기준값: 기존 맥도날드끼리의 겹침 분포 (05_reference.py)
CAL = json.loads(_CAL_PATH.read_text(encoding="utf-8")) if _CAL_PATH.exists() else {"caution": 0.15, "warning": 0.25, "n": 0}


# ---------- 원값 계산 (한 점이든 2만 점이든 같은 함수) ----------
def _ball_sum(tree, xy, r, vals=None, chunk=400):
    """각 점에서 반경 r(m) 안 대상의 합(vals) 또는 개수. 격자는 격자 '중심'이 반경 안이면 포함."""
    out = np.zeros(len(xy))
    for s in range(0, len(xy), chunk):
        idx = tree.query_ball_point(xy[s:s + chunk], r)
        out[s:s + chunk] = [vals[i].sum() if vals is not None else len(i) for i in idx]
    return out


def trade_raw(lon, lat):
    xy = to_xy(lon, lat)
    return pd.DataFrame({
        "pop_3km": _ball_sum(_GTREE, xy, 3000, _POP),
        "pop_1km": _ball_sum(_GTREE, xy, 1000, _POP),
        "emp_1km": _ball_sum(_GTREE, xy, 1000, _EMP),
        "pop_growth_3km": _ball_sum(_GTREE, xy, 3000, _GROW),
        "food_retail_500m": _ball_sum(_FRTREE, xy, 500),
        "bus_500m": _ball_sum(_BUSTREE, xy, 500),
    })


def site_raw(parcel_idx, lon, lat):
    """필지 번호 배열(없으면 -1)과 좌표 → 부지 원값. 범주 값이 '지정되지않음'·빈칸이면 None(결측)."""
    xy = to_xy(lon, lat)
    p = geo.PARCELS
    idx = np.asarray(parcel_idx)
    ok = idx >= 0
    take = lambda col: np.where(ok, p[col].to_numpy()[np.where(ok, idx, 0)], None)
    clean = lambda a: [None if (v is None or v in ("", "지정되지않음") or (isinstance(v, float) and np.isnan(v))) else v for v in a]
    return pd.DataFrame({
        "road_side": clean(take("road_side")),
        "major_road_m": _ROADTREE.query(xy)[0],
        "lot_area_m2": clean(take("area_m2")),
        "junction_m": _JTREE.query(xy)[0],
        "shape": clean(take("shape")),
        "slope": clean(take("height")),
    })


# ---------- 지표 점수 (0~100) ----------
def midrank_pct(ref, x):
    """기준 집합에서 x보다 작은 비율 + 같은 비율의 절반 (×100). 동점(예: 인구 0)이 많아도 치우치지 않음."""
    ref = np.sort(np.asarray(ref, float))
    x = np.asarray(x, float)
    lo, hi = np.searchsorted(ref, x, "left"), np.searchsorted(ref, x, "right")
    return 100 * (lo + 0.5 * (hi - lo)) / len(ref)


def indicator_scores(raw, ref=None):
    """원값 DataFrame → 지표 점수 DataFrame. 연속 지표 = 기준 집합 대비 백분위(거리는 가까울수록 높게),
    범주 지표 = config의 감정평가 서열 점수, 대지 면적 = 계단 규칙. 결측은 NaN으로 남긴다(몰래 채우지 않음)."""
    ref = REF if ref is None else ref
    out = pd.DataFrame(index=raw.index)
    for k, spec in IND.items():
        v = raw[k]
        kind = spec.get("kind", "pct")
        if kind == "ordinal":
            out[k] = [spec["scores"].get(x, np.nan) if x is not None else np.nan for x in v]
        elif kind == "rule":
            out[k] = [np.nan if x is None or pd.isna(x) else max(s for a, s in spec["rule"] if float(x) >= a) for x in v]
        elif kind == "distance":
            out[k] = 100 - midrank_pct(ref[k], v.astype(float))
        else:
            out[k] = midrank_pct(ref[k], v.astype(float))
    return out


def composite(scores):
    """종합 = w_상권 × Σ(상권 가중치 × 점수) + w_부지 × Σ(부지 가중치 × 점수).
    부지 지표가 결측이면 그 지표를 빼고 남은 부지 가중치를 합 1로 다시 나눈다 (보고서에 결측 지표를 밝힘).
    부지 지표가 모두 결측이면 종합 점수를 내지 않는다(NaN)."""
    parts = {}
    for part in ["trade", "site"]:
        w = pd.Series(W[part]["weights"])
        s = scores[w.index]
        avail = s.notna()
        wsum = (avail * w).sum(axis=1)
        parts[part] = (s.fillna(0) * w).sum(axis=1) / wsum.where(wsum > 0)
    t = W["top"]["weights"]
    return t["trade"] * parts["trade"] + t["site"] * parts["site"], parts["trade"], parts["site"]


# ---------- 0단계 탈락 검사 ----------
def _py(m2):
    """㎡ → 평 (반올림 정수)."""
    return round(m2 / 3.3058)


def knockout(pi):
    """필지 정보 → {'status': 가능|조건부|불가|판정불가, 'checks': [(항목, 결과, 근거)]}. 두 출처 중 하나라도 걸리면 불가."""
    k = CFG["knockout"]
    if pi is None or not pi["zone1"]:
        return {"status": "판정불가", "checks": [("토지특성 정보", "없음", "토지특성정보에 이 필지의 용도지역이 없음 → 토지이음에서 확인 필요")], "dt_possible": None}
    checks, status = [], "가능"
    if pi.get("jimok") in geo.NON_BUILD:
        checks.append((f"지목 {pi['jimok']}", "불가", "지목상 건물을 지을 수 없는 땅 (공간정보관리법 지목: 도로·하천·구거·공원·학교용지·묘지 등) — 지목 변경 전에는 출점 불가"))
        status = "불가"
    zones = [z for z in [pi["zone1"], pi["zone2"]] if z and z != "지정되지않음"]
    for z in zones:
        if z in k["불가"]:
            checks.append((f"용도지역 {z}", "불가", k["불가"][z]))
            status = "불가"
        elif z in k["조건부"]:
            checks.append((f"용도지역 {z}", "조건부", k["조건부"][z]))
            status = "조건부" if status == "가능" else status
        else:
            checks.append((f"용도지역 {z}", "가능", "국토계획법 시행령 별표 4~14·17, 화성시 도시계획 조례 (제2종 근린생활시설 허용)"))
    if pi["in_gb"] and "개발제한구역" not in zones:
        if any(t in z for z in zones for t in ("주거", "상업", "공업")):
            # 두 자료가 어긋남: 토지특성(필지 단위, 2026-11)은 도시지역, 경계도(vworld)는 개발제한구역 → 해제 취락 경계부로 보임
            checks.append(("개발제한구역 경계(vworld) 안 — 토지특성 용도지역과 불일치", "조건부",
                           f"토지특성정보는 {'·'.join(zones)}(해제 취락으로 보임), 경계도는 개발제한구역 → 토지이음에서 확인 필요"))
            status = "조건부" if status == "가능" else status
        else:
            checks.append(("개발제한구역 경계(vworld) 안", "불가", k["불가"]["개발제한구역"]))
            status = "불가"
    for col, name in [("in_agri_promo", "농업진흥구역"), ("in_agri_protect", "농업보호구역")]:
        if pi[col]:
            checks.append((f"{name}(농업진흥지역도 2025-12) 안", "불가", k["agri"]))
            status = "불가"
    a = pi["area_m2"]
    dt_area = a is not None and a >= k["dt_min_area_m2"]
    dt_road = pi["road_side"] in k["dt_roads"]
    checks.append(("대지 면적", f"{a:,.0f}㎡ ({a / 3.3058:,.0f}평)" if a else "정보 없음",
                   f"DT 최소 {_py(k['dt_min_area_m2'])}평({k['dt_min_area_m2']:,}㎡) 충족" if dt_area
                   else f"{_py(k['dt_min_area_m2'])}평 미만 → DT 불가, 인라인형만 검토 (한국맥도날드 공식 임차조건)"))
    checks.append(("도로 접면", pi["road_side"] or "정보 없음",
                   "DT 차량 진출입 가능(소로 이상)" if dt_road else "세로·맹지 → DT 차량 진출입 어려움"))
    return {"status": status, "checks": checks, "dt_possible": bool(dt_area and dt_road and status != "불가")}


# ---------- 상황 정보 (점수에는 넣지 않음) ----------
def huff_overlap(xy, store_xy):
    """Huff 흡인 확률로 본 상권 겹침: 새 매장이 반경 radius_m 안에서 끌어올 인구 중, 기존 매장(store_xy)의
    핵심 상권(served_radius_m) 안에 사는 인구의 비율. 반환 (겹침 비율, 끌어올 인구)."""
    c = CFG["cannibal"]
    cells = _GTREE.query_ball_point(xy, c["radius_m"])
    if not cells:
        return 0.0, 0.0
    gx, pop = _GXY[cells], _POP[cells]
    d_new = np.maximum(np.hypot(*(gx - xy).T), c["min_dist_m"])
    if len(store_xy) == 0:
        return 0.0, float(pop.sum())
    d_old = np.maximum(np.hypot(gx[:, None, 0] - store_xy[None, :, 0], gx[:, None, 1] - store_xy[None, :, 1]), c["min_dist_m"])
    a_new, a_old = d_new ** -c["huff_beta"], (d_old ** -c["huff_beta"]).sum(1)
    cap = pop * a_new / (a_new + a_old)
    served = (d_old <= c["served_radius_m"]).any(1)
    tot = cap.sum()
    return (float(cap[served].sum() / tot) if tot else 0.0), float(tot)


def cannibal(lon, lat):
    """자기잠식. 후보지 self_radius_m 안의 맥도날드는 '이미 이 자리에서 영업 중'으로 보고 계산에서 뺀다
    (기존 매장 주소를 넣으면 자기 자신과 100% 겹친다고 나오지 않게). 기준값은 CAL(기존 매장끼리의 겹침 분포)."""
    c = CFG["cannibal"]
    xy = to_xy([lon], [lat])[0]
    d = np.hypot(*(_MXY - xy).T)
    here = d <= c["self_radius_m"]
    ov, cap = huff_overlap(xy, _MXY[~here])
    return {"overlap": ov, "captured_pop": cap, "caution": CAL["caution"], "warning": CAL["warning"], "calib_n": CAL["n"],
            "existing_here": [{"name": MCD.name.iat[j], "distance_m": round(float(d[j]))} for j in np.flatnonzero(here)]}


def context(lon, lat):
    xy = to_xy([lon], [lat])[0]
    d, k = _MTREE.query(xy, k=3)
    near = [{"name": MCD.name.iat[j], "distance_m": round(float(dd)), "is_dt": bool(MCD.is_dt.iat[j])} for dd, j in zip(d, k)]
    comp = {}
    for r in (1000, 3000):
        idx = _BGTREE.query_ball_point(xy, r)
        comp[f"{r // 1000}km"] = _BG.brand.iloc[idx].value_counts().to_dict() if idx else {}
    td, tk = _TTREE.query(xy)
    t = TRAFFIC.iloc[int(tk)]
    traffic = {"name": t["교차로명"], "distance_m": round(float(td)), "vol_day": round(float(t.vol_day)),
               "period": f"{t.d0}~{t.d1}", "days": int(t.days)}
    dong = geo.which_dong(lat, lon)
    age = AGE[AGE["읍면동명"] == dong[1]] if dong else AGE.iloc[0:0]
    fl = FLOW[FLOW["읍면동명"] == dong[1]] if dong else FLOW.iloc[0:0]
    hh = _ball_sum(_GTREE, xy[None, :], 1000, _HH)[0]
    return {"nearest_mcdonalds": near, "mcd_within_3km": int(len(_MTREE.query_ball_point(xy, 3000))),
            "competitors": comp, "traffic_nearest": traffic, "households_1km": round(float(hh)),
            "dong": None if not dong else {"gu": dong[0], "name": dong[1],
                                            "age_10_39_share": float(age["10_39세_비율"].iat[0]) if len(age) else None,
                                            "pop": int(age["인구"].iat[0]) if len(age) else None,
                                            "as_of": age["기준연월"].iat[0] if len(age) else None,
                                            "flow": None if not len(fl) else {"per_hour_10_21": round(float(fl.flow_10_21.iat[0])),
                                                                              "per_km2": round(float(fl.flow_per_km2.iat[0])),
                                                                              "rank_density": int(fl.rank_density.iat[0]), "of": len(FLOW),
                                                                              "as_of": fl["기준연월"].iat[0]}},
            "cannibal": cannibal(lon, lat)}


# ---------- 의견·이유 ----------
def grade(pct):
    for g in CFG["grades"]:
        if pct >= g["min_pct"]:
            return g
    return CFG["grades"][-1]


def _fmt(k, v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "정보 없음"
    if isinstance(v, str):
        return v
    return f"{v:,.0f}{IND[k]['unit']}"


def reasons(raw, sc):
    """지표 점수가 높은/낮은 것을 골라 숫자를 넣은 문장으로 → 후보지마다 문장이 달라진다."""
    strong, weak = [], []
    for part in ["trade", "site"]:   # 상권·부지에서 각각 2개씩 → 한쪽 지표만 나열되지 않게
        w = W[part]["weights"]
        rows = sorted([(k, sc[k], raw[k]) for k in w if not pd.isna(sc[k])], key=lambda r: (-r[1], -w[r[0]]))
        strong += [f"{IND[k]['name']} {_fmt(k, v)} (지표 점수 {s:.0f}/100)" for k, s, v in rows if s >= 70][:2]
        weak += [f"{IND[k]['name']} {_fmt(k, v)} (지표 점수 {s:.0f}/100)" for k, s, v in sorted(rows, key=lambda r: (r[1], -w[r[0]])) if s <= 30][:2]
    return strong, weak


def opinion(ko, pct, sc, ctx):
    """등급(백분위) → 탈락·형태·자기잠식으로 조정. 조정마다 이유를 남긴다."""
    notes = []
    if ko["status"] == "불가":
        return "출점 불가", "X", ["0단계 탈락: " + "; ".join(f"{a} → {c}" for a, b, c in ko["checks"] if b == "불가")], "해당 없음"
    if ko["status"] == "판정불가" or pct is None:
        return "판정 보류", "-", ["필지의 토지특성 정보가 없어 부지 점수를 낼 수 없음 — 토지이음 확인 후 재평가"], "판정 불가"
    g = grade(pct)
    order = [x["level"] for x in CFG["grades"]]
    lv = order.index(g["level"])
    trade_hot = max(sc["pop_1km"], sc["emp_1km"], sc["food_retail_500m"])
    if ko["dt_possible"]:
        form = "DT(드라이브스루)형 가능"
    elif trade_hot >= CFG["inline_min_pct"]:
        form = "인라인형만 검토 (DT 조건 미달, 근거리 수요·집객은 상위권)"
        notes.append(f"대지 {_py(CFG['knockout']['dt_min_area_m2'])}평 미만 또는 세로·맹지라 DT 불가 → 근거리 수요가 높아 인라인(건물 1층 80평 이상)형으로 검토")
    else:
        form = "적합한 매장 형태 없음"
        lv = max(lv, order.index("C"))
        notes.append(f"DT 조건({_py(CFG['knockout']['dt_min_area_m2'])}평·소로 이상)을 못 갖췄고 근거리 수요·집객도 상위 {100 - CFG['inline_min_pct']}% 밖 "
                     "→ 등급을 '보류' 이하로 낮춤")
    cn = ctx["cannibal"]
    ov, cau, war = cn["overlap"], cn["caution"], cn["warning"]
    if cn["existing_here"]:
        notes.append(f"이 자리({CFG['cannibal']['self_radius_m']}m 안)에 이미 맥도날드 {', '.join(x['name'] for x in cn['existing_here'])}이 영업 중 "
                     "— 신규 출점 대상이 아님. 그 매장은 자기잠식 계산에서 빼고 자리 자체의 적합도만 평가")
    if ov >= war:
        lv = min(len(order) - 1, max(lv, order.index("B")))
        notes.append(f"자기잠식 경고: 예상 고객의 {ov:.0%}가 기존 맥도날드 1km 핵심 상권 안 — 기존 매장 {cn['calib_n']}곳 중 90%보다 많이 겹침"
                     f"(기준 {war:.0%}) → 최고 등급을 '조건부'로 제한")
    elif ov >= cau:
        notes.append(f"자기잠식 주의: 예상 고객의 {ov:.0%}가 기존 맥도날드 1km 핵심 상권 안 — 기존 매장의 절반보다 많이 겹침(주의 {cau:.0%}, 경고 {war:.0%})")
    cond = [a for a, b, _ in ko["checks"] if b == "조건부"]
    if any(z in a for a in cond for z in CFG["knockout"]["cap_zones"]):
        lv = max(lv, order.index("B"))
        notes.append("용도지역이 조건부(" + ", ".join(cond) + ") — 집수구역 여부를 확인해야 함 → 인허가 협의 전까지 최고 등급 '조건부'")
    elif cond:
        notes.append("용도지역이 조건부(" + ", ".join(cond) + ") — DT 매장 규모(바닥면적 300~500㎡)는 조건을 충족하는 것으로 봄")
    g = CFG["grades"][lv]
    label = f"기존 매장 자리 (적합도 {g['label']})" if cn["existing_here"] else g["label"]
    return label, g["level"], notes, form


# ---------- 한 지점 분석 ----------
def analyze_coord(lat, lon):
    """위경도 입력(과제 규격): 가장 가까운 상가 주소로 바꾼 뒤 그 주소를 분석하고, 바꾼 주소와 거리를 보고서에 밝힌다.
    상가 주소는 도로명주소DB로 다시 찾아 주소 입력(/report/address)과 같은 위치가 되게 하고, 못 찾거나 200m 넘게 어긋나면 색인 좌표를 쓴다."""
    lat, lon = float(lat), float(lon)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise InputError(f"위경도 범위가 잘못되었습니다: lat={lat}, lon={lon}")
    if not geo.in_hwaseong(lat, lon):
        raise InputError(f"화성시 행정경계 밖의 좌표입니다: lat={lat}, lon={lon} (SGIS 읍면동 경계 2025-06-30 기준). 이 서비스는 경기도 화성시만 분석합니다.")
    addr, slat, slon, _ = geo.nearest_store_address(lat, lon)
    try:
        place = geo.geocode(addr)
        if np.hypot((place["lon"] - slon) * geo.KX, (place["lat"] - slat) * geo.KY) > 200:
            raise InputError("색인 좌표와 어긋남")
    except InputError:
        place = {"lat": slat, "lon": slon, "matched": addr, "method": "상가 주소 색인(상가정보 2026-09) 건물 좌표"}
    place["input"] = f"위경도 {lat}, {lon} → 가장 가까운 상가 주소 {addr}"
    res = analyze(place["lat"], place["lon"], place)
    d = float(np.hypot((lon - res["lon"]) * geo.KX, (lat - res["lat"]) * geo.KY))
    res["input_point"] = {"lat": lat, "lon": lon, "distance_m": round(d), "how": f"가장 가까운 상가 주소({addr})로 바꿔 분석"}
    return res


def analyze(lat, lon, place=None):
    """좌표(+주소 변환 정보) → 보고서 JSON. 화성시 밖이면 InputError."""
    lat, lon = float(lat), float(lon)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise InputError(f"위경도 범위가 잘못되었습니다: lat={lat}, lon={lon}")
    if not geo.in_hwaseong(lat, lon):
        raise InputError(f"화성시 행정경계 밖의 좌표입니다: lat={lat}, lon={lon} (SGIS 읍면동 경계 2025-06-30 기준). 이 서비스는 경기도 화성시만 분석합니다.")
    dong = geo.locate(lat, lon)
    if REF is None:
        raise RuntimeError("기준 집합(app/data/reference.parquet)이 없습니다: python scripts/05_reference.py 를 먼저 실행하세요.")
    place = dict(place or geo.reverse_geocode(lat, lon))
    if place.get("parcel") is not None:
        pidx, pmethod = place["parcel"], "지번으로 찾은 필지"
    else:
        pidx, pmethod = geo.site_parcel(lat, lon)
    pi = geo.parcel_info(pidx) if pidx is not None else None
    ko = knockout(pi)
    raw = pd.concat([trade_raw([lon], [lat]), site_raw([pidx if pidx is not None else -1], [lon], [lat])], axis=1)
    sc = indicator_scores(raw)
    total, tpart, spart = composite(sc)
    raw0, sc0 = raw.iloc[0], sc.iloc[0]
    total0 = None if pd.isna(total.iat[0]) else float(total.iat[0])
    grade_ref = COMM["total"] if COMM is not None else REF["total"]
    pct = None if total0 is None else float(midrank_pct(grade_ref, [total0])[0])
    pct_city = None if total0 is None else float(midrank_pct(REF["total"], [total0])[0])
    ctx = context(lon, lat)
    label, level, notes, form = opinion(ko, pct, sc0, ctx)
    strong, weak = reasons(raw0, sc0)
    missing = [IND[k]["name"] for k in IND if pd.isna(sc0[k])]
    ind = {}
    for part in ["trade", "site"]:
        for k, w in W[part]["weights"].items():
            v = raw0[k]
            ind[k] = {"name": IND[k]["name"], "part": part, "raw": None if v is None or (not isinstance(v, str) and pd.isna(v)) else (v if isinstance(v, str) else round(float(v), 1)),
                      "unit": IND[k]["unit"], "score": None if pd.isna(sc0[k]) else round(float(sc0[k]), 2), "weight": w}
    return {
        "input": place.get("input"), "lat": lat, "lon": lon, "gu": dong[0], "dong": dong[1], "dong_method": dong[2],
        "address": place.get("matched"), "location_method": place.get("method") + (f" ({place['distance_m']}m)" if "distance_m" in place else ""),
        "parcel": pi, "parcel_method": pmethod,
        "knockout": {"status": ko["status"], "dt_possible": ko["dt_possible"],
                     "checks": [{"item": a, "result": b, "basis": c} for a, b, c in ko["checks"]]},
        "indicators": ind, "missing_indicators": missing,
        "trade_score": None if pd.isna(tpart.iat[0]) else round(float(tpart.iat[0]), 2),
        "site_score": None if pd.isna(spart.iat[0]) else round(float(spart.iat[0]), 2),
        "score": None if total0 is None else round(total0, 2),
        "percentile": None if pct is None else round(pct, 1),
        "percentile_city": None if pct_city is None else round(pct_city, 1),
        "percentile_basis": f"영업 중 음식점 자리 {len(COMM):,}곳" if COMM is not None else f"출점 가능 필지 {len(REF):,}곳",
        "level": level, "opinion": label, "store_form": form, "notes": notes,
        "strengths": strong, "weaknesses": weak, "context": ctx,
        "analogs": analogs(sc0, lon, lat),
        "weights": {p: W[p]["weights"] for p in ["trade", "site", "top"]},
        "formula": (f"score = {W['top']['weights']['trade']}×trade_score + {W['top']['weights']['site']}×site_score; "
                    "trade_score = Σ w_i×s_i (상권 6개), site_score = Σ w_j×s_j / Σ w_j (결측 제외 부지 지표); "
                    f"s = 출점 가능 필지 {len(REF):,}곳 대비 중간순위 백분위(연속), 거리 지표는 100-백분위, 범주·면적은 config 표; "
                    "percentile(등급) = 영업 중 음식점 자리의 종합 점수 대비 중간순위 백분위, percentile_city = 출점 가능 필지 대비"),
        "reference": CFG["reference"]["desc"],
        "grade_reference": CFG["grade_reference"]["desc"],
    }


def analogs(sc, lon, lat, k=3):
    """상권 지표 점수가 가장 비슷한 기존 맥도날드 k곳 (경기 남부, 상권 지표 6개의 유클리드 거리). 후보지 200m 안 매장(자기 자신)은 뺀다."""
    path = D / "mcd_scores.csv"
    if not path.exists():
        return []
    m = pd.read_csv(path)
    m = m[np.hypot((m.lon - lon) * geo.KX, (m.lat - lat) * geo.KY) > 200]
    keys = list(W["trade"]["weights"])
    d = np.sqrt(((m[keys] - sc[keys].astype(float).values) ** 2).sum(axis=1))
    m = m.assign(dist=d).nsmallest(k, "dist")
    return [{"name": r["name"], "sgg": r["시군구명"], "is_dt": bool(r.is_dt), "similarity_dist": round(float(r.dist), 1),
             "trade_score": round(float(r.trade_score), 1)} for _, r in m.iterrows()]
