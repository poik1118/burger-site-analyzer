"""06. 검증 — 정답이 없는 입지 점수를 실제 자료로 확인한다. 결과: app/data/validation.json (+ data/results/*.csv)

V1 기존 매장 vs 기준 집합: 화성시 맥도날드·버거 프랜차이즈 자리 점수가 무작위 출점 가능 필지보다 높은가 (AUROC)
V2 경기 남부 맥도날드 상권: 화성 밖 맥도날드(분석 범위 안쪽 3km)도 상권 점수가 사람 사는 무작위 격자보다 높은가
V3 음식점 생존: 화성시 패스트푸드·음식점 인허가 중 3년 안 폐업 자리 vs 3년 이상 영업 자리 점수 차이
V4 폐업한 맥도날드(동탄나루점) 자리 점수
V5 민감도: AHP 가중치 ±20% 무작위 500회, 상권·부지 비중 0.3~0.7, 반경 변경, 동일 가중치
V6 로지스틱 회귀(출현-배경) 가중치와 AHP 가중치 비교, 구(區) 단위 공간 교차검증
V7 등급 분포: 서비스와 같은 analyze()로 기존 매장·음식점 자리·출점 가능 필지의 최종 등급(조정 포함)이 고르게 갈리는가
V8 자기잠식 기준값: 기존 맥도날드끼리의 겹침 분포(05_reference.py가 만든 cannibal_calib.json)
V9 버거 경쟁점 감점 여부: 버거집이 경쟁점을 피하는가 · 경쟁점이 폐업을 늘리는가 · 감점하면 검증이 좋아지는가
가중치는 매장 위치를 보지 않고(AHP) 정했으므로 V1~V4는 학습에 쓰지 않은 자료로 하는 외부 검증이다.
실행: python scripts/06_validate.py   (scikit-learn은 이 검증 스크립트에서만 쓴다)
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import mannwhitneyu, spearmanr

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
sys.path.insert(0, str(APP))
import core  # noqa: E402
import geo  # noqa: E402

RES = ROOT / "data" / "results"
RNG = np.random.default_rng(42)
REF = core.REF


def auc(pos, neg):
    """AUROC = P(양성 점수 > 음성 점수) (Mann-Whitney U / n1n2), 동점은 절반."""
    pos, neg = np.asarray(pos, float), np.asarray(neg, float)
    pos, neg = pos[~np.isnan(pos)], neg[~np.isnan(neg)]
    u, p = mannwhitneyu(pos, neg, alternative="greater")
    return round(float(u / (len(pos) * len(neg))), 3), float(p)


def score_points(lon, lat, parcels=None):
    """좌표 묶음 → 지표 원값·점수·종합 (API의 analyze와 같은 함수 사용)."""
    lon, lat = np.asarray(lon, float), np.asarray(lat, float)
    if parcels is None:
        parcels = np.array([geo.site_parcel(a, b)[0] for a, b in zip(lat, lon)], dtype=object)
        parcels = np.array([-1 if p is None else p for p in parcels])
    raw = pd.concat([core.trade_raw(lon, lat), core.site_raw(parcels, lon, lat)], axis=1)
    sc = core.indicator_scores(raw)
    total, t, s = core.composite(sc)
    pct = core.midrank_pct(core.COMM["total"], total.fillna(-1))      # 등급 백분위 (영업 중 음식점 자리 기준)
    pct_city = core.midrank_pct(REF["total"], total.fillna(-1))       # 출점 가능 필지 기준 (참고)
    return raw, sc, pd.DataFrame({"total": total, "trade": t, "site": s, "pct": np.where(total.isna(), np.nan, pct),
                                  "pct_city": np.where(total.isna(), np.nan, pct_city), "parcel": parcels})


def dedupe(df, nd=4):
    k = df.lon.round(nd).astype(str) + df.lat.round(nd).astype(str)
    return df.loc[~k.duplicated()]


def v0_data():
    """데이터·주소 변환 확인: 화성시 점포 주소를 좌표로 바꿔 성공률과 위치 오차를 본다."""
    s = pd.read_parquet(ROOT / "data" / "processed" / "stores_gyeonggi.parquet",
                        columns=["상호명", "시군구명", "도로명주소", "지번주소", "경도", "위도"])
    s = s[s["시군구명"].str.startswith("화성시", na=False)]
    inside = np.mean([geo.in_hwaseong(a, b) for a, b in zip(s["위도"], s["경도"])])
    rows = [("화성시 점포 좌표가 화성시 경계 안인가", f"{len(s):,}곳 중 {inside:.2%}")]
    for col, label in [("도로명주소", "점포 도로명주소 → 위경도"), ("지번주소", "점포 지번주소 → 위경도")]:
        u = s.dropna(subset=[col]).drop_duplicates(col)
        ok, approx, err = 0, 0, []
        for q, lo, la in zip(u[col], u["경도"], u["위도"]):
            try:
                g = geo.geocode(q)
            except geo.InputError:
                continue
            ok += 1
            approx += "근사" in g["method"]
            err.append(np.hypot((g["lon"] - lo) * geo.KX, (g["lat"] - la) * geo.KY))
        rows.append((label, f"고유 주소 {len(u):,}개 중 {ok / len(u):.2%} 변환 (근사 {approx}개) · 점포 좌표와의 거리 중앙값 {np.median(err):.0f}m, 90% {np.percentile(err, 90):.0f}m"))
    smp = s.dropna(subset=["도로명주소"]).sample(2000, random_state=0)
    ok = 0
    for a, b in zip(smp["도로명주소"], smp["상호명"]):
        try:
            geo.geocode(f"{a} 1층 {b}")
            ok += 1
        except geo.InputError:
            pass
    rows.append(("도로명주소 + '1층' + 상호명 (표본 2,000)", f"{ok / 2000:.2%} 변환"))
    rows.append(("화성 맥도날드 5곳 좌표 — 상가정보·주소DB·인허가 세 자료", "서로 3~23m 안, 각자 맞는 필지 안 (2026-12-08 수작업 대조)"))
    rows.append(("서비스 자료 재현 (04_build_app_data.py --check)", "원자료에서 다시 만든 14개 파일이 app/data 와 내용이 모두 같음"))
    return {"rows": rows}


def v1_presence():
    s = core.STORES
    burger = s[(s["상권업종소분류명"] == "버거") | s["상호명"].str.contains("맥도날드", na=False)]
    burger = dedupe(burger[burger["시군구명"].str.startswith("화성시", na=False)].copy())
    burger["brand"] = np.where(burger["상호명"].str.contains("맥도날드"), "맥도날드", "기타 버거")
    for b, pat in core.BRANDS.items():
        burger.loc[burger["상호명"].str.contains(pat, na=False) & (burger.brand != "맥도날드"), "brand"] = b
    burger = burger[[geo.in_hwaseong(a, b) for a, b in zip(burger.lat, burger.lon)]]
    raw, sc, out = score_points(burger.lon, burger.lat)
    out = pd.concat([burger[["상호명", "brand", "도로명주소", "lon", "lat"]].reset_index(drop=True), out.reset_index(drop=True),
                     sc.reset_index(drop=True).add_prefix("s_")], axis=1)
    out.to_csv(RES / "v1_hwaseong_burger_scores.csv", index=False, encoding="utf-8-sig")
    mcd = out[out.brand == "맥도날드"]
    franchise = out[out.brand.isin(["맥도날드", "롯데리아", "버거킹", "맘스터치", "KFC", "노브랜드버거", "프랭크버거"])]
    res = {"n_ref": len(REF), "n_mcd": len(mcd), "n_franchise": len(franchise), "n_all_burger": len(out)}
    for name, grp in [("mcd", mcd), ("franchise", franchise), ("all_burger", out)]:
        res[name] = {"auc_total": auc(grp.total, REF.total)[0], "p_total": auc(grp.total, REF.total)[1],
                     "auc_trade": auc(grp.trade, REF.trade)[0], "auc_site": auc(grp.site, REF.site)[0],
                     "mean_pct": round(float(grp.pct.mean()), 1), "median_pct": round(float(grp.pct.median()), 1),
                     "share_top30": round(float((grp.pct_city >= 70).mean()), 3), "share_top10": round(float((grp.pct_city >= 90).mean()), 3),
                     "mean_pct_city": round(float(grp.pct_city.mean()), 1),
                     "grade_share_A": round(float((grp.pct >= 90).mean()), 3), "grade_share_AB": round(float((grp.pct >= 70).mean()), 3)}
    res["mcd_detail"] = [{"name": r["상호명"], "address": r["도로명주소"], "score": round(r.total, 1), "pct": round(r.pct, 1),
                          "trade": round(r.trade, 1), "site": round(r.site, 1)} for _, r in mcd.iterrows()]
    res["by_brand"] = out.groupby("brand").agg(n=("pct", "size"), mean_pct=("pct", "mean")).round(1).reset_index().to_dict("records")
    return res


def v1b_vs_restaurants():
    """더 어려운 배경: 지금 영업 중인 화성시 음식점 자리 = 등급 기준 집합(COMM, 05_reference.py)과 같은 표본.
    '버거 프랜차이즈 자리가 보통 음식점 자리보다도 높은가'. (09 AHP 비교의 C2 와 같은 비교라 숫자가 일치한다.)"""
    bg = core.COMM.dropna(subset=["total"])
    v1 = pd.read_csv(RES / "v1_hwaseong_burger_scores.csv")
    fr = v1[v1.brand.isin(["맥도날드", "롯데리아", "버거킹", "맘스터치", "KFC", "노브랜드버거", "프랭크버거"])]
    mc = v1[v1.brand == "맥도날드"]
    return {"n_background": len(bg), "background_mean_pct": 50.0,
            "franchise": {"auc_total": auc(fr.total, bg.total)[0], "p": auc(fr.total, bg.total)[1],
                          "auc_trade": auc(fr.trade, bg.trade)[0], "auc_site": auc(fr.site, bg.site)[0]},
            "mcd": {"auc_total": auc(mc.total, bg.total)[0], "p": auc(mc.total, bg.total)[1],
                    "auc_trade": auc(mc.trade, bg.trade)[0], "auc_site": auc(mc.site, bg.site)[0]}}


def v2_gyeonggi_trade():
    """화성 밖 경기 남부 맥도날드 — 부지 자료가 화성뿐이라 상권 점수만. 배경 = 같은 범위의 사람 사는 100m 격자 무작위."""
    lon0, lon1, lat0, lat1 = 126.48, 127.21, 36.98, 37.34
    m = 3000 / core.geo.KX, 3000 / core.geo.KY
    inner = lambda lo, la: (lo > lon0 + m[0]) & (lo < lon1 - m[0]) & (la > lat0 + m[1]) & (la < lat1 - m[1])
    mc = core.MCD[inner(core.MCD.lon, core.MCD.lat)]
    g = core.GRID[(core.GRID.pop_2024 > 0) & inner(core.GRID.lon, core.GRID.lat)].sample(3000, random_state=42)
    tw = pd.Series(core.W["trade"]["weights"])

    def trade_score(lo, la):
        raw = core.trade_raw(lo, la)
        sc = pd.DataFrame({k: core.midrank_pct(REF[k], raw[k]) for k in tw.index})
        return (sc * tw).sum(axis=1).to_numpy()
    sm, sg = trade_score(mc.lon, mc.lat), trade_score(g.lon, g.lat)
    a, p = auc(sm, sg)
    pd.DataFrame({"name": mc.name, "sgg": mc["시군구명"], "is_dt": mc.is_dt, "trade_score": sm}).to_csv(
        RES / "v2_gyeonggi_mcd_trade.csv", index=False, encoding="utf-8-sig")
    return {"n_mcd": len(mc), "n_background": len(g), "auc_trade": a, "p": p,
            "mcd_mean": round(float(sm.mean()), 1), "background_mean": round(float(sg.mean()), 1),
            "mcd_share_above_bg_p70": round(float((sm >= np.percentile(sg, 70)).mean()), 3),
            "auc_dt_only": auc(sm[mc.is_dt.to_numpy()], sg)[0], "n_dt": int(mc.is_dt.sum())}


def v3_survival():
    frames = []
    for api in ["rest_cafes", "general_restaurants"]:
        d = pd.read_parquet(ROOT / "data" / "processed" / f"permits_{api}.parquet")
        d["api"] = api
        frames.append(d)
    d = pd.concat(frames, ignore_index=True)
    d = d[d.lon.notna()]
    d["open"] = pd.to_datetime(d.LCPMT_YMD, errors="coerce")
    d["close"] = pd.to_datetime(d.CLSBIZ_YMD, errors="coerce")
    d = d[(d.open >= "2015-01-01") & (d.open < "2023-12-01")]           # 2026-12 기준 3년 이상 지켜본 개업 묶음
    d = d[~d.BZSTAT_SE_NM.isin(["편의점", "푸드트럭", "고속도로", "백화점", "극장", "키즈카페"])]
    life = (d.close - d.open).dt.days
    d["closed_3y"] = d.SALS_STTS_NM.eq("폐업") & (life < 365 * 3)
    d = d[[geo.in_hwaseong(a, b) for a, b in zip(d.lat, d.lon)]].reset_index(drop=True)
    raw, sc, out = score_points(d.lon, d.lat)
    d = pd.concat([d[["BPLC_NM", "BZSTAT_SE_NM", "api", "open", "close", "closed_3y", "lon", "lat"]], out], axis=1)
    d.to_csv(RES / "v3_survival_scores.csv", index=False, encoding="utf-8-sig")
    res = {}
    for name, grp in [("fastfood", d[d.BZSTAT_SE_NM.isin(["패스트푸드"])]), ("all_restaurants", d)]:
        surv, dead = grp[~grp.closed_3y], grp[grp.closed_3y]
        q = pd.qcut(grp.total, 5, labels=False, duplicates="drop")
        res[name] = {"n": len(grp), "n_closed_3y": int(grp.closed_3y.sum()),
                     "auc_survive_total": auc(surv.total, dead.total)[0], "p_total": auc(surv.total, dead.total)[1],
                     "auc_survive_trade": auc(surv.trade, dead.trade)[0], "auc_survive_site": auc(surv.site, dead.site)[0],
                     "closed_rate_by_quintile": (grp.groupby(q).closed_3y.mean().round(3)).tolist()}
    return res


def v4_closed_mcd():
    d = pd.read_parquet(ROOT / "data" / "processed" / "permits_rest_cafes.parquet")
    m = d[d.BPLC_NM.str.contains("맥도날드", na=False) & d.lon.notna()]
    raw, sc, out = score_points(m.lon, m.lat)
    out.index = m.index
    rows = []
    for (i, r), (_, o) in zip(m.iterrows(), out.iterrows()):
        ctx = core.cannibal(r.lon, r.lat)
        rows.append({"name": r.BPLC_NM, "status": r.SALS_STTS_NM, "open": r.LCPMT_YMD, "close": r.CLSBIZ_YMD,
                     "address": r.ROAD_NM_ADDR, "score": round(o.total, 1), "pct": round(o.pct, 1),
                     "trade": round(o.trade, 1), "site": round(o.site, 1),
                     "nearest_other_mcd_m": round(float(np.sort(np.hypot(*(core._MXY - geo.to_xy([r.lon], [r.lat])[0]).T))[1]))
                     if r.SALS_STTS_NM != "폐업" else round(float(core._MTREE.query(geo.to_xy([r.lon], [r.lat])[0])[0])),
                     "road_side": raw.road_side.loc[raw.index[list(m.index).index(i)]]})
    return rows


def v5_sensitivity():
    sc = core.indicator_scores(REF)
    base = REF.total.to_numpy()
    top = base >= np.percentile(base, 90)
    tw, sw = pd.Series(core.W["trade"]["weights"]), pd.Series(core.W["site"]["weights"])
    hw = pd.read_csv(RES / "v1_hwaseong_burger_scores.csv")
    hw = hw[hw.brand == "맥도날드"]

    def total_with(tw_, sw_, top_=(core.W["top"]["weights"]["trade"], core.W["top"]["weights"]["site"]), s=sc):   # 서비스와 같은 상권:부지 비율
        t = (s[tw_.index] * tw_).sum(axis=1) / tw_.sum()
        av = s[sw_.index].notna()
        si = (s[sw_.index].fillna(0) * sw_).sum(axis=1) / (av * sw_).sum(axis=1)
        return top_[0] * t + top_[1] * si

    rhos, overlaps, mcd_pcts = [], [], []
    hs = hw[[f"s_{k}" for k in list(tw.index) + list(sw.index)]].set_axis(list(tw.index) + list(sw.index), axis=1)
    for _ in range(500):
        tw2 = tw * RNG.uniform(0.8, 1.2, len(tw))
        sw2 = sw * RNG.uniform(0.8, 1.2, len(sw))
        t2 = total_with(tw2 / tw2.sum(), sw2 / sw2.sum()).to_numpy()
        rhos.append(spearmanr(base, t2)[0])
        overlaps.append((top & (t2 >= np.percentile(t2, 90))).sum() / top.sum())
        m2 = total_with(tw2 / tw2.sum(), sw2 / sw2.sum(), s=hs).to_numpy()
        mcd_pcts.append(core.midrank_pct(t2, m2).mean())
    res = {"weights_pm20": {"spearman_min": round(float(np.min(rhos)), 3), "spearman_mean": round(float(np.mean(rhos)), 3),
                            "top10_overlap_mean": round(float(np.mean(overlaps)), 3), "top10_overlap_min": round(float(np.min(overlaps)), 3),
                            "mcd_mean_pct_range": [round(float(np.min(mcd_pcts)), 1), round(float(np.max(mcd_pcts)), 1)]}}
    res["top_split"] = []
    for a in [0.3, 0.4, 0.5, 0.6, 0.7]:
        t2 = total_with(tw, sw, (a, 1 - a)).to_numpy()
        m2 = total_with(tw, sw, (a, 1 - a), s=hs).to_numpy()
        res["top_split"].append({"trade_weight": a, "spearman": round(float(spearmanr(base, t2)[0]), 3),
                                 "top10_overlap": round(float((top & (t2 >= np.percentile(t2, 90))).sum() / top.sum()), 3),
                                 "mcd_mean_pct": round(float(core.midrank_pct(t2, m2).mean()), 1)})
    eq = total_with(pd.Series(1.0, tw.index) / len(tw), pd.Series(1.0, sw.index) / len(sw)).to_numpy()
    res["equal_weights"] = {"spearman": round(float(spearmanr(base, eq)[0]), 3),
                            "top10_overlap": round(float((top & (eq >= np.percentile(eq, 90))).sum() / top.sum()), 3)}
    # 반경 바꾸기: 1km→500m·1.5km, 3km→2km·5km (기준 집합 중 3,000곳에서 다시 계산)
    sub = REF.sample(3000, random_state=1)
    xy = geo.to_xy(sub.lon, sub.lat)
    base_sub = sub.total.to_numpy()
    rad = []
    for r1, r3 in [(500, 2000), (1500, 5000), (500, 3000), (1000, 5000)]:
        raw = sub.copy()
        raw["pop_1km"] = core._ball_sum(core._GTREE, xy, r1, core._POP)
        raw["emp_1km"] = core._ball_sum(core._GTREE, xy, r1, core._EMP)
        raw["pop_3km"] = core._ball_sum(core._GTREE, xy, r3, core._POP)
        raw["pop_growth_3km"] = core._ball_sum(core._GTREE, xy, r3, core._GROW)
        s2 = core.indicator_scores(raw, ref=raw)
        t2 = total_with(tw, sw, s=s2).to_numpy()
        rad.append({"r_near_m": r1, "r_wide_m": r3, "spearman": round(float(spearmanr(base_sub, t2)[0]), 3)})
    res["radius"] = rad
    return res


def v6_logistic(v1_rows):
    """출현(화성 버거 프랜차이즈 자리) vs 배경(기준 집합) 로지스틱 회귀 — 지표 점수(0~100)를 표준화해 계수 비교.
    구(區) 하나씩 빼고 학습 → 뺀 구에서 AUROC (공간 교차검증)."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score
    keys = list(core.W["trade"]["weights"]) + list(core.W["site"]["weights"])
    pos = v1_rows[v1_rows.brand.isin(["맥도날드", "롯데리아", "버거킹", "맘스터치", "KFC", "노브랜드버거", "프랭크버거"])]
    X1 = pos[[f"s_{k}" for k in keys]].set_axis(keys, axis=1)
    X0 = core.indicator_scores(REF)[keys]
    X = pd.concat([X1, X0]).fillna(pd.concat([X1, X0]).median())
    y = np.r_[np.ones(len(X1)), np.zeros(len(X0))]
    mu, sd = X.mean(), X.std()
    Z = (X - mu) / sd
    lr = LogisticRegression(C=1.0, class_weight="balanced", max_iter=2000).fit(Z, y)
    coef = pd.Series(lr.coef_[0], keys)
    tt, ts = core.W["top"]["weights"]["trade"], core.W["top"]["weights"]["site"]      # 종합 점수 안 실제 가중치 = 층 비율 × 층 안 가중치
    ahp_w = pd.Series({**{k: v * tt for k, v in core.W["trade"]["weights"].items()},
                       **{k: v * ts for k, v in core.W["site"]["weights"].items()}})
    pos_coef = coef.clip(lower=0)
    lr_w = pos_coef / pos_coef.sum()
    # 공간 교차검증: 구 단위
    gu = [geo.locate(a, b)[0] or "?" for a, b in zip(np.r_[pos.lat, REF.lat], np.r_[pos.lon, REF.lon])]
    gu = np.array(gu)
    cv = {}
    for g in sorted(set(gu) - {"?"}):
        tr, te = gu != g, gu == g
        if y[te].sum() < 3:
            continue
        m = LogisticRegression(C=1.0, class_weight="balanced", max_iter=2000).fit(Z[tr], y[tr])
        cv[g] = {"auc_logistic": round(float(roc_auc_score(y[te], m.decision_function(Z[te]))), 3),
                 "auc_ahp": round(float(roc_auc_score(y[te], (X[te] * ahp_w[keys]).sum(axis=1))), 3), "n_pos": int(y[te].sum())}
    return {"coef_std": coef.round(3).to_dict(), "logistic_weight_pos": lr_w.round(3).to_dict(), "ahp_weight": ahp_w.round(3).to_dict(),
            "spearman_ahp_vs_logistic": round(float(spearmanr(ahp_w[keys], coef[keys])[0]), 3),
            "negative_coef": [k for k in keys if coef[k] < 0], "spatial_cv_by_gu": cv}


