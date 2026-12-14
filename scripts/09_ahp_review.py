"""09. AHP 가중치 검토 — data/ahp_judgments.json(관점 3개의 쌍대비교) → 합친 행렬·일관성·사전 기준 비교 → (통과 시) config.json 반영.

순서
 1) 응답자(P1~P3)별 행렬과 문항별 기하평균(AIJ)으로 합친 행렬, 각각의 CR
 2) 세 가중치안 비교: 검토 전(data/results/config_before_ahp_review.json) / 새 안(합친 행렬) / 참고: 로지스틱 학습 가중치(validation.json V6)
    - C2 버거 프랜차이즈 자리 vs 영업 중 음식점 자리 AUROC
    - C3 음식점 자리 300곳을 동서남북 30m 옮겼을 때 기본 등급이 바뀌는 비율
    - C4 인구 지표 3개가 종합 점수 분산에서 차지하는 몫 (공분산 분해 Σ cov(w_i s_i, 종합)/var(종합))
 3) 결과 → data/results/ahp_compare.json, 검토표 → docs/AHP_검토표.html
 4) --apply: 사전 기준을 모두 넘으면 config.json 의 trade.ahp·site.ahp·top 을 새 안으로 바꾼다 (그 뒤 05·06·07 다시 실행)
실행: python scripts/09_ahp_review.py [--apply]
"""
import html
import json
import re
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

J = json.loads((ROOT / "data" / "ahp_judgments.json").read_text(encoding="utf-8"))
RES = ROOT / "data" / "results"
POP = ["pop_3km", "pop_1km", "pop_growth_3km"]
FRANCHISE = ["맥도날드", "롯데리아", "버거킹", "맘스터치", "KFC", "노브랜드버거", "프랭크버거"]


# ---------- 1) 행렬 ----------
def matrix(level, order, who, jj=None):
    """level 문항으로 쌍대비교 행렬. who = 'P1'… 또는 'agg'(기하평균). jj = 다른 응답 묶음(구조 비교 실험용)."""
    n = len(order)
    m = np.ones((n, n))
    for q in (jj or J)["questions"]:
        if q["level"] != level:
            continue
        v = float(np.exp(np.mean(np.log(list(q["v"].values()))))) if who == "agg" else float(q["v"][who])
        v = round(v, 4)
        i, j = order.index(q["a"]), order.index(q["b"])
        m[i, j], m[j, i] = v, round(1 / v, 4)
    return m.tolist()


def new_ahp(jj=None):
    s = (jj or J)["structure"]
    tg = s["trade_groups"]
    trade = {"order": core.CFG["trade"]["ahp"]["order"],
             "groups": {"order": tg["order"], "labels": tg["labels"], "matrix": matrix("trade_groups", tg["order"], "agg", jj)},
             "members": {g: {"order": ks, "matrix": matrix(g, ks, "agg", jj) if len(ks) > 1 else [[1]]} for g, ks in tg["members"].items()}}
    site = {"order": s["site"]["order"], "matrix": matrix("site", s["site"]["order"], "agg", jj)}
    top = {"order": s["top"]["order"], "matrix": matrix("top", s["top"]["order"], "agg", jj)}
    return trade, site, top


def consistency(jj=None):
    J_ = jj or J
    s = J_["structure"]
    levels = [("trade_groups", s["trade_groups"]["order"])] + [(g, ks) for g, ks in s["trade_groups"]["members"].items() if len(ks) > 2] \
        + [("site", s["site"]["order"])]
    out = {}
    for who in list(J_["respondents"]) + ["agg"]:
        out[who] = {lv: round(core.ahp(matrix(lv, order, who, jj))[3], 4) for lv, order in levels}
    return out


# ---------- 2) 비교 ----------
BEFORE = RES / "config_before_ahp_review.json"   # 검토 전 config (처음 --apply 때 저장) — 반영 뒤에 다시 돌려도 같은 비교가 나오게


