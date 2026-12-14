"""02. 행정안전부 식품 인허가 API에서 화성시 일반·휴게음식점 전체(영업·폐업 포함)를 받아 CSV로 고정한다.

키: pr4/env.txt 의 DATA_GO_KR_REST_KEY(휴게), DATA_GO_KR_GENERAL_KEY(일반) — 커밋하지 않는다.
화성시 = 개방자치단체코드 5530000 (2026-12 확인: 주소 '경기도 화성시' 검색과 건수 거의 같음).
실행: python scripts/02_fetch_permits.py
"""
import csv
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw" / "permits"
HWASEONG = "5530000"
APIS = {"rest_cafes": "DATA_GO_KR_REST_KEY", "general_restaurants": "DATA_GO_KR_GENERAL_KEY"}
ROWS = 100  # API 최대값 (더 크게 요청해도 100건만 옴)


def load_keys():
    keys = {}
    for line in (ROOT / "env.txt").read_text(encoding="utf-8").splitlines():
        k, _, v = line.partition("=")
        if k.strip().startswith("DATA_GO_KR_"):
            keys[k.strip()] = v.strip()
    return keys


def page(api, key, no):
    q = urllib.parse.urlencode({"serviceKey": key, "pageNo": no, "numOfRows": ROWS, "returnType": "json",
                                "cond[OPN_ATMY_GRP_CD::EQ]": HWASEONG})
    for attempt in range(4):  # 공공데이터포털은 가끔 504를 준다 → 기다렸다 다시
        try:
            with urllib.request.urlopen(f"https://apis.data.go.kr/1741000/{api}/info?{q}", timeout=120) as r:
                body = json.load(r)["response"]["body"]
            return body["totalCount"], (body.get("items") or {}).get("item") or []
        except Exception as e:
            if attempt == 3:
                raise
            print(f"  {api} p{no}: {e} → 재시도", flush=True)
            time.sleep(10 * (attempt + 1))
    raise RuntimeError("unreachable")


def cached_page(api, key, no):
    """페이지마다 파일로 저장 → 중간에 끊겨도 다시 실행하면 이어 받는다."""
    f = OUT / "_pages" / api / f"{no:04d}.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    total, items = page(api, key, no)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps([total, items], ensure_ascii=False), encoding="utf-8")
    return total, items


def main():
    keys = load_keys()
    OUT.mkdir(parents=True, exist_ok=True)
    for api, keyname in APIS.items():
        path = OUT / f"hwaseong_{api}.csv"
        if path.exists():
            print(f"{api}: 이미 있음, 건너뜀")
            continue
        total, rows = cached_page(api, keys[keyname], 1)
        for no in range(2, -(-total // ROWS) + 1):
            _, more = cached_page(api, keys[keyname], no)
            rows += more
            if no % 20 == 0:
                print(f"  {api}: {len(rows)}/{total}", flush=True)
        assert len(rows) == total, f"{api}: {len(rows)} != {total}"
        # 이어 받는 사이 원본이 바뀌면 페이지가 밀려 중복·누락이 생긴다 → 관리번호로 확인
        assert len({r["MNG_NO"] for r in rows}) == total, f"{api}: 중복 있음 → _pages/{api} 지우고 다시"
        cols = sorted({c for r in rows for c in r})
        with path.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
        print(f"{api}: {len(rows)}건 → {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
