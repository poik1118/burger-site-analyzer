"""맥도날드 화성시 입지 보고서 API (FastAPI) + 웹 대시보드(중앙 콘솔).

실행:  uvicorn main:app --port 8000          (이 폴더에서. 공개 시연: --host 0.0.0.0 --port 6000)
주소:  GET /                              지도 화면 — 지도 기반 · API 기반 · 콘솔 탭
       GET /dashboard                     콘솔 (후보지 비교, 서버 상태·검증 요약, 최근 요청 기록)
       GET /manual                        매뉴얼 보고서 HTML (format=pdf 면 PDF)
       GET /report/coord?lat=&lon=        위경도 → 입지 보고서 PDF
       GET /report/address?q=             주소(도로명·지번·건물 이름, 또는 '위도, 경도') → 입지 보고서 PDF
       GET /<주소 또는 위도,경도>            링크 뒤에 바로 적어도 보고서 PDF  (예: /경기도 화성시 효행로 269, /37.2055,127.0372)
       보고서 형식: format=pdf(기본) · html · json (지표·점수 JSON)
       GET /api/analyze · status · history · geocode · reverse · nearby · suggest · stores · competitors · boundary  (화면용 JSON)
화성시 밖 좌표·찾을 수 없는 주소 → 400 + 이유. 인터넷 없이 app/data만 사용.
"""
import math
import re
import threading
import time
from collections import Counter, OrderedDict, deque
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlencode

import numpy as np
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

import core
import geo
import report

app = FastAPI(title="맥도날드 화성시 입지 보고서 API")


_FIELD = {"lat": "위도(lat)", "lon": "경도(lon)", "q": "주소(q)", "n": "개수(n)", "limit": "개수(limit)"}


@app.exception_handler(RequestValidationError)
def bad_request(request: Request, exc: RequestValidationError):
    """FastAPI 기본 422(영어) 대신 과제 규격대로 400 + 한국어 이유."""
    why = []
    for er in exc.errors():
        f = _FIELD.get(str(er["loc"][-1]), str(er["loc"][-1]))
        why.append(f"{f} 값이 없습니다" if er["type"] == "missing" else f"{f} 값이 올바르지 않습니다 ({er.get('input')!s:.30})")
    return JSONResponse({"detail": "; ".join(why) + " — 예: report/coord?lat=37.2055&lon=127.0372"}, status_code=400)
HERE = Path(__file__).parent
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")   # 글꼴 등 (링크 뒤 주소 경로보다 먼저)
STARTED = time.time()
HISTORY = deque(maxlen=300)          # 최근 요청 (서버 메모리 — 재시작하면 비워짐)
COUNT = Counter()
_LOCK = threading.Lock()             # COUNT·HISTORY·PDF 캐시 갱신
PDF_SLOTS = threading.BoundedSemaphore(2)    # PDF 동시 생성 2개까지 (CPU 2코어·메모리 4GB 서버)
PDF_CACHE = OrderedDict()            # 같은 위치·같은 모델이면 PDF 재사용 (최근 64개)


def finite(*xs):
    """위경도에 nan·inf 가 오면 400 으로 (cKDTree·round 에서 500 이 나지 않게)."""
    for x in xs:
        if x is not None and not math.isfinite(x):
            raise geo.InputError(f"위경도는 유한한 숫자여야 합니다: {x}")


def clean(o):
    """JSON으로 못 보내는 NaN·numpy 값을 정리."""
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if hasattr(o, "item"):
        o = o.item()
    if isinstance(o, float) and math.isnan(o):
        return None
    return o


def log(route, inp, res=None, err=None, ms=0):
    with _LOCK:
        COUNT[route] += 1
        COUNT["error" if err else "ok"] += 1
    row = {"time": datetime.now().strftime("%m-%d %H:%M:%S"), "route": route, "input": inp, "ms": ms}
    if res:
        row.update(address=res.get("address"), lat=res["lat"], lon=res["lon"], dong=res["dong"], score=res["score"],
                   percentile=res["percentile"], level=res["level"], opinion=res["opinion"])
    if err:
        row["error"] = err
    HISTORY.appendleft(row)