def scheme_weights():
    old = json.loads(BEFORE.read_text(encoding="utf-8")) if BEFORE.exists() else core.CFG
    cur = {"trade": pd.Series(core.part_weights(old["trade"]["ahp"])["weights"]), "site": pd.Series(core.part_weights(old["site"]["ahp"])["weights"]),
           "top": dict(zip(old["top"]["order"], core.ahp(old["top"]["matrix"])[0].round(4).tolist()))}
    t, s, top = new_ahp()
    tw, sw = core.part_weights(t)["weights"], core.part_weights(s)["weights"]
    topw = dict(zip(top["order"], core.ahp(top["matrix"])[0].round(4).tolist()))
    new = {"trade": pd.Series(tw), "site": pd.Series(sw), "top": topw}
    v6 = json.loads((APP / "data" / "validation.json").read_text(encoding="utf-8"))["v6"]["logistic_weight_pos"]
    lw = pd.Series(v6)
    lt, ls = lw[cur["trade"].index], lw[cur["site"].index]
    logi = {"trade": lt / lt.sum(), "site": ls / ls.sum(), "top": {"trade": lt.sum() / lw.sum(), "site": ls.sum() / lw.sum()}}
    return {"검토 전": cur, "새 안": new, "참고: 로지스틱": logi}


def total(sc, w):
    parts = {}
    for p in ["trade", "site"]:
        s = sc[w[p].index]
        avail = s.notna()
        ws = (avail * w[p]).sum(axis=1)
        parts[p] = (s.fillna(0) * w[p]).sum(axis=1) / ws.where(ws > 0)
    return w["top"]["trade"] * parts["trade"] + w["top"]["site"] * parts["site"]


def auc(pos, neg):
    pos, neg = np.asarray(pos, float), np.asarray(neg, float)
    pos, neg = pos[~np.isnan(pos)], neg[~np.isnan(neg)]
    return round(float(mannwhitneyu(pos, neg).statistic / (len(pos) * len(neg))), 3)


def letter(p):
    return np.select([p >= g["min_pct"] for g in core.CFG["grades"]], [g["level"] for g in core.CFG["grades"]], "D")


def scores_at(lon, lat, parcels=None):
    lon, lat = np.asarray(lon, float), np.asarray(lat, float)
    if parcels is None:
        parcels = np.array([geo.site_parcel(a, b)[0] for a, b in zip(lat, lon)], dtype=object)
        parcels = np.array([-1 if p is None else p for p in parcels])
    raw = pd.concat([core.trade_raw(lon, lat), core.site_raw(np.asarray(parcels), lon, lat)], axis=1)
    return core.indicator_scores(raw)


def compare():
    comm = core.COMM.reset_index(drop=True)
    sc_comm = scores_at(comm.lon, comm.lat, comm.parcel.to_numpy())
    v1 = pd.read_csv(RES / "v1_hwaseong_burger_scores.csv")
    keys = list(core.IND)
    sc_fr = v1[v1.brand.isin(FRANCHISE)][[f"s_{k}" for k in keys]].set_axis(keys, axis=1)
    sc_mc = v1[v1.brand == "맥도날드"][[f"s_{k}" for k in keys]].set_axis(keys, axis=1)
    # 30m 이동: 음식점 자리 300곳 × 4방향
    rng = np.random.default_rng(7)
    sub = comm.iloc[rng.choice(len(comm), 300, replace=False)].reset_index(drop=True)
    moved = [scores_at(sub.lon + dx / geo.KX, sub.lat + dy / geo.KY) for dx, dy in [(30, 0), (-30, 0), (0, 30), (0, -30)]]
    sc_sub = scores_at(sub.lon, sub.lat, sub.parcel.to_numpy())
    full = sc_comm.dropna()
    out, base_tot = {}, None
    for name, w in scheme_weights().items():
        t_comm = total(sc_comm, w)
        ref = t_comm.dropna().to_numpy()
        pct = lambda t: core.midrank_pct(ref, t.fillna(-1).to_numpy())
        g0 = letter(pct(total(sc_sub, w)))
        changed = np.mean([np.mean(letter(pct(total(m, w))) != g0) for m in moved])
        # 분산 분해 (모든 지표가 있는 음식점 자리)
        tw = pd.concat([w["trade"] * w["top"]["trade"], w["site"] * w["top"]["site"]])
        contrib = full[tw.index] * tw
        tt = contrib.sum(axis=1)
        share = {k: float(np.cov(contrib[k], tt)[0, 1] / tt.var()) for k in tw.index}
        pfr, pmc = pct(total(sc_fr, w)), pct(total(sc_mc, w))
        out[name] = {
            "weights_total": {k: round(float(v), 4) for k, v in tw.items()},
            "top": {k: round(float(v), 3) for k, v in w["top"].items()},
            "pop_weight_share": round(float(tw[POP].sum()), 3),
            "C2_auc_franchise_vs_restaurants": auc(total(sc_fr, w), t_comm),
            "auc_mcd_vs_restaurants": auc(total(sc_mc, w), t_comm),
            "C3_grade_change_30m": round(float(changed), 3),
            "C4_pop_variance_share": round(sum(share[k] for k in POP), 3),
            "variance_share": {k: round(v, 3) for k, v in share.items()},
            "franchise_grade_A": round(float((pfr >= 90).mean()), 3), "franchise_grade_AB": round(float((pfr >= 70).mean()), 3),
            "mcd_mean_pct": round(float(pmc.mean()), 1),
        }
        if base_tot is None:
            base_tot = t_comm
        out[name]["spearman_vs_current"] = round(float(spearmanr(base_tot, t_comm, nan_policy="omit")[0]), 3)
        out[name]["restaurant_grade_same_as_current"] = round(float(np.mean(letter(pct(t_comm)) == letter(core.midrank_pct(base_tot.dropna().to_numpy(), base_tot.fillna(-1).to_numpy())))), 3)
    return out


