"""12. 모델 구조 비교 (2차) — AHP 상권 구조 S0·S1·S2 × 대지 면적 규칙 L0·L1 = 6개 조합을 같은 검증으로 비교하고 사전 기준으로 고른다.

기준·후보는 data/ahp_judgments.json 의 round2 에 결과 계산 전에 적어 두었다 (C1~C5, 선택 규칙).
결과: data/results/model_variants.json.  --adopt: 고른 조합을 ahp_judgments.json(구조·문항)과 config.json(대지 규칙)에 반영
→ 이어서 python scripts/09_ahp_review.py --apply (가중치 행렬) → 05 → 06 → 07 → 10.
실행: python scripts/12_model_variants.py [--adopt]
"""
import copy
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ahp09", ROOT / "scripts" / "09_ahp_review.py")
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)          # 09 의 행렬·검증 함수를 그대로 쓴다
core, geo, J = A.core, A.geo, A.J
R2 = J["round2"]
POP = A.POP


def judgments(v):
    """변형 응답 묶음: 상권 묶음 구조와 그 문항만 바꾸고 나머지(거주 수요 안·부지·상권:부지)는 1차 응답 그대로."""
    if v == "S0":
        return J
    jj = copy.deepcopy(J)
    var = R2["variants"][v]
    jj["structure"]["trade_groups"] = var["trade_groups"]
    replaced = {q["level"] for q in var["questions"]}
    jj["questions"] = [q for q in J["questions"] if q["level"] not in replaced] + var["questions"]
    return jj


def weights_of(jj):
    t, s, top = A.new_ahp(jj)
    tw, sw = core.part_weights(t)["weights"], core.part_weights(s)["weights"]
    topw = dict(zip(top["order"], core.ahp(top["matrix"])[0].round(4).tolist()))
    return {"trade": pd.Series(tw), "site": pd.Series(sw), "top": topw}


def raw_at(lon, lat, parcels=None):
    lon, lat = np.asarray(lon, float), np.asarray(lat, float)
    if parcels is None:
        parcels = np.array([geo.site_parcel(a, b)[0] for a, b in zip(lat, lon)], dtype=object)
        parcels = np.array([-1 if p is None else p for p in parcels])
    return pd.concat([core.trade_raw(lon, lat), core.site_raw(np.asarray(parcels).astype(int), lon, lat)], axis=1)


def scored(raw, rule):
    keep = core.IND["lot_area_m2"]["rule"]
    core.IND["lot_area_m2"]["rule"] = rule        # 대지 규칙만 바꿔 점수화 (다른 지표는 같은 원값·같은 기준 집합)
    try:
        return core.indicator_scores(raw)
    finally:
        core.IND["lot_area_m2"]["rule"] = keep