def analyze_query(q=None, lat=None, lon=None, input_lat=None, input_lon=None):
    """주소·좌표 어느 쪽이 와도 같은 분석으로. 좌표 모양 문자열('37.2, 126.83')도 좌표로 처리."""
    finite(lat, lon, input_lat, input_lon)
    if lat is not None and lon is not None:
        return core.analyze_coord(lat, lon)          # 과제 규격: 가장 가까운 상가 주소로 바꿔 분석
    if not q or not q.strip():
        raise geo.InputError("주소(q) 또는 위경도(lat, lon)를 넣어 주세요.")
    place = geo.geocode(q)
    if place.get("is_coord"):
        return core.analyze_coord(place["lat"], place["lon"])
    place["input"] = f"주소 {q}"
    res = core.analyze(place["lat"], place["lon"], place)
    if input_lat is not None and input_lon is not None:      # 지도에서 위경도로 찾은 뒤 주변 주소를 고른 경우
        d = float(np.hypot((input_lon - res["lon"]) * geo.KX, (input_lat - res["lat"]) * geo.KY))
        res["input_point"] = {"lat": input_lat, "lon": input_lon, "distance_m": round(d), "how": "지도에서 고른 주변 주소"}
    return res


def run(route, fmt, q=None, lat=None, lon=None, html_error=False, request=None, input_lat=None, input_lon=None):
    t = time.time()
    inp = q if q is not None else f"{lat}, {lon}"
    fmt = (fmt or "pdf").lower()
    if fmt not in ("pdf", "html", "json"):
        raise HTTPException(400, "format 은 pdf · html · json 중 하나입니다.")
    try:
        res = analyze_query(q, lat, lon, input_lat, input_lon)
    except geo.InputError as e:
        log(route, inp, err=str(e), ms=round((time.time() - t) * 1000))
        if html_error:
            return HTMLResponse(error_page(str(e), inp, request), status_code=400)
        raise HTTPException(400, str(e))
    log(route, inp, res, ms=round((time.time() - t) * 1000))
    if fmt == "json":
        return JSONResponse(clean(res))
    if fmt == "html":
        params = dict(request.query_params) if request else {}
        params["format"] = "pdf"
        return HTMLResponse(report.site_html(res, "?" + urlencode(params), font_base=font_base(request)))
    key = (round(res["lat"], 6), round(res["lon"], 6), res.get("input"), str(res.get("input_point")), core.CFG["version"])
    return pdf_response(make_pdf(key, lambda: report.site_html(res, for_pdf=True)), "입지보고서.pdf")


def make_pdf(key, build_html):
    """PDF 생성: 같은 key 면 캐시, 아니면 동시 2개까지만 (나머지는 30초까지 기다리고 그래도 막히면 503)."""
    with _LOCK:
        if key in PDF_CACHE:
            PDF_CACHE.move_to_end(key)
            return PDF_CACHE[key]
    if not PDF_SLOTS.acquire(timeout=30):
        raise HTTPException(503, "PDF 요청이 몰려 있습니다. 잠시 뒤 다시 시도하거나 format=html 로 보세요.")
    try:
        data = report.html_to_pdf(build_html())
    finally:
        PDF_SLOTS.release()
    with _LOCK:
        PDF_CACHE[key] = data
        while len(PDF_CACHE) > 64:
            PDF_CACHE.popitem(last=False)
    return data


def font_base(request):
    """보고서 HTML 이 글꼴을 찾는 상대 경로. /report/coord → ../static/fonts/, /주소 → static/fonts/ (공개 주소 앞 /아이디 와 무관)."""
    depth = request.url.path.count("/") - 1 if request else 0
    return "../" * depth + "static/fonts/"


def pdf_response(data, filename):
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(filename)}"})


# PDF 변환기는 처음 쓸 때 준비로 몇 초 걸리므로 서버가 뜰 때 뒤에서 매뉴얼 PDF 를 한 번 만들어 캐시에 둔다 (실제 글꼴 경로까지 데움)
threading.Thread(target=lambda: make_pdf(("manual", core.CFG["version"]), lambda: report.manual_html(for_pdf=True)), daemon=True).start()


