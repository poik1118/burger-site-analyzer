"""07. 지정 후보지 → 보고서 PDF·JSON + 비교표 CSV. 서버를 띄우지 않고 API와 같은 함수를 부른다.

입력: data/candidates.csv  (열: id, q  또는  id, lat, lon — q는 주소)
출력: outputs/candidates/{id}.pdf · {id}.html · {id}.json, outputs/candidates/compare.csv
실행: python scripts/07_candidates.py [입력 CSV]
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import core  # noqa: E402
import geo  # noqa: E402
import main  # noqa: E402
import report  # noqa: E402


def run(row):
    if isinstance(row.get("q"), str) and row["q"].strip():
        place = geo.geocode(row["q"])
        if place.get("is_coord"):                       # q 에 '위도, 경도'를 적은 경우
            return core.analyze_coord(place["lat"], place["lon"])
        place["input"] = f"주소 {row['q']}"
        return core.analyze(place["lat"], place["lon"], place)
    return core.analyze_coord(row["lat"], row["lon"])   # 서비스와 같게: 가장 가까운 상가 주소로 바꿔 분석


def main_():
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "candidates.csv"
    out = ROOT / "outputs" / "candidates"
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for _, r in pd.read_csv(src, dtype={"id": str}).iterrows():
        try:
            res = run(r)
        except geo.InputError as e:
            rows.append({"id": r["id"], "error": str(e)})
            print(r["id"], "400:", e)
            continue
        (out / f"{r['id']}.pdf").write_bytes(report.html_to_pdf(report.site_html(res, for_pdf=True)))
        (out / f"{r['id']}.html").write_text(report.site_html(res, f"{r['id']}.pdf"), encoding="utf-8")
        (out / f"{r['id']}.json").write_text(json.dumps(main.clean(res), ensure_ascii=False, indent=1), encoding="utf-8")
        rows.append({"id": r["id"], "address": res["address"], "lat": res["lat"], "lon": res["lon"], "dong": res["dong"],
                     "knockout": res["knockout"]["status"], "score": res["score"], "percentile": res["percentile"], "percentile_city": res["percentile_city"],
                     "trade": res["trade_score"], "site": res["site_score"], "level": res["level"], "opinion": res["opinion"],
                     "form": res["store_form"], "cannibal_overlap": round(res["context"]["cannibal"]["overlap"], 3),
                     "nearest_mcd": res["context"]["nearest_mcdonalds"][0]["name"],
                     "nearest_mcd_m": res["context"]["nearest_mcdonalds"][0]["distance_m"],
                     **{f"s_{k}": v["score"] for k, v in res["indicators"].items()}})
        print(r["id"], res["opinion"], res["score"], res["percentile"])
    pd.DataFrame(rows).to_csv(out / "compare.csv", index=False, encoding="utf-8-sig")
    print("→", out)


if __name__ == "__main__":
    main_()