def main():
    comm = core.COMM.reset_index(drop=True)
    v1 = pd.read_csv(A.RES / "v1_hwaseong_burger_scores.csv")
    fr, mc = v1[v1.brand.isin(A.FRANCHISE)], v1[v1.brand == "맥도날드"]
    rng = np.random.default_rng(7)
    sub = comm.iloc[rng.choice(len(comm), 300, replace=False)].reset_index(drop=True)
    raws = {"comm": raw_at(comm.lon, comm.lat, comm.parcel.to_numpy()), "fr": raw_at(fr.lon, fr.lat, fr.parcel.fillna(-1).to_numpy()),
            "mc": raw_at(mc.lon, mc.lat, mc.parcel.fillna(-1).to_numpy()), "sub": raw_at(sub.lon, sub.lat, sub.parcel.to_numpy())}
    moved = [raw_at(sub.lon + dx / geo.KX, sub.lat + dy / geo.KY) for dx, dy in [(30, 0), (-30, 0), (0, 30), (0, -30)]]

    rows = {}
    for v in ["S0", "S1", "S2"]:
        jj = judgments(v)
        w = weights_of(jj)
        cons = A.consistency(jj)
        tw = pd.concat([w["trade"] * w["top"]["trade"], w["site"] * w["top"]["site"]])
        for L, rule in R2["lot_rules"].items():
            sc = {k: scored(r, rule) for k, r in raws.items()}
            t_comm = A.total(sc["comm"], w)
            ref = t_comm.dropna().to_numpy()
            pct = lambda t: core.midrank_pct(ref, t.fillna(-1).to_numpy())
            g0 = A.letter(pct(A.total(sc["sub"], w)))
            changed = np.mean([np.mean(A.letter(pct(A.total(scored(m, rule), w))) != g0) for m in moved])
            full = sc["comm"].dropna()
            contrib = full[tw.index] * tw
            tt = contrib.sum(axis=1)
            share = sum(float(np.cov(contrib[k], tt)[0, 1] / tt.var()) for k in POP)
            pfr = pct(A.total(sc["fr"], w))
            rows[v + L] = {
                "variant": v, "lot": L, "label": "S0 현행 3묶음" if v == "S0" else R2["variants"][v]["label"],
                "max_cr": max(max(d.values()) for d in cons.values()),
                "C2_auc_franchise_vs_restaurants": A.auc(A.total(sc["fr"], w), t_comm),
                "auc_mcd_vs_restaurants": A.auc(A.total(sc["mc"], w), t_comm),
                "C3_grade_change_30m": round(float(changed), 3), "C4_pop_variance_share": round(share, 3),
                "w_pop_3km": round(float(tw["pop_3km"]), 4), "w_emp_1km": round(float(tw["emp_1km"]), 4),
                "top_weight": {"key": tw.idxmax(), "w": round(float(tw.max()), 4)},
                "franchise_grade_A": round(float((pfr >= 90).mean()), 3), "weights_total": tw.round(4).to_dict(),
                "n_groups": len(jj["structure"]["trade_groups"]["order"]), "n_lot_steps": len(rule)}
    base = rows["S0L0"]
    for r in rows.values():
        r["criteria"] = {"C1": r["max_cr"] < 0.1,
                         "C2": r["C2_auc_franchise_vs_restaurants"] >= base["C2_auc_franchise_vs_restaurants"] - 0.01,
                         "C3": r["C3_grade_change_30m"] <= base["C3_grade_change_30m"] + 0.01,
                         "C4": r["C4_pop_variance_share"] <= base["C4_pop_variance_share"] + 1e-9,
                         "C5": r["w_pop_3km"] >= r["w_emp_1km"]}
        r["pass"] = all(r["criteria"].values())
    ok = [k for k, r in rows.items() if r["pass"]]
    if ok:
        best = max(rows[k]["C2_auc_franchise_vs_restaurants"] for k in ok)
        near = [k for k in ok if rows[k]["C2_auc_franchise_vs_restaurants"] >= best - 0.005]
        near.sort(key=lambda k: (rows[k]["C3_grade_change_30m"], rows[k]["n_groups"], rows[k]["n_lot_steps"]))
        # C3 도 0.5%p 안이면 단순한 쪽
        c3 = rows[near[0]]["C3_grade_change_30m"]
        near = sorted([k for k in near if rows[k]["C3_grade_change_30m"] <= c3 + 0.005], key=lambda k: (rows[k]["n_groups"], rows[k]["n_lot_steps"]))
        chosen = near[0]
    else:
        chosen = "S0L0"
    for k, r in rows.items():
        print(f"{k} {r['label'][:14]:<14} C2 {r['C2_auc_franchise_vs_restaurants']:.3f} McD {r['auc_mcd_vs_restaurants']:.3f} "
              f"C3 {r['C3_grade_change_30m']:.3f} C4 {r['C4_pop_variance_share']:.3f} pop3km {r['w_pop_3km']:.3f} emp {r['w_emp_1km']:.3f} "
              f"CR {r['max_cr']:.3f} {''.join('✔' if x else '✘' for x in r['criteria'].values())}")
    print("선택:", chosen, "(통과:", ", ".join(ok) or "없음", ")")
    out = {"written_before_results": R2["written_before_results"], "rules": R2["rules"], "selection": R2["selection"], "chosen": chosen, "rows": rows}
    (A.RES / "model_variants.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    if "--adopt" in sys.argv and chosen != "S0L0":
        v, L = rows[chosen]["variant"], rows[chosen]["lot"]
        p = ROOT / "data" / "ahp_judgments.json"
        jall = json.loads(p.read_text(encoding="utf-8"))
        jj = judgments(v)
        jall["round1"] = {"structure": J["structure"], "questions": J["questions"], "note": "2026-12-11 1차 채택안 (2차 비교에서 바뀜)"}
        jall["structure"], jall["questions"] = jj["structure"], jj["questions"]
        jall["round2"]["adopted"] = chosen
        p.write_text(json.dumps(jall, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        cp = core.HERE / "config.json"
        cfg = json.loads(cp.read_text(encoding="utf-8"))
        spec_ = next(i for i in cfg["site"]["indicators"] if i["key"] == "lot_area_m2")
        spec_["rule"] = R2["lot_rules"][L]
        spec_["method"] = "원자료 → 규칙: " + ", ".join(
            f"{a:,}㎡ 이상 {b}점" for a, b in R2["lot_rules"][L]) + f" ({R2['lot_why'][L]})"
        cp.write_text(A.dump_config(cfg), encoding="utf-8")
        print(f"반영: AHP {v}, 대지 {L} → 이제 python scripts/09_ahp_review.py --apply")


if __name__ == "__main__":
    main()
