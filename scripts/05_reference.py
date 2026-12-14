"""05. 화성시 기준 집합(전역 백분위의 분모)과 기존 맥도날드 점수를 만든다.

기준 집합 = 0단계를 통과한 건축 가능 필지에서 무작위 20,000곳 (config.json reference).
결과: app/data/reference.parquet (지표 원값·종합 점수, 지표 백분위의 분모)
      app/data/reference_commercial.parquet (영업 중 음식점 자리의 종합 점수, 등급 백분위의 분모)
      app/data/cannibal_calib.json (기존 맥도날드끼리 겹침 분포 → 자기잠식 주의·경고 기준값)
      app/data/mcd_scores.csv (닮은 매장 찾기용)
실행: python scripts/05_reference.py
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
sys.path.insert(0, str(APP))
import core  # noqa: E402
import geo  # noqa: E402


def eligible_mask(p):
    bad = set(core.CFG["knockout"]["불가"])
    return (p.zone1.ne("") & ~p.zone1.isin(bad) & ~p.zone2.isin(bad) & ~p.in_gb & ~p.in_agri_promo & ~p.in_agri_protect
            & ~p.jimok.isin(geo.NON_BUILD) & p.area_m2.notna())


def raw_for(pidx, lon, lat):
    return pd.concat([core.trade_raw(lon, lat), core.site_raw(pidx, lon, lat)], axis=1)


def main():
    p = geo.PARCELS
    m = eligible_mask(p)
    cfg = core.CFG["reference"]
    idx = p.index[m].to_series().sample(cfg["n"], random_state=cfg["seed"]).to_numpy()
    raw = raw_for(idx, p.lon.to_numpy()[idx], p.lat.to_numpy()[idx])
    sc = core.indicator_scores(raw, ref=raw)
    total, t, s = core.composite(sc)
    ref = raw.assign(parcel=idx, lon=p.lon.to_numpy()[idx], lat=p.lat.to_numpy()[idx], total=total, trade=t, site=s)
    ref.to_parquet(APP / "data" / "reference.parquet", index=False)
    print(f"기준 집합: 적격 필지 {int(m.sum()):,}곳 중 {len(ref):,}곳, 종합 점수 결측 {int(ref.total.isna().sum())}")
    print(ref[["total", "trade", "site"]].describe().round(1).T)

    # 등급의 분모: 지금 영업 중인 음식점 자리 (버거 프랜차이즈는 검증 대상이라 뺌)
    g = core.CFG["grade_reference"]
    d = pd.concat([pd.read_parquet(ROOT / "data" / "processed" / f"permits_{a}.parquet", columns=["SALS_STTS_NM", "BPLC_NM", "lon", "lat"])
                   for a in ["rest_cafes", "general_restaurants"]])
    d = d[d.SALS_STTS_NM.eq("영업/정상") & d.lon.notna() & ~d.BPLC_NM.str.contains(core.BURGER_BRAND_RE, na=False)]
    d = d.loc[~(d.lon.round(4).astype(str) + d.lat.round(4).astype(str)).duplicated()]
    d = d[[geo.in_hwaseong(b, a) for a, b in zip(d.lon, d.lat)]]
    d = d.sample(min(g["n"], len(d)), random_state=g["seed"])
    cp = np.array([(lambda q: -1 if q is None else q)(geo.site_parcel(b, a)[0]) for a, b in zip(d.lon, d.lat)])
    craw = raw_for(cp, d.lon.to_numpy(), d.lat.to_numpy())
    ct, ctr, cs = core.composite(core.indicator_scores(craw, ref=ref))
    comm = pd.DataFrame({"lon": d.lon.to_numpy(), "lat": d.lat.to_numpy(), "parcel": cp, "total": ct, "trade": ctr, "site": cs}).dropna(subset=["total"])
    comm.to_parquet(APP / "data" / "reference_commercial.parquet", index=False)
    print(f"등급 기준(영업 중 음식점 자리): {len(comm):,}곳 · 종합 점수 10/50/90%:", np.percentile(comm.total, [10, 50, 90]).round(1))

    # 자기잠식 기준값: 기존 맥도날드마다 자기를 뺀 나머지 매장과의 겹침 → 중앙값(주의)·90백분위(경고)
    mc = core.MCD
    c = core.CFG["cannibal"]
    loo = np.array([core.huff_overlap(core._MXY[i], np.delete(core._MXY, i, 0))[0] for i in range(len(mc))])
    cal = {"n": len(mc), "caution_pct": c["caution_pct"], "warning_pct": c["warning_pct"],
           "caution": round(float(np.percentile(loo, c["caution_pct"])), 3), "warning": round(float(np.percentile(loo, c["warning_pct"])), 3),
           "served_radius_m": c["served_radius_m"], "radius_m": c["radius_m"],
           "stores": [{"name": n, "overlap": round(float(o), 3)} for n, o in zip(mc.name, loo)]}
    (APP / "data" / "cannibal_calib.json").write_text(json.dumps(cal, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"자기잠식 기준값: 주의 {cal['caution']:.1%} · 경고 {cal['warning']:.1%} (기존 매장 {len(mc)}곳)")

    mraw = core.trade_raw(mc.lon, mc.lat)
    msc = core.indicator_scores(mraw.assign(**{k: np.nan for k in core.W["site"]["weights"]}), ref=ref)
    out = mc.join(msc[list(core.W["trade"]["weights"])])
    out["trade_score"] = (msc[list(core.W["trade"]["weights"])] * pd.Series(core.W["trade"]["weights"])).sum(axis=1)
    out.to_csv(APP / "data" / "mcd_scores.csv", index=False)
    print("맥도날드 상권 점수:", out.trade_score.describe().round(1).to_dict())


if __name__ == "__main__":
    main()