def verdict(cmp, cons):
    cur, new = cmp["검토 전"], cmp["새 안"]
    c = {"C1": all(v < 0.1 for who in cons.values() for v in who.values()),
         "C2": new["C2_auc_franchise_vs_restaurants"] >= cur["C2_auc_franchise_vs_restaurants"] - 0.01,
         "C3": new["C3_grade_change_30m"] <= cur["C3_grade_change_30m"] + 0.01,
         "C4": new["C4_pop_variance_share"] < cur["C4_pop_variance_share"]}
    return c, all(c.values())


# ---------- 3) 쓰기 ----------
def dump_config(cfg):
    s = json.dumps(cfg, ensure_ascii=False, indent=1)
    inner = re.compile(r'\[(?:[^\[\]{}"]|"(?:\\.|[^"\\])*")*\]')
    return inner.sub(lambda m: json.dumps(json.loads(m.group(0)), ensure_ascii=False), s) + "\n"


def reasons(level, labels):
    out = []
    for q in J["questions"]:
        if q["level"] != level:
            continue
        g = float(np.exp(np.mean(np.log(list(q["v"].values())))))
        vs = "·".join(f"{k} {v:g}" for k, v in q["v"].items())
        out.append(f"{labels(q['a'])} vs {labels(q['b'])} = {g:.2f} ({vs}): {q['why']}")
    return out


def apply(cfg):
    t, s, top = new_ahp()
    tg = J["structure"]["trade_groups"]
    name = lambda k: tg["labels"].get(k) or core.IND.get(k, {}).get("name", k)
    t["reasons"] = [f"묶음: {tg['why']}"] + reasons("trade_groups", name) + [r for g in tg["members"] for r in reasons(g, name)]
    s["reasons"] = reasons("site", name)
    t["source"] = s["source"] = "data/ahp_judgments.json → scripts/09_ahp_review.py (관점 3개 기하평균)"
    cfg["trade"]["ahp"], cfg["site"]["ahp"] = t, s
    cfg["top"] = {**cfg["top"], "order": top["order"], "matrix": top["matrix"],
                  "reasons": reasons("top", lambda k: J["structure"]["top"]["labels"][k])}
    return cfg


