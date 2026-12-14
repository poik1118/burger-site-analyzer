"""13. AHP 최종 선택 (3차) — 팀이 AHP 확정을 검증 절차에 위임 (2026-12-12).

후보 30개 = 상권 구조 S0·S1·S2 × 상권:부지 판단 0.79·1.00·1.26·1.59·2.00 × 대지 규칙 L0·L1.
규칙·목표·선택·확인 방법은 data/ahp_judgments.json 의 round3 에 결과 계산 전에 적어 두었다.
 - 선택 자료: 화성시 버거 프랜차이즈·맥도날드 자리 vs 영업 중 음식점 자리 5,000곳
 - 확인 자료(선택에 안 씀): 화성 밖 경기 남부 맥도날드 상권 점수 vs 같은 범위 사람 사는 격자
결과: data/results/ahp_select.json.  --adopt: 고른 후보를 ahp_judgments.json·config.json 에 반영
→ python scripts/09_ahp_review.py --apply → 05 → 06 → 09 → 07 → 10 → 11.
실행: python scripts/13_ahp_select.py [--adopt]
"""
import copy
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("var12", ROOT / "scripts" / "12_model_variants.py")
V = importlib.util.module_from_spec(spec)
spec.loader.exec_module(V)              # 12(→09) 의 응답 묶음·점수 함수를 그대로 쓴다
A, core, geo, J = V.A, V.core, V.geo, V.J
R3, R2 = J["round3"], J["round2"]
ANCHOR = ("S0", "1.26", "L0")


def judgments(s, top):
    jj = copy.deepcopy(V.judgments(s))
    for q in jj["questions"]:
        if q["level"] == "top":
            q["v"] = dict(R3["candidates"]["top_trade_vs_site"][top])
    return jj


def fast_auc(pos, neg):
    """AUROC (동점 절반) — 순위합으로 빠르게."""
    pos, neg = pos[~np.isnan(pos)], neg[~np.isnan(neg)]
    r = rankdata(np.r_[pos, neg])
    return (r[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))


def heldout_points():
    """확인 자료: 화성 밖 맥도날드(분석 범위 가장자리 3km 안쪽) vs 같은 범위·화성 밖 사람 사는 격자 3,000곳."""
    lon0, lon1, lat0, lat1 = 126.48, 127.21, 36.98, 37.34
    m = 3000 / geo.KX, 3000 / geo.KY
    inner = lambda lo, la: (lo > lon0 + m[0]) & (lo < lon1 - m[0]) & (la > lat0 + m[1]) & (la < lat1 - m[1])
    mc = core.MCD[inner(core.MCD.lon, core.MCD.lat) & ~core.MCD.in_hwaseong]
    g = core.GRID[(core.GRID.pop_2024 > 0) & inner(core.GRID.lon, core.GRID.lat)].sample(6000, random_state=42)
    g = g[[not geo.in_hwaseong(a, b) for a, b in zip(g.lat, g.lon)]].head(3000)
    return mc, g


