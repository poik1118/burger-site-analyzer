"""00. 원자료 기록표 — 파일마다 크기·SHA-256·(표 자료면) 행 수를 data/raw_manifest.csv 에 적고, app/data/sources.json 에 붙인다.

같은 원자료를 받았는지 확인하는 용도. 다시 받은 파일의 해시가 다르면 판이 바뀐 것이다.
실행: python scripts/00_manifest.py
"""
import csv
import hashlib
import io
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"

# sources.json 의 데이터 이름(앞부분) → 대표 원자료 파일
KEY_FILES = {
    "SGIS 격자 통계": "sgis/_census_reqdoc_1796367159237.zip",
    "토지특성정보": "vworld/토지특성",
    "개발제한구역": "vworld/개발제한구역/LSMD_CONT_UD801_경기.zip",
    "농업진흥지역도": "agri/한국농어촌공사_농업진흥지역도_20251231.zip",
    "도로명주소 위치정보요약DB": "juso/202611_위치정보요약DB_전체분.zip",
    "상가(상권)정보": "store/sangga_20260930.zip",
    "음식점 인허가": "permits",
    "행정동 경계": "boundary/HangJeongDong_ver20261001.geojson",
    "행정동별 성·연령별": "population/admdong_pop_age.csv",
    "전국 버스정류장": "transit/bus_stops.csv",
    "OpenStreetMap": "osm/south-korea-latest.osm.pbf",
    "화성시 스마트교차로": "traffic/hwaseong_smart_traffic.csv",
    "화성시 경계 (SGIS": "boundary/hwaseong_boundary_sgis_20250630.geojson",
}


def sha256(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def rows(p):
    """CSV 는 줄 수 - 1 (머리줄), zip 안 CSV 는 합계. 그 밖은 빈칸."""
    try:
        if p.suffix == ".csv":
            with p.open("rb") as f:
                return sum(1 for _ in f) - 1
        if p.suffix == ".zip":
            z = zipfile.ZipFile(p)
            csvs = [i for i in z.infolist() if i.filename.lower().endswith((".csv", ".txt"))]
            if csvs and all(i.file_size < 2e9 for i in csvs):
                return sum(sum(1 for _ in io.BufferedReader(z.open(i))) for i in csvs)
    except Exception:
        return ""
    return ""


def human(n):
    for u in ["B", "KB", "MB", "GB"]:
        if n < 1024:
            return f"{n:,.0f} {u}" if u == "B" else f"{n:,.1f} {u}"
        n /= 1024
    return f"{n:,.1f} TB"


def main():
    files = sorted(p for p in RAW.rglob("*") if p.is_file() and "_pages" not in p.parts)
    out = []
    for p in files:
        out.append({"file": str(p.relative_to(RAW)), "bytes": p.stat().st_size, "sha256": sha256(p), "rows": rows(p)})
        print(out[-1]["file"], human(out[-1]["bytes"]), out[-1]["sha256"][:12], out[-1]["rows"])
    with (ROOT / "data" / "raw_manifest.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["file", "bytes", "sha256", "rows"])
        w.writeheader()
        w.writerows(out)
    by = {o["file"]: o for o in out}
    src_path = ROOT / "app" / "data" / "sources.json"
    src = json.loads(src_path.read_text(encoding="utf-8"))
    for s in src:
        key = next((v for k, v in KEY_FILES.items() if s["name"].startswith(k)), None)
        if not key:
            continue
        hit = [o for f_, o in by.items() if f_ == key or f_.startswith(key + "/")]
        if not hit:
            continue
        s["file"] = key if len(hit) == 1 else f"{key}/ ({len(hit)}개 파일)"
        s["size"] = human(sum(o["bytes"] for o in hit))
        s["sha256"] = hit[0]["sha256"] if len(hit) == 1 else hashlib.sha256("".join(o["sha256"] for o in hit).encode()).hexdigest()
    src_path.write_text(json.dumps(src, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"raw_manifest.csv: {len(out)}개 파일 · sources.json 해시 붙임")


if __name__ == "__main__":
    main()