def error_page(msg, inp, request=None):
    esc = lambda x: str(x).replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")
    fb = font_base(request)                     # …/static/fonts/ (경로 깊이에 맞춘 상대 경로)
    home = fb.replace("static/fonts/", "") or "./"
    return f"""<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>보고서를 만들 수 없습니다</title><link rel="stylesheet" href="{fb}fonts.css">
<body style="margin:0;background:#f4f3ef;color:#1b1a18;font:15px/1.7 Pretendard,'Apple SD Gothic Neo','Noto Sans KR',sans-serif;word-break:keep-all">
<main style="max-width:640px;margin:96px auto;padding:0 24px">
<p style="color:#6b665e;font-size:13px;margin:0 0 8px">맥도날드 화성시 입지 보고서 · 400</p>
<h1 style="font-size:24px;font-weight:700;margin:0 0 16px">보고서를 만들 수 없습니다</h1>
<p style="margin:0 0 8px"><span style="color:#6b665e">입력</span>&nbsp; {esc(inp)}</p>
<p style="margin:0 0 24px;border-left:2px solid #ab4239;padding-left:12px">{esc(msg)}</p>
<p style="color:#55514b;font-size:13px;margin:0 0 4px">이렇게 넣으면 됩니다</p>
<p style="margin:0 0 24px;font-family:ui-monospace,Menlo,monospace;font-size:13px;color:#55514b">…/경기도 화성시 효행구 효행로 269<br>…/화성시 병점동 372-1<br>…/37.2055,127.0372</p>
<a href="{home}" style="color:#1b1a18">첫 화면(콘솔)으로</a></main></body></html>"""


def fill(page):
    return page.replace("{{TEAM}}", core.CFG.get("team", "")).replace("{{VERSION}}", core.CFG["version"])


@app.get("/", response_class=HTMLResponse)
def home(request: Request, q: str | None = None, lat: float | None = None, lon: float | None = None, format: str = "pdf"):
    if q or (lat is not None and lon is not None):        # /?q=주소 처럼 와도 바로 보고서
        return run("/?q", format, q, lat, lon, html_error=format.lower() != "json", request=request)
    return fill((HERE / "static" / "index.html").read_text(encoding="utf-8"))


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(embed: str = "0"):
    page = fill((HERE / "dashboard.html").read_text(encoding="utf-8"))
    return page.replace("<body>", '<body class="embed">') if embed not in ("0", "", "false") else page


@app.get("/manual")
def manual(format: str = "pdf"):
    """매뉴얼 — PDF(기본, 과제 규격), format=html 이면 같은 내용의 A4 HTML."""
    with _LOCK:
        COUNT["/manual"] += 1
    if format.lower() == "pdf":
        return pdf_response(make_pdf(("manual", core.CFG["version"]), lambda: report.manual_html(for_pdf=True)), "manual.pdf")
    if format.lower() != "html":
        raise HTTPException(400, "format 은 html 또는 pdf 입니다.")
    return HTMLResponse(report.manual_html("manual?format=pdf", font_base="static/fonts/"))


@app.get("/report/coord")
def report_coord(request: Request, lat: float = Query(..., description="위도 (WGS84)"), lon: float = Query(..., description="경도 (WGS84)"),
                 format: str = "pdf"):
    """입력 위치(위경도) → 그 좌표가 들어 있는 필지 = 선택 위치 → 분석."""
    return run("/report/coord", format, lat=lat, lon=lon, request=request)


@app.get("/report/address")
def report_address(request: Request, q: str = Query(..., min_length=2, description="도로명·지번 주소, 건물 이름, 또는 '위도, 경도'"),
                   format: str = "pdf", input_lat: float | None = None, input_lon: float | None = None):
    """주소 → 그 주소의 건물(또는 지번 필지) = 선택 위치 → 분석. input_lat/input_lon: 지도에서 위경도로 찾은 뒤 주소를 고른 경우 보고서에 한 줄로."""
    return run("/report/address", format, q=q, request=request, input_lat=input_lat, input_lon=input_lon)


# ---------- 지도 화면이 쓰는 JSON  ----------
def _parcel_addr(lat, lon):
    i = geo.parcel_at(lat, lon)
    return geo.parcel_info(i)["address"] if i is not None else ""


def _juso_row(r, d=None):
    out = {"road_address": geo._road_text(r), "jibun_address": _parcel_addr(r.lat, r.lon),
           "building": r.bldg_name if isinstance(r.bldg_name, str) else "", "lat": float(r.lat), "lon": float(r.lon)}
    if d is not None:
        out["distance_m"] = round(float(d))
    return out


@app.get("/api/geocode")
def api_geocode(q: str = Query(..., min_length=2)):
    try:
        p = geo.geocode(q)
        finite(p["lat"], p["lon"])
    except geo.InputError as e:
        raise HTTPException(400, str(e))
    rv = geo.reverse_geocode(p["lat"], p["lon"])
    building = ""
    m = re.search(r"\((.+)\)$", p.get("matched") or "")
    if m:
        building = m.group(1)
    return {"road_address": p.get("matched") if not p.get("is_coord") and "건물·장소 이름" not in (p.get("matched") or "") else rv["matched"],
            "jibun_address": _parcel_addr(p["lat"], p["lon"]), "building": building, "lat": p["lat"], "lon": p["lon"],
            "method": p["method"], "in_hwaseong": geo.in_hwaseong(p["lat"], p["lon"])}


