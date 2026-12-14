"""01. 서버에서 바로 받을 수 있는 원자료를 data/raw/ 에 내려받는다 (재실행 시 있는 파일은 건너뜀).

로그인·신청이 필요한 자료(vworld, SGIS, 도로명주소, 농업진흥지역도)는 사람이 받아 data/raw/ 에 둔다 — 목록은 data/DATA_SOURCES.md.
실행: python scripts/01_download.py
"""
import json
import re
import subprocess
from pathlib import Path

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"

# (저장 폴더, 파일명, data.go.kr 번호 또는 직접 URL)
SOURCES = [
    ("boundary", "HangJeongDong_ver20261001.geojson",
     "https://raw.githubusercontent.com/vuski/admdongkor/master/ver20261001/HangJeongDong_ver20261001.geojson"),
    ("store", "sangga_20260930.zip", 15083033),          # 소상공인 상가(상권)정보
    ("population", "admdong_pop_age.csv", 15097972),       # 행정동 성·연령별 주민등록 인구
    ("transit", "bus_stops.csv", 15067528),                # 전국 버스정류장 위치
    ("housing", "applyhome_apt_sale.csv", 15101046),       # 청약홈 분양정보(입주예정월)
    ("housing", "apt_complex_id.csv", 15106861),           # 공동주택 단지 식별정보
    ("traffic", "hwaseong_smart_traffic.csv", 15161426),   # 화성시 스마트 교통량
    ("sgis", "sgis_free_grid_2024_1km_with_codebook.zip", 15141768),  # 무료판: 코드집(statistics_code.xlsx) 때문에 받음
    ("osm", "south-korea-latest.osm.pbf",
     "https://download.geofabrik.de/asia/south-korea-latest.osm.pbf"),
]


def sh(*args):
    return subprocess.run(args, capture_output=True, text=True, check=True).stdout


def data_go_kr_url(pid):
    """data.go.kr 파일데이터 페이지 → 실제 다운로드 주소 (사이트의 다운로드 버튼과 같은 절차)."""
    html = sh("curl", "-sL", "--max-time", "30", f"https://www.data.go.kr/data/{pid}/fileData.do")
    m = re.search(r"fn_fileDataDown\('(\d+)',\s*'([^']+)'", html)
    if not m:
        raise RuntimeError(f"{pid}: 다운로드 버튼을 찾지 못함")
    j = json.loads(sh("curl", "-s", "--max-time", "30", "-X", "POST",
                      "https://www.data.go.kr/tcs/dss/selectFileDataDownload.do",
                      "-d", f"publicDataDetailPk={m.group(2)}&publicDataPk={pid}&atchFileId=&fileDetailSn=1&publicDataTyCode=PR0051"))
    return f"https://www.data.go.kr/cmm/cmm/fileDownload.do?atchFileId={j['atchFileId']}&fileDetailSn={j['fileDetailSn']}"


def main():
    for folder, name, src in SOURCES:
        out = RAW / folder / name
        if out.exists() and out.stat().st_size > 0:
            print(f"있음  {out.relative_to(RAW)}")
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        url = data_go_kr_url(src) if isinstance(src, int) else src
        subprocess.run(["curl", "-sL", "--fail", "--retry", "3", "-o", str(out), url], check=True)
        print(f"받음  {out.relative_to(RAW)}  {out.stat().st_size / 1e6:.1f}MB")


if __name__ == "__main__":
    main()