BURGER_RE = "버거|" + core.BURGER_BRAND_RE


def v9_competition():
    """버거 경쟁점을 감점해야 하나 — 화성 모든 버거집으로 ① 실제 버거집이 경쟁점을 피하는가(같은 점수대 음식점 자리와 비교)
    ② 경쟁점이 많은 버거집이 더 빨리 문을 닫는가(인허가 3년 폐업, 점수 통제 로지스틱) ③ 종합 점수에서 1km 경쟁점 수 × k 를 빼면 검증이 좋아지는가."""
    import statsmodels.api as sm
    tree = core._BGTREE                # 상가정보 2026-09 버거집(맥도날드 제외 — 맥도날드는 자기잠식으로 따로)

    def comp(lon, lat, r):             # r 안 버거집 수, 같은 자리(10m 안 = 자기 자신·같은 건물)는 뺌
        xy = geo.to_xy(lon, lat)
        return np.array([len(a) - len(b) for a, b in zip(tree.query_ball_point(xy, r), tree.query_ball_point(xy, 10))])

    bg = pd.read_csv(RES / "v1_hwaseong_burger_scores.csv").dropna(subset=["total"])          # 화성 모든 버거집 자리
    rest = core.COMM.dropna(subset=["total"])                                                   # 영업 중 음식점 자리(등급 기준)
    edges = np.percentile(rest.total, np.linspace(0, 100, 11))[1:-1]
    out = {"n_burger": len(bg), "n_restaurants": len(rest), "colocation": {}}
    for r in (500, 1000):
        cb, cr = comp(bg.lon, bg.lat, r), comp(rest.lon, rest.lat, r)
        db, dr = np.digitize(bg.total, edges), np.digitize(rest.total, edges)
        exp = np.array([cr[dr == d].mean() for d in db])                                        # 같은 점수 10분위 음식점 자리 평균
        out["colocation"][f"{r}m"] = {"burger_mean": round(float(cb.mean()), 2), "restaurant_same_decile_mean": round(float(exp.mean()), 2),
                                      "burger_share_zero": round(float((cb == 0).mean()), 3)}
    xy = geo.to_xy(core.MCD.lon, core.MCD.lat)
    d = tree.query(xy)[0]
    out["mcd_nearest_burger_m_median"], out["mcd_share_burger_within_300m"] = round(float(np.median(d))), round(float((d < 300).mean()), 2)
    v3 = pd.read_csv(RES / "v3_survival_scores.csv").dropna(subset=["total"])
    sv = v3[v3.BPLC_NM.str.contains(BURGER_RE, na=False) | v3.BZSTAT_SE_NM.str.contains("패스트", na=False)].copy()
    sv["c1km"] = comp(sv.lon, sv.lat, 1000)
    X = sm.add_constant(pd.DataFrame({"score_z": (sv.total - sv.total.mean()) / sv.total.std(), "c1km": sv.c1km}))
    m = sm.Logit(sv.closed_3y.astype(int), X).fit(disp=0)
    ci = np.exp(m.conf_int().loc["c1km"]).round(3).tolist()
    q = pd.cut(sv.c1km, [-1, 0, 2, 5, 10**6], labels=["0곳", "1~2곳", "3~5곳", "6곳 이상"])
    out["survival"] = {"n": len(sv), "n_closed_3y": int(sv.closed_3y.sum()), "odds_ratio_per_competitor": round(float(np.exp(m.params["c1km"])), 3),
                       "or_95ci": ci, "p": round(float(m.pvalues["c1km"]), 3),
                       "closed_rate_by_comp": {str(k): {"n": int(g.size), "rate": round(float(g.mean()), 3)} for k, g in sv.groupby(q, observed=True).closed_3y}}
    # ③ 감점 시험: 점수 − k × 1km 경쟁점 수
    cb1, cr1 = comp(bg.lon, bg.lat, 1000), comp(rest.lon, rest.lat, 1000)
    out["penalty_test"] = [{"k": k, "auc_burger_vs_restaurants": auc(bg.total - k * cb1, rest.total - k * cr1)[0],
                            "auc_survival_burger": auc((sv.total - k * sv.c1km)[~sv.closed_3y], (sv.total - k * sv.c1km)[sv.closed_3y])[0]}
                           for k in [0, 0.5, 1, 2, 3]]
    # 감점 1점(k=1)이 얻는 AUROC 차이가 우연 범위(부트스트랩 95%)를 넘는가
    rng = np.random.default_rng(9)
    d_id, d_sv = [], []
    for _ in range(1000):
        ib, ir, iv = rng.integers(0, len(bg), len(bg)), rng.integers(0, len(rest), len(rest)), rng.integers(0, len(sv), len(sv))
        b0, r0, s0 = bg.total.to_numpy()[ib], rest.total.to_numpy()[ir], sv.total.to_numpy()[iv]
        b1, r1, s1 = b0 - cb1[ib], r0 - cr1[ir], s0 - sv.c1km.to_numpy()[iv]
        cl = sv.closed_3y.to_numpy()[iv]
        d_id.append(auc(b1, r1)[0] - auc(b0, r0)[0])
        d_sv.append(auc(s1[~cl], s1[cl])[0] - auc(s0[~cl], s0[cl])[0])
    out["penalty_k1_delta_95ci"] = {"burger_vs_restaurants": np.percentile(d_id, [2.5, 97.5]).round(3).tolist(),
                                    "survival_burger": np.percentile(d_sv, [2.5, 97.5]).round(3).tolist()}
    return out