def main():
    comm = core.COMM.reset_index(drop=True)
    v1 = pd.read_csv(A.RES / "v1_hwaseong_burger_scores.csv")
    fr, mc = v1[v1.brand.isin(A.FRANCHISE)], v1[v1.brand == "맥도날드"]
    rng = np.random.default_rng(7)
    sub = comm.iloc[rng.choice(len(comm), 300, replace=False)].reset_index(drop=True)
    raws = {"comm": V.raw_at(comm.lon, comm.lat, comm.parcel.to_numpy()), "fr": V.raw_at(fr.lon, fr.lat, fr.parcel.fillna(-1).to_numpy()),
            "mc": V.raw_at(mc.lon, mc.lat, mc.parcel.fillna(-1).to_numpy()), "sub": V.raw_at(sub.lon, sub.lat, sub.parcel.to_numpy())}
    moved = [V.raw_at(sub.lon + dx / geo.KX, sub.lat + dy / geo.KY) for dx, dy in [(30, 0), (-30, 0), (0, 30), (0, -30)]]
    v3 = pd.read_csv(A.RES / "v3_survival_scores.csv").dropna(subset=["total"])
    sv = v3[v3.BPLC_NM.str.contains("버거|" + core.BURGER_BRAND_RE, na=False) | v3.BZSTAT_SE_NM.str.contains("패스트", na=False)]
    raws["sv"] = V.raw_at(sv.lon, sv.lat, sv.parcel.to_numpy())
    closed = sv.closed_3y.to_numpy(bool)
    hmc, hg = heldout_points()
    hraw_m, hraw_g = core.trade_raw(hmc.lon, hmc.lat), core.trade_raw(hg.lon, hg.lat)
    trade_keys = list(core.W["trade"]["weights"])
    hsc_m = pd.DataFrame({k: core.midrank_pct(core.REF[k], hraw_m[k]) for k in trade_keys})
    hsc_g = pd.DataFrame({k: core.midrank_pct(core.REF[k], hraw_g[k]) for k in trade_keys})

    scored = {L: {k: V.scored(r, rule) for k, r in raws.items()} for L, rule in R2["lot_rules"].items()}
    moved_sc = {L: [V.scored(m, rule) for m in moved] for L, rule in R2["lot_rules"].items()}
    rows, totals = {}, {}
    for s in R3["candidates"]["structure"]:
        for top in R3["candidates"]["top_trade_vs_site"]:
            jj = judgments(s, top)
            w = V.weights_of(jj)
            cons = A.consistency(jj)
            tw = pd.concat([w["trade"] * w["top"]["trade"], w["site"] * w["top"]["site"]])
            for L in R2["lot_rules"]:
                sc = scored[L]
                t = {k: A.total(sc[k], w).to_numpy() for k in ["comm", "fr", "mc", "sub", "sv"]}
                ref = t["comm"][~np.isnan(t["comm"])]
                pct = lambda x: core.midrank_pct(ref, np.nan_to_num(x, nan=-1))
                g0 = A.letter(pct(t["sub"]))
                changed = np.mean([np.mean(A.letter(pct(A.total(m, w).to_numpy())) != g0) for m in moved_sc[L]])
                full = sc["comm"].dropna()
                contrib = full[tw.index] * tw
                tt = contrib.sum(axis=1)
                share = sum(float(np.cov(contrib[k], tt)[0, 1] / tt.var()) for k in A.POP)
                a_fr, a_mc = fast_auc(t["fr"], t["comm"]), fast_auc(t["mc"], t["comm"])
                ho = fast_auc((hsc_m * w["trade"]).sum(axis=1).to_numpy(), (hsc_g * w["trade"]).sum(axis=1).to_numpy())
                key = f"{s}·{top}·{L}"
                totals[key] = t
                rows[key] = {"structure": s, "top": top, "lot": L, "w_top_trade": round(w["top"]["trade"], 3),
                             "max_cr": max(max(d.values()) for d in cons.values()),
                             "auc_franchise": round(a_fr, 4), "auc_mcd": round(a_mc, 4), "objective": round((a_fr + a_mc) / 2, 4),
                             "grade_change_30m": round(float(changed), 3), "pop_variance_share": round(share, 3),
                             "w_pop_3km": round(float(tw["pop_3km"]), 4), "w_emp_1km": round(float(tw["emp_1km"]), 4),
                             "top_weight": f"{core.IND[tw.idxmax()]['name']} {tw.max():.3f}",
                             "heldout_auc_outside_mcd": round(ho, 4), "survival_auc_burger": round(fast_auc(t["sv"][~closed], t["sv"][closed]), 4),
                             "changed_axes": sum(a != b for a, b in zip((s, top, L), ANCHOR)), "weights_total": tw.round(4).to_dict()}
    base = rows["·".join(ANCHOR)]
    for r in rows.values():
        r["hard"] = {"H1": r["max_cr"] < 0.1, "H2": r["w_pop_3km"] >= r["w_emp_1km"], "H3": r["pop_variance_share"] <= 0.5,
                     "H4": r["grade_change_30m"] <= base["grade_change_30m"] + 0.01}
        r["pass"] = all(r["hard"].values())
    ok = [k for k, r in rows.items() if r["pass"]]
    # 부트스트랩: 선택 자료를 다시 뽑아 목표값 1위 빈도
    wins = dict.fromkeys(ok, 0)
    rb = np.random.default_rng(42)
    n_c, n_f, n_m = len(comm), len(fr), len(mc)
    for _ in range(300):
        ic, i_f, im = rb.integers(0, n_c, n_c), rb.integers(0, n_f, n_f), rb.integers(0, n_m, n_m)
        best = max(ok, key=lambda k: (fast_auc(totals[k]["fr"][i_f], totals[k]["comm"][ic]) + fast_auc(totals[k]["mc"][im], totals[k]["comm"][ic])) / 2)
        wins[best] += 1
    for k in ok:
        rows[k]["boot_win"] = round(wins[k] / 300, 3)
    order = sorted(ok, key=lambda k: -rows[k]["boot_win"])
    top_win = rows[order[0]]["boot_win"] if order else 0
    near = sorted([k for k in order if rows[k]["boot_win"] >= top_win - 0.05], key=lambda k: (rows[k]["changed_axes"], -rows[k]["boot_win"]))
    chosen, why = None, []
    for k in near + [k for k in order if k not in near]:
        if rows[k]["heldout_auc_outside_mcd"] >= base["heldout_auc_outside_mcd"] - 0.01:
            chosen = k
            break
        why.append(f"{k}: 확인 자료 AUROC {rows[k]['heldout_auc_outside_mcd']} < 1차 {base['heldout_auc_outside_mcd']} − 0.01 → 탈락")
    print(f"{'후보':<14}{'목표':>7}{'프랜':>7}{'맥':>7}{'30m':>7}{'인구분산':>8}{'3km/종사':>13}{'확인':>7}{'생존':>7}{'boot':>6}  기준")
    for k, r in sorted(rows.items(), key=lambda x: -x[1]["objective"]):
        print(f"{k:<14}{r['objective']:>7.3f}{r['auc_franchise']:>7.3f}{r['auc_mcd']:>7.3f}{r['grade_change_30m']:>7.3f}{r['pop_variance_share']:>8.3f}"
              f"{r['w_pop_3km']:>7.3f}/{r['w_emp_1km']:.3f}{r['heldout_auc_outside_mcd']:>7.3f}{r['survival_auc_burger']:>7.3f}{r.get('boot_win', 0):>6.2f}  "
              + "".join("✔" if x else "✘" for x in r["hard"].values()))
    print("선택:", chosen, "| 통과", len(ok), "개", "|", "; ".join(why))
    out = {k: R3[k] for k in ["written_before_results", "hard_rules", "objective", "selection", "confirmation"]}
    out.update({"anchor": "·".join(ANCHOR), "chosen": chosen, "rejected_by_confirmation": why, "rows": rows})
    (A.RES / "ahp_select.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    if "--adopt" in sys.argv and chosen:
        r = rows[chosen]
        p = ROOT / "data" / "ahp_judgments.json"
        jall = json.loads(p.read_text(encoding="utf-8"))
        jj = judgments(r["structure"], r["top"])
        if "round1" not in jall:
            jall["round1"] = {"structure": J["structure"], "questions": J["questions"], "note": "2026-12-11 1차 채택안"}
        jall["structure"], jall["questions"] = jj["structure"], jj["questions"]
        jall["round3"]["adopted"] = chosen
        jall["review_status"] = "AI 작성 · 팀 위임으로 3차 검증 절차(사전 기준·부트스트랩·선택에 안 쓴 자료 확인)에 따라 확정 (2026-12-12)"
        p.write_text(json.dumps(jall, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        cp = core.HERE / "config.json"
        cfg = json.loads(cp.read_text(encoding="utf-8"))
        spec_ = next(i for i in cfg["site"]["indicators"] if i["key"] == "lot_area_m2")
        spec_["rule"] = R2["lot_rules"][r["lot"]]
        spec_["method"] = "원자료 → 규칙: " + ", ".join(f"{a:,}㎡ 이상 {b}점" for a, b in R2["lot_rules"][r["lot"]]) + f" ({R2['lot_why'][r['lot']]})"
        cp.write_text(A.dump_config(cfg), encoding="utf-8")
        print("반영 →", chosen, "· 이제 python scripts/09_ahp_review.py --apply")


if __name__ == "__main__":
    main()
