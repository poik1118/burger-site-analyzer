"""core·geo 함수 테스트. 실행: cd app && python -m pytest -q"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import core  # noqa: E402
import geo  # noqa: E402

BYEONGJEOM = (37.205550, 127.037174)   # 화성병점DT (상가정보 좌표)


def test_ahp_consistency():
    for part in ["trade", "site"]:
        assert core.W[part]["CR"] < 0.1
        assert abs(sum(core.W[part]["weights"].values()) - 1) < 1e-3


def test_ahp_hierarchy():
    """두 층 AHP: 지표 가중치 = 묶음 가중치 × 묶음 안 가중치, 모든 행렬 CR < 0.1."""
    ah = core.CFG["trade"]["ahp"]
    w = core.W["trade"]
    assert all(x["CR"] < 0.1 for x in w["levels"])
    gw = dict(zip(ah["groups"]["order"], w["levels"][0]["weights"]))
    for name, members in ((g, ah["members"][g]["order"]) for g in ah["groups"]["order"]):
        assert sum(w["weights"][k] for k in members) == pytest.approx(gw[name], abs=2e-3)
    flat = core.part_weights({"order": ["a", "b"], "matrix": [[1, 3], [1 / 3, 1]]})
    assert flat["weights"] == {"a": 0.75, "b": 0.25}


def test_config_matches_judgments():
    """config.json 의 AHP 행렬이 data/ahp_judgments.json 응답의 기하평균과 같다 (scripts/09 재현)."""
    import json
    j = json.loads((Path(core.HERE).parent / "data" / "ahp_judgments.json").read_text(encoding="utf-8"))
    ah = core.CFG["trade"]["ahp"]
    mats = {"top": (core.CFG["top"]["order"], core.CFG["top"]["matrix"]), "site": (core.CFG["site"]["ahp"]["order"], core.CFG["site"]["ahp"]["matrix"]),
            "trade_groups": (ah["groups"]["order"], ah["groups"]["matrix"])}
    mats.update({g: (m["order"], m["matrix"]) for g, m in ah["members"].items()})
    for q in j["questions"]:
        order, m = mats[q["level"]]
        g = float(np.exp(np.mean(np.log(list(q["v"].values())))))
        assert m[order.index(q["a"])][order.index(q["b"])] == pytest.approx(g, abs=1e-3), q["id"]


def test_ahp_known_matrix():
    w, lam, ci, cr = core.ahp([[1, 3], [1 / 3, 1]])
    assert np.allclose(w, [0.75, 0.25])


def test_midrank_percentile_ties():
    ref = [0, 0, 0, 10]
    assert core.midrank_pct(ref, [0])[0] == pytest.approx(37.5)   # 0보다 작은 0개 + 같은 3개의 절반
    assert core.midrank_pct(ref, [100])[0] == 100


def test_outside_hwaseong_coord_raises():
    with pytest.raises(geo.InputError):
        core.analyze(37.5665, 126.9780)        # 서울시청
    with pytest.raises(geo.InputError):
        core.analyze(37.1497, 127.0775)        # 오산시


def test_outside_address_raises():
    for q in ["경기도 오산시 경기대로 174", "서울특별시 중구 세종대로 110", "수원시 영통구 덕영대로 1495"]:
        with pytest.raises(geo.InputError):
            geo.geocode(q)


def test_unknown_address_raises():
    for q in ["화성시 없는로 1", "아무 말"]:
        with pytest.raises(geo.InputError):
            geo.geocode(q)


def test_geocode_road_and_jibun():
    r = geo.geocode("경기도 화성시 효행구 효행로 269 1층 맥도날드")
    assert "효행로 269" in r["matched"] and abs(r["lat"] - 37.2238) < 0.002
    j = geo.geocode("화성시 병점동 372-1")
    assert "병점동 372-1" in j["matched"] and j["parcel"] is not None


def test_existing_store_scores_high_and_dt():
    r = core.analyze(*BYEONGJEOM)
    assert r["parcel"]["address"].endswith("병점동 372-1")
    assert r["knockout"]["status"] == "가능" and r["knockout"]["dt_possible"]
    assert r["percentile"] > 90
    assert r["context"]["nearest_mcdonalds"][0]["distance_m"] < 50


def test_score_matches_formula():
    """JSON 숫자만으로 매뉴얼 수식을 다시 계산하면 같은 값이 나와야 한다 (채점 방식)."""
    r = core.analyze(37.2085, 126.8186)
    ind, w = r["indicators"], r["weights"]
    trade = sum(v["weight"] * v["score"] for v in ind.values() if v["part"] == "trade")
    site_used = [v for v in ind.values() if v["part"] == "site" and v["score"] is not None]
    site = sum(v["weight"] * v["score"] for v in site_used) / sum(v["weight"] for v in site_used)
    assert trade == pytest.approx(r["trade_score"], abs=0.02)
    assert site == pytest.approx(r["site_score"], abs=0.02)
    assert w["top"]["trade"] * trade + w["top"]["site"] * site == pytest.approx(r["score"], abs=0.02)


def test_knockout_rules():
    base = {"zone1": "제2종일반주거지역", "zone2": "지정되지않음", "in_gb": False, "in_agri_promo": False,
            "in_agri_protect": False, "area_m2": 1500.0, "road_side": "중로한면"}
    assert core.knockout(base)["status"] == "가능"
    assert core.knockout({**base, "zone1": "생산관리지역"})["status"] == "불가"
    assert core.knockout({**base, "zone1": "자연녹지지역", "in_gb": True})["status"] == "불가"
    # 경계도는 개발제한구역인데 토지특성 용도지역은 주거 → 두 자료 불일치(해제 취락) → 불가가 아니라 조건부
    assert core.knockout({**base, "in_gb": True})["status"] == "조건부"
    assert core.knockout({**base, "in_agri_promo": True})["status"] == "불가"
    assert core.knockout({**base, "zone1": "계획관리지역"})["status"] == "조건부"
    assert core.knockout({**base, "area_m2": 800.0})["dt_possible"] is False
    assert core.knockout({**base, "road_side": "맹지"})["dt_possible"] is False
    assert core.knockout(None)["status"] == "판정불가"


def test_different_sites_give_different_results():
    a = core.analyze(*BYEONGJEOM)
    b = core.analyze(37.2085, 126.8186)
    assert a["score"] != b["score"] and a["strengths"] != b["strengths"]


def test_missing_site_values_not_filled():
    raw = pd.concat([core.trade_raw([127.0], [37.2]), core.site_raw([-1], [127.0], [37.2])], axis=1)
    sc = core.indicator_scores(raw)
    assert sc[["road_side", "lot_area_m2", "shape", "slope"]].isna().all(axis=None)
    total, t, s = core.composite(sc)
    assert not np.isnan(s.iat[0])       # 거리 지표 2개로 부지 점수는 계산 (결측 지표는 가중치 재분배)


def test_geocode_coords_and_names():
    assert geo.geocode("37.2055, 127.0372")["is_coord"]
    c = geo.geocode("127.0372,37.2055")                   # 순서가 바뀐 좌표
    assert c["lat"] == pytest.approx(37.2055) and c["lon"] == pytest.approx(127.0372)
    assert "이름" in geo.geocode("화성시청")["method"]
    assert "여울동" in geo.geocode("경기도 화성시 동탄구 오산동 1022")["matched"]   # 옛 법정동 이름
    assert "만세로" in geo.geocode("향남읍 31만세로 1114")["matched"]              # '3.1만세로' 표기 차이
    with pytest.raises(geo.InputError):
        geo.geocode("봉담읍")                                # 너무 넓은 주소


def test_api_routes():
    from fastapi.testclient import TestClient
    import main
    c = TestClient(main.app)
    assert c.get("/").status_code == 200                                   # 지도 화면
    assert c.get("/dashboard").status_code == 200                          # 콘솔
    assert c.get("/manual").content[:4] == b"%PDF"                          # 매뉴얼 기본 = PDF (과제 규격)
    m = c.get("/manual", params={"format": "html"})
    assert m.status_code == 200 and "text/html" in m.headers["content-type"] and "AHP" in m.text
    r = c.get("/경기도 화성시 효행구 효행로 269")                            # 링크 뒤에 바로 주소 → PDF
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    h = c.get("/report/coord", params={"lat": 37.2055, "lon": 127.0372, "format": "html"})
    assert 'data-score="' in h.text and "data-nearest-store" in h.text      # 지도 화면이 읽는 속성
    j = c.get("/37.2055,127.0372", params={"format": "json"}).json()       # 링크 뒤에 바로 좌표
    assert j["dong"] == "병점1동"
    ip = c.get("/report/address", params={"q": "효행로 269", "format": "json", "input_lat": 37.2245, "input_lon": 126.9735}).json()
    assert ip["input_point"]["distance_m"] > 0
    assert c.get("/report/address", params={"q": "경기도 오산시 경기대로 174"}).status_code == 400
    assert c.get("/report/coord", params={"lat": 37.5, "lon": 127.0}).status_code == 400
    assert c.get("/api/history").json()[0]["route"]
    for u, p in [("/api/geocode", {"q": "병점동 372-1"}), ("/api/reverse", {"lat": 37.2, "lon": 126.83}),
                 ("/api/nearby", {"lat": 37.2, "lon": 126.83}), ("/api/suggest", {"q": "와우안길"}), ("/api/stores", {}), ("/api/boundary", {})]:
        assert c.get(u, params=p).status_code == 200


def test_water_inside_city_is_hold_not_400():
    """SGIS 경계 안 수면·간척지(필지 없음)는 400 이 아니라 '판정 보류'."""
    r = core.analyze(37.16, 126.7904)
    assert r["level"] == "-" and r["parcel"] is None


def test_coord_is_converted_to_nearest_store_address():
    """과제 규격: 위경도 → 가장 가까운 상가 주소로 바꿔 분석, 바꾼 주소와 거리를 표시. 수면 좌표도 400 이 아니라 근처 상가 주소로."""
    for lat, lon in [(37.2245, 126.9735), (37.16, 126.7904)]:
        addr, slat, slon, d = geo.nearest_store_address(lat, lon)
        r = core.analyze_coord(lat, lon)
        ip = r["input_point"]
        assert addr in ip["how"] and ip["lat"] == lat and ip["distance_m"] >= 0
        assert abs(r["lat"] - slat) * geo.KY < 250 and abs(r["lon"] - slon) * geo.KX < 250   # 바꾼 상가 주소 자리에서 분석
    with pytest.raises(geo.InputError, match="행정경계 밖"):
        core.analyze_coord(37.5, 127.0)


def _ctx(overlap=0.0, here=()):
    return {"cannibal": {"overlap": overlap, "caution": core.CAL["caution"], "warning": core.CAL["warning"],
                         "calib_n": core.CAL["n"], "existing_here": list(here)}}


def test_opinion_adjustments():
    """등급 조정 규칙: 기본 = 백분위 구간, 자기잠식 경고 → B 상한, 형태 없음 → C 이하, 계획관리 → B 상한, 탈락 → X."""
    ok = {"status": "가능", "dt_possible": True, "checks": []}
    hot = pd.Series({"pop_1km": 90.0, "emp_1km": 90.0, "food_retail_500m": 90.0})
    cold = pd.Series({"pop_1km": 10.0, "emp_1km": 10.0, "food_retail_500m": 10.0})
    assert core.opinion(ok, 95, hot, _ctx())[1] == "A"
    assert core.opinion(ok, 75, hot, _ctx())[1] == "B"
    assert core.opinion(ok, 90, hot, _ctx())[1] == "A" and core.opinion(ok, 89.9, hot, _ctx())[1] == "B"   # 경계값
    assert core.opinion(ok, 100, hot, _ctx())[1] == "A"
    assert core.opinion(ok, 95, hot, _ctx(core.CAL["warning"] + 0.01))[1] == "B"
    caution = core.opinion(ok, 95, hot, _ctx((core.CAL["caution"] + core.CAL["warning"]) / 2))
    assert caution[1] == "A" and any("주의" in n for n in caution[2])
    no_dt = {**ok, "dt_possible": False}
    assert core.opinion(no_dt, 95, cold, _ctx())[1] == "C"           # 형태 없음 → C 이하
    assert core.opinion(no_dt, 95, hot, _ctx())[3].startswith("인라인")
    plan = {**ok, "status": "조건부", "checks": [("용도지역 계획관리지역", "조건부", "")]}
    assert core.opinion(plan, 95, hot, _ctx())[1] == "B"
    assert core.opinion({**ok, "status": "불가", "checks": [("x", "불가", "y")]}, 95, hot, _ctx())[1] == "X"
    here = core.opinion(ok, 95, hot, _ctx(0.0, [{"name": "테스트점", "distance_m": 5}]))
    assert any("이미 맥도날드" in n for n in here[2])


def test_cannibal_bounds_and_self_exclusion():
    c = core.cannibal(BYEONGJEOM[1], BYEONGJEOM[0])               # 기존 매장 자리: 자기 자신은 빼고 계산
    assert c["existing_here"] and 0 <= c["overlap"] < 0.5
    far = core.cannibal(126.70, 37.12)                            # 서신면: 1km 핵심 상권 밖
    assert far["overlap"] == 0 and not far["existing_here"]
    assert 0 < core.CAL["caution"] < core.CAL["warning"] < 1


def test_grade_uses_restaurant_reference():
    r = core.analyze(*BYEONGJEOM)
    assert r["percentile_city"] >= r["percentile"]                # 음식점 자리 기준이 더 엄격
    assert "음식점" in r["percentile_basis"]
    assert len(core.COMM) >= 1000


def test_parse_coords_edges():
    assert geo.parse_coords("0,0") == (0.0, 0.0)
    assert geo.parse_coords("37,127") == (37.0, 127.0)
    assert geo.parse_coords("(37.2 127.0)") == (37.2, 127.0)
    assert geo.parse_coords("372 1") is None                     # 정수 두 개를 띄어 쓴 것은 좌표 아님
    with pytest.raises(geo.InputError):
        core.analyze(0, 0)


def test_geocode_hints_and_aliases():
    with pytest.raises(geo.InputError, match="비슷한 도로명"):
        geo.geocode("효헹로 269")                                 # 도로명 가운데 오타
    with pytest.raises(geo.InputError, match="효행로"):
        geo.geocode("효행료 269")                                 # 끝 글자 오타
    with pytest.raises(geo.InputError, match="오산시"):
        geo.geocode("오산시청")
    assert "행정복지센터" in geo.geocode("우정읍사무소")["matched"]


def test_parcel_without_land_info_uses_neighbour():
    g = geo.geocode("동탄역")
    r = core.analyze(g["lat"], g["lon"], g)
    assert r["level"] in "ABCD" and "근사" in r["parcel_method"]


def test_api_bad_inputs():
    from fastapi.testclient import TestClient
    import main
    c = TestClient(main.app)
    assert c.get("/report/coord", params={"lat": "nan", "lon": "nan", "format": "json"}).status_code == 400
    assert c.get("/api/reverse", params={"lat": "inf", "lon": 127}).status_code == 400
    assert c.get("/api/suggest", params={"q": "효행", "limit": -3}).status_code == 400    # 검증 실패도 400 + 한국어 이유
    assert c.get("/api/history", params={"n": -5}).status_code == 400
    bad = c.get("/report/coord", params={"lat": "abc", "lon": 127})
    assert bad.status_code == 400 and "위도" in bad.json()["detail"]
    assert "경도(lon) 값이 없습니다" in c.get("/report/coord", params={"lat": 37.2}).json()["detail"]
    for bot in ["/.env", "/wp-login.php", "/admin/config.yml"]:
        assert c.get(bot).status_code == 404
    e = c.get("/아무 말", headers={"accept": "text/html"})
    assert e.status_code == 400 and "static/fonts/fonts.css" in e.text and "비슷한" not in e.text[:200]
    x = c.get("/<script>alert(1)</script>", headers={"accept": "text/html"})
    assert "<script>alert" not in x.text


def test_non_build_jimok_is_knocked_out():
    """지번으로 고른 학교용지·공원·도로 필지는 점수와 무관하게 '불가'(X)."""
    for q in ["화성시 새솔동 12", "화성시 새솔동 83"]:
        p = geo.geocode(q)
        r = core.analyze(p["lat"], p["lon"], place=p)
        assert r["parcel"]["jimok"] in geo.NON_BUILD and r["level"] == "X", (q, r["parcel"]["jimok"], r["level"])


def test_parcel_shape_is_text():
    r = core.analyze(*BYEONGJEOM)
    assert r["parcel"]["shape"] is None or isinstance(r["parcel"]["shape"], str)


def test_bare_other_city_names_and_corrupt_parcels_rejected():
    for q in ["서울", "수원", "오산", "용인 기흥구"]:
        with pytest.raises(geo.InputError):
            geo.geocode(q)
    assert geo._outside_reason("동탄 오산동") is None and geo._outside_reason("서신면 용인리") is None   # 부분 문자열·화성 지명은 타 시군 아님
    assert not geo.in_hwaseong(37.985436, 126.953411)   # 원자료 좌표 오류 필지(위도 37.98)


def test_burger_brands_not_counted_as_food_retail():
    assert not core._FR["상호명"].str.contains(core.BURGER_BRAND_RE, na=False).any()
    assert core._BG["상호명"].str.contains("버거킹", na=False).any()
    assert not core.STORES.duplicated(["상호명", "지점명", "lon", "lat"]).any()


def test_existing_store_only_same_spot():
    """같은 자리(50m 안)만 기존 매장으로 보고 빼며 의견도 '기존 매장 자리'. 130m 떨어진 다른 필지는 기존 매장과 겹침을 그대로 계산."""
    here = core.analyze(*BYEONGJEOM)
    assert here["context"]["cannibal"]["existing_here"] and here["opinion"].startswith("기존 매장 자리")
    lat, lon = BYEONGJEOM[0], BYEONGJEOM[1] + 130 / geo.KX
    near = core.cannibal(lon, lat)
    assert not near["existing_here"] and near["overlap"] >= near["warning"]


def test_validation_weights_match_model():
    import json
    v = json.loads((core.D / "validation.json").read_text(encoding="utf-8"))
    for part in ["trade", "site"]:
        for k, w in core.W[part]["weights"].items():
            assert abs(v["v6"]["ahp_weight"][k] - w * core.W["top"]["weights"][part]) < 2e-3, k


def test_flow_context_is_reference_only():
    r = core.analyze(*BYEONGJEOM)
    fl = r["context"]["dong"]["flow"]
    assert fl["of"] == 29 and 1 <= fl["rank_density"] <= 29 and fl["per_hour_10_21"] > 0
    assert "flow" not in r["indicators"]