def v7_grade_distribution():
    """서비스와 똑같이 core.analyze()를 돌려 최종 등급(탈락·형태·자기잠식·계획관리 조정 포함)의 분포를 본다."""
    def grades(points):
        out = []
        for lon, lat in points:
            try:
                out.append(core.analyze(lat, lon)["level"])
            except geo.InputError:
                pass
        return pd.Series(out).value_counts().reindex(["A", "B", "C", "D", "X", "-"], fill_value=0)
    v1 = pd.read_csv(RES / "v1_hwaseong_burger_scores.csv")
    fr = v1[v1.brand.isin(["맥도날드", "롯데리아", "버거킹", "맘스터치", "KFC", "노브랜드버거", "프랭크버거"])]
    rest = core.COMM.sample(400, random_state=3)
    par = REF.sample(400, random_state=3)
    res = {}
    for name, pts in [("franchise", zip(fr.lon, fr.lat)), ("mcd", zip(v1[v1.brand == "맥도날드"].lon, v1[v1.brand == "맥도날드"].lat)),
                      ("restaurants", zip(rest.lon, rest.lat)), ("parcels", zip(par.lon, par.lat))]:
        g = grades(list(pts))
        res[name] = {"n": int(g.sum()), **{k: int(v) for k, v in g.items()}}
    return res