@app.get("/api/reverse")
def api_reverse(lat: float = Query(...), lon: float = Query(...)):
    try:
        finite(lat, lon)
    except geo.InputError as e:
        raise HTTPException(400, str(e))
    d, k = geo._JTREE.query(geo.to_xy([lon], [lat])[0])
    r = geo.JUSO.iloc[int(k)]
    out = _juso_row(r, d)
    if d > 500:              # 화성시 건물에서 먼 좌표에 엉뚱한 화성 주소를 붙이지 않는다
        out.update(road_address="", building="")
    out.update(building_lat=out["lat"], building_lon=out["lon"], lat=lat, lon=lon, jibun_address=_parcel_addr(lat, lon),
               in_hwaseong=geo.in_hwaseong(lat, lon), method="가장 가까운 도로명주소 출입구 (지번은 입력 좌표의 필지)")
    return out


@app.get("/api/nearby")
def api_nearby(lat: float = Query(...), lon: float = Query(...),
               radius_m: float = Query(300, gt=0, le=2000), limit: int = Query(80, ge=1, le=300)):
    """좌표 주변 도로명주소 건물(출입구) — 가까운 순. 반경 안에 없어도 가장 가까운 1곳은 항상 준다."""
    try:
        finite(lat, lon)
    except geo.InputError as e:
        raise HTTPException(400, str(e))
    d, k = geo._JTREE.query(geo.to_xy([lon], [lat])[0], k=min(limit, len(geo.JUSO)))
    d, k = np.atleast_1d(d), np.atleast_1d(k)
    pick = [(dd, kk) for dd, kk in zip(d, k) if dd <= radius_m] or [(d[0], k[0])]
    return {"lat": lat, "lon": lon, "in_hwaseong": geo.in_hwaseong(lat, lon),
            "buildings": [_juso_row(geo.JUSO.iloc[int(kk)], dd) for dd, kk in pick]}


_SEARCH = (geo.JUSO.road + geo.JUSO.bldg_main.astype(str) + "-" + geo.JUSO.bldg_sub.astype(str) + "|" + geo.JUSO.emd + "|"
           + geo.JUSO.bldg_name.fillna("")).str.replace(" ", "")


@app.get("/api/suggest")
def api_suggest(q: str = Query(..., min_length=1), limit: int = Query(8, ge=1, le=20)):
    """주소 자동완성: 공백을 무시하고 도로명+번호·읍면동·건물명에 입력이 들어 있는 주소 (+ 장소 이름)."""
    key = re.sub(r"\s", "", q)
    if len(key) < 2:
        return []
    key = re.sub(r"(\d+)$", r"\1-", key) if re.search(r"(로|길)\d+$", key) else key   # '효행로269' → '효행로269-' (부번 0과 구분)
    hit = geo.JUSO[_SEARCH.str.contains(key, regex=False)].head(limit)
    out = [{"road_address": geo._road_text(r), "jibun_address": "", "building": r.bldg_name if isinstance(r.bldg_name, str) else "",
            "lat": float(r.lat), "lon": float(r.lon)} for r in hit.itertuples()]
    if len(out) < limit:
        pl = geo.PLACES[geo.PLACES.key.str.contains(re.sub(r"\s", "", q), regex=False)]
        pl = pl.assign(L=pl.key.str.len()).sort_values("L").head(limit - len(out))
        out += [{"road_address": r["name"], "jibun_address": f"{r.src} (이름으로 찾기)", "building": "", "lat": float(r.lat), "lon": float(r.lon)}
                for _, r in pl.iterrows()]
    return out


@app.get("/api/stores")
def api_stores():
    m = core.MCD
    lo, la = [], []
    for o, _ in geo._CITY:
        v = o.vertices
        lo += [v[:, 0].min(), v[:, 0].max()]
        la += [v[:, 1].min(), v[:, 1].max()]
    return {"brand": "맥도날드", "industry_name": "패스트푸드",
            "stores": [{"store": r["name"], "road_address": r["도로명주소"], "is_dt": bool(r.is_dt), "in_hwaseong": bool(r.in_hwaseong),
                        "lat": float(r.lat), "lon": float(r.lon)} for _, r in m.iterrows()],
            "bounds": {"lat_min": min(la), "lat_max": max(la), "lon_min": min(lo), "lon_max": max(lo)}}