def sheet(cmp, cons, crit, ok):
    """팀 검토표 HTML (질문·세 관점 응답·근거·합친 값, 가중치 전후, 사전 기준 결과)."""
    e = html.escape
    st = J["structure"]
    lab = lambda k: st["trade_groups"]["labels"].get(k) or st["top"]["labels"].get(k) or core.IND.get(k, {}).get("name", k)
    sec = {"top": "1. 상권 vs 부지", "trade_groups": "2. 상권 안의 세 묶음", "resident": "3. 거주 수요 묶음 안", "draw": "4. 집객·교통 묶음 안",
           "site": "5. 부지 지표"}

    def scale(v):
        if abs(v - 1) < 0.05:
            return "같음"
        return f"왼쪽 {v:.1f}배" if v > 1 else f"오른쪽 {1 / v:.1f}배"

    qs = ""
    for lv, title in sec.items():
        qs += f"<h3>{title}</h3><table><tr><th>번호</th><th>왼쪽</th><th>오른쪽</th><th>P1</th><th>P2</th><th>P3</th><th>합친 값</th><th>근거</th></tr>"
        for q in [q for q in J["questions"] if q["level"] == lv]:
            g = float(np.exp(np.mean(np.log(list(q["v"].values())))))
            qs += (f"<tr><td>{q['id']}</td><td>{e(lab(q['a']))}</td><td>{e(lab(q['b']))}</td>"
                   + "".join(f"<td class=n>{scale(q['v'][p])}</td>" for p in ["P1", "P2", "P3"])
                   + f"<td class=n><b>{scale(g)}</b></td><td class=why>{e(q['why'])}</td></tr>")
        qs += "</table>"
    names = list(cmp)
    wrows = "".join(f"<tr><td>{e(core.IND[k]['name'])}{' ★' if k in POP else ''}</td>"
                    + "".join(f"<td class=n>{cmp[n]['weights_total'][k]:.3f}</td>" for n in names) + "</tr>" for k in core.IND)
    mrows = [("인구 지표 3개 가중치 합", "pop_weight_share", "{:.3f}"), ("C4 인구 지표의 점수 분산 몫", "C4_pop_variance_share", "{:.3f}"),
             ("C2 프랜차이즈 vs 음식점 AUROC", "C2_auc_franchise_vs_restaurants", "{:.3f}"), ("맥도날드 vs 음식점 AUROC", "auc_mcd_vs_restaurants", "{:.3f}"),
             ("C3 30m 이동 시 등급 변경", "C3_grade_change_30m", "{:.1%}"), ("버거 프랜차이즈 A 비율", "franchise_grade_A", "{:.0%}"),
             ("버거 프랜차이즈 A+B 비율", "franchise_grade_AB", "{:.0%}"), ("맥도날드 평균 백분위", "mcd_mean_pct", "{:.1f}"),
             ("검토 전과 순위 상관(음식점 자리)", "spearman_vs_current", "{:.3f}"), ("음식점 자리 등급이 검토 전과 같은 비율", "restaurant_grade_same_as_current", "{:.0%}")]
    mt = "".join(f"<tr><td>{a}</td>" + "".join(f"<td class=n>{f.format(cmp[n][k])}</td>" for n in names) + "</tr>" for a, k, f in mrows)
    cr = "".join(f"<tr><td>{e(J['respondents'][w]['name']) if w in J['respondents'] else '<b>합친 행렬</b>'}</td>"
                 + "".join(f"<td class=n>{v:.3f}</td>" for v in d.values()) + "</tr>" for w, d in cons.items())
    crh = "".join(f"<th>{e({'trade_groups': '상권 묶음', 'resident': '거주 수요', 'site': '부지'}.get(k, k))}</th>" for k in next(iter(cons.values())))
    rules = "".join(f"<li>{'✅' if crit[r[:2]] else '❌'} {e(r)}</li>" for r in J["preregistered_criteria"]["rules"])
    resp = "".join(f"<li><b>{p} {e(r['name'])}</b> — {e(r['basis'])}</li>" for p, r in J["respondents"].items())
    return f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>맥도날드 입지 AHP 검토표</title>