def v8_cannibal():
    cal = core.CAL
    return {k: cal[k] for k in ["n", "caution", "warning", "caution_pct", "warning_pct", "served_radius_m", "radius_m"]} | {
        "share_ge_warning_existing": round(float(np.mean([s["overlap"] >= cal["warning"] for s in cal["stores"]])), 3),
        "median_nn_m": round(float(np.median(np.sort(np.hypot(core._MXY[:, None, 0] - core._MXY[None, :, 0],
                                                               core._MXY[:, None, 1] - core._MXY[None, :, 1]), axis=1)[:, 1])))}


def main():
    RES.mkdir(parents=True, exist_ok=True)
    out = {"version": core.CFG["version"]}
    out["v0"] = v0_data()
    print("V0", out["v0"])
    out["v1"] = v1_presence()
    print("V1", json.dumps({k: out["v1"][k] for k in ["mcd", "franchise", "all_burger"]}, ensure_ascii=False))
    out["v1b"] = v1b_vs_restaurants()
    print("V1b", out["v1b"])
    out["v2"] = v2_gyeonggi_trade()
    print("V2", out["v2"])
    out["v4"] = v4_closed_mcd()
    print("V4", out["v4"])
    out["v5"] = v5_sensitivity()
    print("V5", json.dumps(out["v5"], ensure_ascii=False))
    out["v6"] = v6_logistic(pd.read_csv(RES / "v1_hwaseong_burger_scores.csv"))
    print("V6", json.dumps(out["v6"], ensure_ascii=False))
    out["v7"] = v7_grade_distribution()
    print("V7", out["v7"])
    out["v8"] = v8_cannibal()
    print("V8", out["v8"])
    out["v3"] = v3_survival()
    print("V3", json.dumps(out["v3"], ensure_ascii=False))
    out["v9"] = v9_competition()   # V3 가 만든 v3_survival_scores.csv 를 씀
    print("V9", json.dumps(out["v9"], ensure_ascii=False))
    (APP / "data" / "validation.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float), encoding="utf-8")


if __name__ == "__main__":
    main()