@app.get("/api/competitors")
def api_competitors():
    """버거 경쟁 브랜드 점포 (상가정보 2026-09, 분석 범위 안)."""
    b = core._BG
    return [{"brand": r.brand, "name": f"{r['상호명']} {r['지점명'] or ''}".strip(), "lat": float(r.lat), "lon": float(r.lon)} for _, r in b.iterrows()]


@app.get("/api/boundary")
def api_boundary():
    """화성시 경계 GeoJSON — 분석 범위 검사(SGIS 읍면동 2025-06-30)와 지도의 바깥 회색 처리에 쓰는 같은 파일."""
    return FileResponse(HERE / "data" / "hwaseong_boundary.geojson", media_type="application/geo+json")


# ---------- 대시보드가 쓰는 JSON ----------
@app.get("/api/analyze")
def api_analyze(q: str | None = None, lat: float | None = None, lon: float | None = None):
    return run("/api/analyze", "json", q, lat, lon)


@app.get("/api/status")
def api_status():
    v = report.D / "validation.json"
    vj = __import__("json").loads(v.read_text(encoding="utf-8")) if v.exists() else None
    return clean({
        "team": core.CFG.get("team"), "version": core.CFG["version"], "uptime_min": round((time.time() - STARTED) / 60, 1),
        "requests": dict(COUNT), "reference_n": int(len(core.REF)), "grade_reference_n": int(len(core.COMM)) if core.COMM is not None else None, "parcels": int(len(geo.PARCELS)), "juso": int(len(geo.JUSO)),
        "places": int(len(geo.PLACES)), "mcdonalds": int(len(core.MCD)),
        "ahp_cr": {"trade": core.W["trade"]["CR"], "site": core.W["site"]["CR"]}, "grades": core.CFG["grades"],
        "weights": {p: core.W[p]["weights"] for p in ["trade", "site", "top"]},
        "indicators": {k: {"name": i["name"], "as_of": i["as_of"]} for k, i in core.IND.items()},
        "validation": None if not vj else {
            "v1_mcd_auc": vj["v1"]["mcd"]["auc_total"], "v1_franchise_auc": vj["v1"]["franchise"]["auc_total"],
            "v1b_franchise_auc": vj["v1b"]["franchise"]["auc_total"], "v2_auc": vj["v2"]["auc_trade"],
            "v3_auc": vj["v3"]["all_restaurants"]["auc_survive_total"], "v5_spearman_min": vj["v5"]["weights_pm20"]["spearman_min"],
            "mcd_mean_pct": vj["v1"]["mcd"]["mean_pct"]},
        "cannibal": {"caution": core.CAL["caution"], "warning": core.CAL["warning"], "calib_n": core.CAL["n"]},
    })


@app.get("/api/history")
def api_history(n: int = Query(100, ge=1, le=300)):
    """최근 요청 — 다른 사용자가 넣은 주소·좌표 원문은 내보내지 않고 행정동·등급만."""
    return [{"time": r["time"], "route": r["route"], "input": r.get("dong") or "-", "ms": r["ms"], "score": r.get("score"),
             "level": r.get("level"), "opinion": r.get("opinion"), "error": "입력 오류 (400)" if r.get("error") else None}
            for r in list(HISTORY)[:n]]


# ---------- 링크 뒤에 바로 주소·좌표 (반드시 맨 마지막 경로) ----------
@app.get("/{q:path}")
def report_by_path(q: str, request: Request, format: str = "pdf"):
    last = q.rstrip("/").rsplit("/", 1)[-1]
    if (q in ("favicon.ico", "robots.txt") or q.startswith(("api/", "report/", "static/", "."))
            or re.search(r"\.(php|env|ico|txt|xml|js|css|map|png|jpe?g|gif|svg|html?|asp|aspx|json|ya?ml|git)$", last, re.I)):
        raise HTTPException(404, "없는 주소입니다.")      # 봇이 두드리는 파일 경로는 주소 변환·기록 없이 404
    wants_html = "text/html" in request.headers.get("accept", "") and format != "json"
    return run("/<경로>", format, q=q.replace("+", " "), html_error=wants_html, request=request)