<meta name="claude:viewport-fit-sides" content="cover">
<style>
/* 검토 문서: 한 단 읽기, 표는 가로 스크롤 */
:root{{--bg:#fbfaf7;--ink:#1f2328;--muted:#5d6470;--line:#dcd9d2;--head:#efece5;--note:#fff6dc;--note-line:#e8cf86;--accent:#b3261e}}
@media (prefers-color-scheme:dark){{:root:not([data-theme="light"]){{--bg:#17191c;--ink:#e6e4df;--muted:#a3a7ad;--line:#33373d;--head:#23262b;--note:#2e2818;--note-line:#6b5a2a;--accent:#ff8a80;color-scheme:dark}}}}
:root[data-theme="dark"]{{--bg:#17191c;--ink:#e6e4df;--muted:#a3a7ad;--line:#33373d;--head:#23262b;--note:#2e2818;--note-line:#6b5a2a;--accent:#ff8a80;color-scheme:dark}}
body{{font-family:Pretendard,"Noto Sans KR",system-ui,sans-serif;max-width:1100px;margin:0 auto;padding-block:24px;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px));color:var(--ink);line-height:1.6;background:var(--bg)}}
h1,h2,h3{{text-wrap:balance}}h2{{margin-top:32px;padding-bottom:4px;border-bottom:2px solid var(--ink)}}
table{{border-collapse:collapse;width:100%;margin:8px 0 20px;font-size:13px}}th,td{{border:1px solid var(--line);padding:5px 7px;vertical-align:top}}
th{{background:var(--head);text-align:left}}.n{{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}}.why{{color:var(--muted);min-width:260px}}
.team{{white-space:nowrap;color:var(--muted)}}.box{{background:var(--note);border:1px solid var(--note-line);padding:10px 14px;border-radius:6px}}
.wrap{{overflow-x:auto}}code{{font-size:12px}}.small{{font-size:12px;color:var(--muted)}}</style>
<h1>AHP 가중치 검토표</h1>
<p>작성 {J['written']} · 상태: <b>{e(J['review_status'])}</b> · 자료: <code>data/ahp_judgments.json</code> → <code>scripts/09_ahp_review.py</code></p>
<div class="box"><b>읽는 법.</b> 각 줄은 "왼쪽 지표와 오른쪽 지표 중 맥도날드 입지에 무엇이 몇 배 중요한가"입니다.
P1~P3은 사람이 아니라 <b>AI가 서로 다른 근거 관점에서 작성한 응답</b>이고, 세 값을 기하평균으로 합친 값이 실제 가중치가 됩니다.
팀원 검토가 어려워 팀이 확정을 위임했고, 1~3차 사전 기준 비교와 선택에 쓰지 않은 자료(화성 밖 맥도날드) 확인을 거쳐 이 판단을 확정했습니다 — 비교 결과는 매뉴얼 4.2절.</div>
<h2>응답 관점</h2><ul>{resp}</ul>
<h2>왜 다시 정하나 — 인구 중복</h2><p>{e(st['trade_groups']['why'])} 그래서 상권 지표를 <b>거주 수요(3km 인구·1km 인구·인구 증가) / 직장 수요(1km 종사자) / 집객·교통(500m 점포·버스정류장)</b> 세 묶음으로 나눠, 묶음끼리 먼저 비교하고 묶음 안에서 나눕니다.</p>
<h2>질문과 응답</h2><div class="wrap">{qs}</div>
<h2>일관성 (CR, 0.1 미만이면 통과)</h2><div class="wrap"><table><tr><th>응답</th>{crh}</tr>{cr}</table></div>
<h2>결과 비교 — 기준은 결과 계산 전에 정함</h2><ul>{rules}</ul>
<p><b>결정: {'새 안 채택' if ok else '검토 전 유지'}</b> — {e(J['preregistered_criteria']['decision'])}</p>
<div class="wrap"><table><tr><th>지표 (종합 점수 안 가중치, ★ 인구)</th>{''.join(f'<th>{e(n)}</th>' for n in names)}</tr>{wrows}</table></div>
<div class="wrap"><table><tr><th>검증</th>{''.join(f'<th>{e(n)}</th>' for n in names)}</tr>{mt}</table></div>
<p class="small">음식점 자리 = 화성시 영업 중 음식점 5,000곳(등급 기준 집합). 30m 이동 = 그중 300곳 × 동서남북. 로지스틱 = 매장 위치로 학습한 가중치(V6) — 순환 검증 문제로 채택 후보가 아니며 "데이터가 말하는 방향" 참고용.</p>
"""


def main():
    cons = consistency()
    print("CR", json.dumps(cons, ensure_ascii=False))
    cmp = compare()
    crit, ok = verdict(cmp, cons)
    for n, r in cmp.items():
        print(n, {k: v for k, v in r.items() if k not in ("weights_total", "variance_share")})
    print("기준", crit, "→", "채택" if ok else "검토 전 유지")
    RES.mkdir(exist_ok=True)
    (RES / "ahp_compare.json").write_text(json.dumps({"consistency": cons, "criteria": crit, "adopt": ok, "schemes": cmp},
                                                     ensure_ascii=False, indent=1), encoding="utf-8")
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "AHP_검토표.html").write_text(sheet(cmp, cons, crit, ok), encoding="utf-8")
    if "--apply" in sys.argv:
        if not ok:
            print("사전 기준 미통과 → config 를 바꾸지 않음")
            return
        p = APP / "config.json"
        cfg = json.loads(p.read_text(encoding="utf-8"))
        if not BEFORE.exists():
            BEFORE.write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
        p.write_text(dump_config(apply(cfg)), encoding="utf-8")
        print("config.json 반영 → 05·06·07 다시 실행")


if __name__ == "__main__":
    main()
