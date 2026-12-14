"""입지 보고서·매뉴얼 — A4 HTML 하나로 만들고, PDF 는 같은 HTML 을 WeasyPrint 로 변환한다 (화면 = PDF 내용).

  site_html(res, ...)  입지 보고서     manual_html(...)  매뉴얼     html_to_pdf(html)
지도·분포 그림은 서버에서 matplotlib 로 SVG 를 그려 넣는다 (인터넷·지도 타일 없이 동작).
지도 화면(static/index.html)은 보고서 HTML 의 data-score · data-nearest-store · data-nearest-km · data-formula ·
data-level · data-opinion · data-percentile 속성을 읽어 점수 카드를 채운다.
"""
import io
import json
import logging
import re
import threading
from datetime import datetime
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.patches import Circle  # noqa: E402

import core  # noqa: E402
import geo  # noqa: E402

D = Path(__file__).parent / "data"
KST = ZoneInfo("Asia/Seoul")
FONTS = Path(__file__).parent / "static" / "fonts"
for _w in ["Regular", "Medium", "Bold"]:        # Pretendard (SIL OFL) — 그림 글자도 화면·PDF 와 같은 글꼴
    font_manager.fontManager.addfont(str(FONTS / f"Pretendard-{_w}.otf"))
plt.rcParams.update({"font.family": "Pretendard", "axes.unicode_minus": False, "svg.fonttype": "path"})
logging.getLogger("fontTools").setLevel(logging.ERROR)
logging.getLogger("weasyprint").setLevel(logging.ERROR)

RED, INK, MUTED = "#C8102E", "#1b1a18", "#77726a"
LEVEL_COLOR = {"A": "#2f7a4d", "B": "#3a6aa3", "C": "#a06c12", "D": "#ab4239", "X": "#6b6760", "-": "#6b6760"}
FONT = '"Pretendard", "Apple SD Gothic Neo", "Noto Sans KR", "Malgun Gothic", sans-serif'

CSS = """
%(fontface)s
@page { size: A4; margin: 16mm 16mm 18mm;
        @bottom-left { content: "%(foot)s"; font-size: 7.5pt; color: #8a857d; }
        @bottom-right { content: counter(page) " / " counter(pages); font-size: 7.5pt; color: #8a857d; } }
:root { --paper: #f4f3ef; --sheet: #ffffff; --raised: #f3f2ee; --line: rgba(27,26,24,.11); --line2: rgba(27,26,24,.06);
        --ink: #1b1a18; --ink2: #55514b; --muted: #77726a; --accent: #c8102e; --accent-ink: #a50e25;
        --gA: #2f7a4d; --gB: #3a6aa3; --gC: #a06c12; --gD: #ab4239; --gX: #6b6760; }
* { box-sizing: border-box; }
html { background: var(--paper); }
body { margin: 0; font-family: %(font)s; font-size: 9.5pt; line-height: 1.6; color: var(--ink); word-break: keep-all; overflow-wrap: anywhere;
       font-variant-numeric: tabular-nums; }
.sheet { width: 210mm; min-height: 297mm; margin: 16px auto 48px; background: var(--sheet); padding: 16mm 16mm 18mm;
         box-shadow: 0 1px 2px rgba(0,0,0,.05), 0 8px 24px rgba(0,0,0,.06); }
.toolbar { position: sticky; top: 0; z-index: 5; display: flex; gap: 8px; justify-content: center; align-items: center; padding: 12px;
           background: rgba(244,243,239,.94); border-bottom: 1px solid var(--line2); font-size: 13px; }
.toolbar a, .toolbar button { font: inherit; height: 32px; padding: 0 16px; display: inline-flex; align-items: center; border-radius: 8px;
           border: 1px solid var(--line); background: var(--sheet); color: var(--ink); text-decoration: none; cursor: pointer;
           transition: background-color .15s cubic-bezier(.22,1,.36,1); }
.toolbar a:hover, .toolbar button:hover { background: var(--raised); }
.toolbar a.primary { background: var(--ink); border-color: var(--ink); color: #fff; font-weight: 500; }
.toolbar a.primary:hover { background: #33312d; }
.toolbar .hint { color: var(--muted); font-size: 12px; }
@media print { html { background: #fff; } .toolbar { display: none; } .sheet { width: auto; min-height: 0; margin: 0; padding: 0; box-shadow: none; } }
@media screen and (max-width: 820px) { .sheet { width: auto; min-height: 0; margin: 8px; padding: 20px 16px; } }

header.doc-head { padding-bottom: 12px; margin-bottom: 16px; border-bottom: 1px solid var(--ink); }
.doctype { font-size: 8.5pt; color: var(--muted); }
h1 { font-size: 19pt; font-weight: 700; margin: 2px 0 6px; line-height: 1.3; letter-spacing: -0.01em; text-wrap: balance; }
.meta { font-size: 8.3pt; color: var(--muted); display: flex; flex-wrap: wrap; gap: 4px 16px; }
h2 { font-size: 11.5pt; font-weight: 700; margin: 22px 0 8px; padding-top: 10px; border-top: 1px solid var(--line); line-height: 1.35;
     break-after: avoid; page-break-after: avoid; display: flex; gap: 8px; align-items: baseline; }
h2 .no { font-weight: 500; color: var(--muted); font-size: 9.5pt; min-width: 14px; }
h3 { font-size: 10pt; font-weight: 700; margin: 12px 0 4px; break-after: avoid; }
p { margin: 4px 0 8px; }
table { width: 100%%; border-collapse: collapse; margin: 4px 0 12px; font-size: 8.8pt; }
tr { break-inside: avoid; }
th, td { border-bottom: 1px solid var(--line2); padding: 4px 8px; text-align: left; vertical-align: top; }
thead th { font-weight: 500; color: var(--muted); font-size: 8.3pt; border-bottom: 1px solid var(--line); padding-top: 0; }
table.kv th { width: 24%%; font-weight: 400; color: var(--muted); }
td.num, th.num { text-align: right; white-space: nowrap; }
code, .mono { font-family: "DejaVu Sans Mono", ui-monospace, Menlo, Consolas, monospace; font-size: 8.2pt; }
code { background: var(--raised); padding: 0 4px; border-radius: 4px; }
.formula { font-family: "DejaVu Sans Mono", ui-monospace, Menlo, monospace; background: var(--raised); border-radius: 8px; padding: 8px 12px;
           font-size: 8.4pt; line-height: 1.7; margin: 4px 0 8px; color: var(--ink2); }

.verdict { display: grid; grid-template-columns: 56px 1fr 52mm; gap: 16px; align-items: center; padding: 16px 0 12px; break-inside: avoid; }
.grade { width: 56px; height: 56px; border-radius: 12px; color: #fff; font-size: 26pt; font-weight: 500; display: flex; align-items: center; justify-content: center; }
.v-title { font-size: 14pt; font-weight: 700; line-height: 1.35; }
.v-sub { color: var(--ink2); font-size: 9pt; }
.figure { text-align: right; }
.figure .num { font-size: 26pt; font-weight: 500; line-height: 1; }
.figure .of { font-size: 9pt; color: var(--muted); }
.figure .cap { font-size: 8.3pt; color: var(--muted); margin-top: 4px; }

/* 백분위 눈금자 — 등급 경계(40·70·90) 위에 선택 위치. 지도 화면·콘솔·보고서가 같은 모양 */
.ruler { position: relative; margin: 6px 0 2px; padding-top: 18px; }
.r-track { position: relative; height: 8px; border-radius: 4px; overflow: visible; display: flex; }
.r-zone { position: relative; height: 8px; background: #ebe9e4; border-right: 2px solid #fff; }
.r-zone:last-child { border-right: 0; }
.r-zone.z1 { background: #e3e0da; } .r-zone.z2 { background: #d8d4cd; } .r-zone.z3 { background: #c9c4bb; }
.r-zone.on { background: #55514b; } .r-zone.on span { color: var(--ink); font-weight: 500; }
.r-zone span { position: absolute; top: 12px; left: 0; right: 0; text-align: center; font-size: 7.5pt; color: var(--muted); }
.r-mark { position: absolute; top: 0; width: 0; }
.r-mark i { position: absolute; left: -1px; top: 12px; width: 2px; height: 14px; background: var(--ink); }
.r-mark em { position: absolute; top: 0; right: -8px; font-style: normal; font-size: 7.5pt; color: var(--ink); white-space: nowrap; }
.r-mark.left em { right: auto; left: -8px; }
.r-scale { position: relative; height: 14px; margin-top: 15px; font-size: 7pt; color: #a29d94; }
.r-scale span { position: absolute; transform: translateX(-50%%); white-space: nowrap; }
.r-scale span:last-child { transform: translateX(-100%%); }

.adjust { border-left: 2px solid var(--gC); padding: 4px 12px; margin: 6px 0; font-size: 8.8pt; color: var(--ink2); break-inside: avoid; }
.adjust b { font-weight: 500; color: var(--ink); margin-right: 6px; }
.howto { border: 1px solid var(--line); border-radius: 8px; padding: 8px 12px; margin: 10px 0 4px; font-size: 8.5pt; color: var(--ink2); break-inside: avoid; }
.howto b { display: block; font-weight: 500; color: var(--ink); margin-bottom: 2px; }
.howto span { display: block; }
.muted { color: var(--muted); } .small { font-size: 8.3pt; }
.part { color: var(--muted); font-size: 8pt; display: inline-block; min-width: 24px; }
.bar { height: 6px; background: #ebe9e4; border-radius: 3px; overflow: hidden; margin: 6px 0 0; min-width: 60px; }
.bar span { display: block; height: 100%%; background: #8d877d; }
figure { margin: 8px 0 8px; break-inside: avoid; }
figure svg { width: 100%%; height: auto; }
figcaption { font-size: 8pt; color: var(--muted); }
ul { margin: 4px 0 8px; padding-left: 16px; } li { margin: 2px 0; }
ul.mk { list-style: none; padding-left: 0; }
ul.mk li { padding-left: 16px; text-indent: -16px; }
.mk-p { color: var(--gA); font-weight: 500; } .mk-m { color: var(--gD); font-weight: 500; } .mk-c { color: var(--muted); }
tr.sel-row th, tr.sel-row td { background: var(--raised); }
tr.sel-row td b { font-weight: 700; }
.two { display: flex; gap: 24px; } .two > div { flex: 1; min-width: 0; }
footer.doc-foot { margin-top: 20px; padding-top: 8px; border-top: 1px solid var(--line); font-size: 7.8pt; color: var(--muted); }
.label-note { font-size: 8pt; color: var(--muted); }
"""


def _fontface(base):
    return "".join(f'@font-face {{ font-family: "Pretendard"; font-weight: {w}; src: url("{base}Pretendard-{n}.woff2") format("woff2"); }}\n'
                   for w, n in [(400, "Regular"), (500, "Medium"), (700, "Bold")])


def _page(title, body, links, foot, font_base="static/fonts/"):
    tb = "".join(f'<a href="{escape(h)}" class="{c}"{a}>{escape(t)}</a>' for t, h, c, a in links)
    css = CSS % {"font": FONT, "foot": foot.replace('"', "'"), "fontface": _fontface(font_base)}
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title><style>{css}</style></head>
<body>
<div class="toolbar">{tb}<button type="button" onclick="window.print()">인쇄</button><span class="hint">A4 규격 · PDF 와 같은 내용</span></div>
<main class="sheet">{body}</main>
</body></html>"""


_PDF_FONT = re.compile(r'url\("[^"]*static/fonts/Pretendard-(\w+)\.woff2"\) format\("woff2"\)')


def html_to_pdf(html, full_fonts=False):
    """HTML → PDF. 글꼴은 static/fonts/pdf/ 의 미리 줄인 Pretendard(KS X 1001 한글 2,350자 + 라틴·기호, scripts/08_pdf_fonts.py 로 만듦)를 쓴다.
    이 서버에는 빠른 글꼴 줄이기(HarfBuzz-subset)가 없어 WeasyPrint 가 요청마다 fontTools 로 1.5MB 글꼴을 줄이느라
    보고서 하나에 17초가 걸렸다 → 미리 4,185자로 줄여 둔 글꼴을 쓰면 같은 작업이 2초. 목록에 없는 드문 글자는 시스템 글꼴로 대체."""
    from weasyprint import HTML          # 처음 한 번은 준비로 1~2초
    html = _PDF_FONT.sub(lambda m: f'url("static/fonts/pdf/Pretendard-{m.group(1)}.otf") format("opentype")', html)
    return HTML(string=html, base_url=str(Path(__file__).parent) + "/").write_pdf(full_fonts=full_fonts)


def ruler(pct, compact=False):
    """백분위 눈금자: 등급 경계(config grades) 위에 선택 위치. pct 가 None 이면 눈금만."""
    cuts = sorted(g["min_pct"] for g in core.CFG["grades"])            # [0, 40, 70, 90]
    levels = [g["level"] for g in sorted(core.CFG["grades"], key=lambda g: g["min_pct"])]
    edges = cuts + [100]
    zones = ""
    for i, lv in enumerate(levels):
        on = pct is not None and edges[i] <= pct < edges[i + 1] or (pct == 100 and i == len(levels) - 1)
        style = f"width:{edges[i + 1] - edges[i]}%"
        zones += f'<div class="r-zone z{i}{" on" if on else ""}" style="{style}"><span>{lv}</span></div>'
    mark = ""
    if pct is not None:
        side = " left" if pct < 50 else ""          # 라벨이 눈금자 밖으로 나가지 않게 가운데 쪽으로
        mark = f'<div class="r-mark{side}" style="left:{pct:.1f}%"><em>상위 {100 - pct:.1f}%</em><i></i></div>'
    scale = "".join(f'<span style="left:{c}%">{c}</span>' for c in edges if c not in (0,)) if not compact else ""
    return (f'<div class="ruler" role="img" aria-label="화성시 출점 가능 필지 중 백분위 {"" if pct is None else f"{pct:.1f}"}">'
            f'<div class="r-track">{zones}</div>{mark}</div>'
            + (f'<div class="r-scale"><span style="left:0;transform:none">0</span>{scale}</div>' if not compact else ""))


def now_kst():
    return datetime.now(KST).strftime("%Y-%m-%d %H:%M")


def e(s):
    return escape("" if s is None else str(s))


def f(v, unit="", nd=0):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "정보 없음"
    if isinstance(v, str):
        return v
    return f"{v:,.{nd}f}{unit}"


def table(head, rows, num=(), cols=None):
    """head: 열 이름, rows: 셀 목록(이미 escape 된 HTML), num: 오른쪽 정렬할 열 번호, cols: 열 너비(%) 목록."""
    c = lambda i: ' class="num"' if i in num else ""
    th = "".join(f"<th{c(i)}>{h}</th>" for i, h in enumerate(head))
    tr = "".join("<tr>" + "".join(f"<td{c(i)}>{x}</td>" for i, x in enumerate(r)) + "</tr>" for r in rows)
    cg = ("<colgroup>" + "".join(f'<col style="width:{w}%">' for w in cols) + "</colgroup>") if cols else ""
    fixed = ' style="table-layout:fixed"' if cols else ""
    return f"<table{fixed}>{cg}<thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>"


def kv(rows, sel_first=False):
    tr = "".join(f'<tr{" class=sel-row" if sel_first and i == 0 else ""}><th>{k}</th><td>{v}</td></tr>' for i, (k, v) in enumerate(rows))
    return f'<table class="kv"><tbody>{tr}</tbody></table>'


def svg_of(fig):
    buf = io.StringIO()
    fig.savefig(buf, format="svg", bbox_inches="tight")
    plt.close(fig)
    s = buf.getvalue()
    return s[s.index("<svg"):]


# ---------- 그림 ----------
def _quiet(ax):
    for sp in ["top", "right"]:
        ax.spines[sp].set_visible(False)
    for sp in ["left", "bottom"]:
        ax.spines[sp].set_color("#cfcbc4")
    ax.tick_params(labelsize=7, colors=MUTED, length=2)


_PLT_LOCK = threading.Lock()     # pyplot 은 스레드 안전하지 않음 → 동시 요청이 그림을 섞지 않게 한 번에 하나씩


def map_svg(res):
    with _PLT_LOCK:
        return _map_svg(res)


POP_CLASSES = [1, 50, 200, 500]                                  # 100m 격자 인구 구간 (화성 격자 중앙값 13명, 90% 351명)
POP_COLORS = ["#ece6db", "#d2c4ab", "#ab9675", "#7a6646"]        # 한 색상(모래색) 밝음→어둠, 표식(빨강·파랑)이 묻히지 않게


def _map_svg(res):
    """왼쪽: 선택 위치 중심 ±3.6km 지도(2024 격자 인구 4구간·큰길·1·3km·기존 맥도날드·버거 경쟁점), 오른쪽: 범례 + 등급 구간별 점수 분포."""
    from matplotlib import patheffects as pe
    from matplotlib.colors import BoundaryNorm, ListedColormap
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    halo = [pe.withStroke(linewidth=2.2, foreground="white")]
    fig = plt.figure(figsize=(7.6, 4.4))
    ax = fig.add_axes((0.0, 0.07, 0.58, 0.87))
    lon0, lat0, R = res["lon"], res["lat"], 3600
    tox = lambda lo, la: ((np.asarray(lo) - lon0) * geo.KX, (np.asarray(la) - lat0) * geo.KY)
    gx, gy = tox(core.GRID.lon, core.GRID.lat)
    m = (np.abs(gx) < R) & (np.abs(gy) < R)
    H, *_ = np.histogram2d(gx[m], gy[m], bins=72, range=[[-R, R], [-R, R]], weights=core._POP[m])   # 100m 칸
    ax.set_facecolor("white")
    ax.imshow(np.ma.masked_where(H.T < 1, H.T), origin="lower", extent=[-R / 1000, R / 1000, -R / 1000, R / 1000],
              cmap=ListedColormap(POP_COLORS), norm=BoundaryNorm(POP_CLASSES + [1e9], len(POP_COLORS)), interpolation="nearest")
    rx, ry = tox(core._R["lon"], core._R["lat"])
    k = (np.abs(rx) < R) & (np.abs(ry) < R)
    ax.scatter(rx[k] / 1000, ry[k] / 1000, s=0.5, c="#55514b", lw=0, alpha=0.6, rasterized=True)
    for r in (1, 3):
        ax.add_patch(Circle((0, 0), r, fill=False, ls=(0, (4, 3)), lw=0.9, ec=INK))
        ax.text(0, r + 0.08, f"{r}km", fontsize=7, color=INK, ha="center", va="bottom", path_effects=halo)
    bx, by = tox(core._BG.lon, core._BG.lat)
    k = (np.abs(bx) < R) & (np.abs(by) < R)
    ax.scatter(bx[k] / 1000, by[k] / 1000, s=26, marker="^", c="#2f5f9e", ec="white", lw=0.6, zorder=5)
    mx, my = tox(core.MCD.lon, core.MCD.lat)
    k = (np.abs(mx) < R) & (np.abs(my) < R)
    ax.scatter(mx[k] / 1000, my[k] / 1000, s=60, marker="s", c=RED, ec="white", lw=1, zorder=6)
    for x, y, n in zip(mx[k], my[k], core.MCD.name[k]):
        if np.hypot(x, y) < 300:   # 선택 위치와 겹치는 매장 이름은 선택 위치 표식에 가려지므로 아래쪽에
            ax.annotate(n + " (이 자리)", (x / 1000, y / 1000), fontsize=6.5, xytext=(0, -12), textcoords="offset points", ha="center", va="top",
                        color=INK, path_effects=halo, zorder=9)
        else:
            ax.annotate(n, (x / 1000, y / 1000), fontsize=6.5, xytext=(6, 4), textcoords="offset points", color=INK, path_effects=halo, zorder=9)
    ip = res.get("input_point")
    if ip:
        ix, iy = tox(ip["lon"], ip["lat"])
        ax.plot([ix / 1000, 0], [iy / 1000, 0], color="#2f5f9e", lw=1, zorder=7)
        ax.scatter([ix / 1000], [iy / 1000], s=34, facecolor="white", edgecolor="#2f5f9e", lw=1.4, zorder=8)
    ax.scatter([0], [0], s=150, facecolor="white", edgecolor=INK, lw=2, zorder=8)
    ax.scatter([0], [0], s=18, c=INK, zorder=9)
    ax.set_xlim(-R / 1000, R / 1000)
    ax.set_ylim(-R / 1000, R / 1000)
    ax.set_aspect("equal")
    _quiet(ax)
    ax.set_xlabel("선택 위치에서 거리 (km) · 위쪽이 북", fontsize=7, color=MUTED)
    ax.set_title("주변 지도", fontsize=8.5, color=INK, loc="left", fontweight="bold")
    # 범례 (지도 밖)
    lg = fig.add_axes((0.62, 0.62, 0.37, 0.33))
    lg.axis("off")
    labels = [f"{a:,}~{b - 1:,}명" for a, b in zip(POP_CLASSES, POP_CLASSES[1:])] + [f"{POP_CLASSES[-1]:,}명 이상"]
    h1 = [Patch(fc=c, ec="none", label=t) for c, t in zip(POP_COLORS, labels)]
    h2 = [Line2D([], [], ls="", marker="o", ms=8, mfc="white", mec=INK, mew=2, label="선택 위치"),
          Line2D([], [], ls="", marker="s", ms=6.5, mfc=RED, mec="white", label="기존 맥도날드"),
          Line2D([], [], ls="", marker="^", ms=6, mfc="#2f5f9e", mec="white", label="버거 경쟁점"),
          Line2D([], [], ls="", marker="o", ms=2, mfc="#55514b", mec="none", label="큰길"),
          Line2D([], [], color=INK, ls=(0, (4, 3)), lw=0.9, label="반경 1·3km")]
    if ip:
        h2.insert(1, Line2D([], [], ls="", marker="o", ms=5.5, mfc="white", mec="#2f5f9e", mew=1.4, label="입력 위치"))
    l1 = lg.legend(handles=h1, title="2024 인구 (100m 칸)", loc="upper left", bbox_to_anchor=(0, 1), fontsize=6.5, title_fontsize=7,
                   frameon=False, alignment="left", handlelength=1.4)
    lg.add_artist(l1)
    lg.legend(handles=h2, loc="upper left", bbox_to_anchor=(0.52, 1), fontsize=6.5, frameon=False, handlelength=1.4)
    # 등급 구간별 점수 분포 (등급 기준: 영업 중 음식점 자리)
    ax2 = fig.add_axes((0.69, 0.08, 0.29, 0.47))
    gref = core.COMM if core.COMM is not None else core.REF
    tot = gref.total.dropna().to_numpy()
    lo = float(np.floor(np.percentile(tot, 1) / 5) * 5)
    cuts = [(g, float(np.percentile(tot, g["min_pct"])) if g["min_pct"] > 0 else lo) for g in core.CFG["grades"]]
    top = 100.0
    for g, c in cuts:                  # 위 등급부터: 구간 [c, top)
        ax2.axhspan(c, top, color=LEVEL_COLOR.get(g["level"], "#6b6760"), alpha=0.13, lw=0)
        ax2.text(1.02, (c + top) / 2, f"{g['level']}" + (f"  ≥ {c:.1f}" if g["min_pct"] > 0 else ""), transform=ax2.get_yaxis_transform(),
                 fontsize=6.5, color=INK, va="center", ha="left", fontweight="bold" if g["level"] == res.get("level") else "normal")
        top = c
    ax2.hist(tot[tot >= lo], bins=np.arange(lo, 100.5, 1.5), color="#bdb6aa", orientation="horizontal")
    vj = D / "validation.json"
    mcd = [x["score"] for x in json.loads(vj.read_text(encoding="utf-8"))["v1"]["mcd_detail"]] if vj.exists() else []
    xmax = ax2.get_xlim()[1]
    for sc in mcd:                     # 화성 맥도날드: 왼쪽 가장자리 눈금
        ax2.plot([-xmax * 0.06, 0], [sc, sc], color=RED, lw=1.4, clip_on=False)
    ax2.set_xlim(-xmax * 0.06, xmax)
    if res["score"] is not None:
        ax2.axhline(res["score"], color=INK, lw=1.8)
        ax2.text(xmax * 0.97, res["score"] + 0.8, f"선택 위치 {res['score']:.1f}", fontsize=7, color=INK, ha="right", va="bottom", path_effects=halo)
    ax2.set_ylim(lo, 100)
    _quiet(ax2)
    ax2.set_xticks([])
    ax2.spines["bottom"].set_visible(False)
    ax2.set_ylabel("종합 점수", fontsize=7, color=MUTED)
    ax2.set_title(f"등급 기준: 영업 중 음식점 자리 {len(tot):,}곳의 점수\n빨간 눈금 = 화성 맥도날드 {len(mcd)}곳", fontsize=7, color=INK, loc="left")
    return svg_of(fig)


# ---------- 입지 보고서 ----------
def opinion_text(res):
    if res["level"] == "X":
        return f"이 필지는 0단계 법규 검사에서 맥도날드(제2종 근린생활시설 음식점)를 지을 수 없는 곳으로 판정되어 출점을 권하지 않습니다. 상권 점수 {f(res['trade_score'], nd=1)}점은 참고만 하십시오."
    if res["score"] is None or res["level"] == "-":
        return "평가할 필지(토지특성 정보)가 없어 종합 판단을 보류합니다. 수면·간척지이거나 토지특성 정보가 비어 있는 필지입니다. 토지이음에서 용도지역·면적을 확인한 뒤 주변 필지 주소로 다시 평가하십시오."
    pct, trade, site = res["percentile"], res["trade_score"], res["site_score"]
    better = "상권" if trade >= site else "부지"
    s = (f"종합 점수 {res['score']:.1f}점으로 화성시에서 지금 영업 중인 음식점 자리 가운데 상위 {100 - pct:.1f}%입니다"
         + (f"(출점 가능 필지 전체로는 상위 {100 - res['percentile_city']:.1f}%). " if res.get("percentile_city") is not None else ". ")
         +
         f"상권 {trade:.1f}점, 부지 {site:.1f}점으로 {better} 쪽이 더 강합니다. ")
    ind = [v for v in res["indicators"].values() if v["score"] is not None]
    raw = lambda v: v["raw"] if isinstance(v["raw"], str) else f"{v['raw']:,.0f}{v['unit']}"
    if ind:
        best = max(ind, key=lambda v: (v["score"], v["weight"]))
        worst = min(ind, key=lambda v: (v["score"], -v["weight"]))
        s += f"가장 강한 지표는 {best['name']}({raw(best)}, {best['score']:.0f}점)이고, 가장 약한 지표는 {worst['name']}({raw(worst)}, {worst['score']:.0f}점)입니다. "
    s += f"매장 형태는 '{res['store_form']}'으로 판단합니다. 따라서 의견은 '{res['opinion']}'입니다."
    vj = D / "validation.json"
    if vj.exists():
        vv = json.loads(vj.read_text(encoding="utf-8"))
        fr = vv["v1"]["franchise"]
        if "grade_share_A" in fr:
            s += (f" (참고: 같은 기준으로 화성시 버거 프랜차이즈 기존 매장 {vv['v1']['n_franchise']}곳은 {fr['grade_share_A']:.0%}가 A 구간, "
                  f"{fr['grade_share_AB']:.0%}가 A·B 구간에 있습니다.)")
    return s


def field_checks(res):
    out = ["도로에서 매장 간판·건물이 보이는 거리(가시성)와 진입 방향 — 중앙분리대가 있으면 반대 차로 고객은 들어올 수 없음"]
    pi = res["parcel"] or {}
    if res["knockout"]["dt_possible"]:
        out.append("DT 차량 대기열(최소 8~10대) 공간과 진입·진출 동선, 변속차로 설치 가능 여부 (「도로와 다른 시설의 연결에 관한 규칙」)")
    if any("계획관리" in c["item"] for c in res["knockout"]["checks"]):
        out.append("계획관리지역: 상수원·하천·농업용저수지 집수구역 해당 여부 (해당하면 음식점 불가)")
    if pi.get("in_industrial"):
        out.append("산업단지 안 필지: 산업단지 관리기본계획상 근린생활시설 허용 구역인지")
    if res["context"]["cannibal"]["overlap"] >= res["context"]["cannibal"]["caution"]:
        out.append("기존 맥도날드 매출 이전(자기잠식) — 가까운 매장의 피크 시간 대기 수준으로 추가 수요 여부 판단")
    out.append("임대·매입 조건, 지구단위계획(건축 제한) — 토지이음(eum.go.kr)에서 행위제한 확인")
    return out


def site_html(res, pdf_href="", for_pdf=False, font_base="static/fonts/"):
    pi, ctx, ko = res["parcel"], res["context"], res["knockout"]
    lv, pct = res["level"], res["percentile"]
    if lv == "-":
        pct = None          # 판정 보류(토지특성 없음·수면)면 점수·백분위를 내세우지 않음
    near = ctx["nearest_mcdonalds"][0]
    sel_name = (pi or {}).get("address") or res.get("address") or "선택 위치"
    wt = res["weights"]["top"]
    ip = res.get("input_point")
    input_txt = (f'<span class="mono">{ip["lat"]:.6f}, {ip["lon"]:.6f}</span> (위경도) → {e(ip["how"])}, {ip["distance_m"]:,} m'
                 if ip else e(res.get("input") or ""))
    loc = [("선택 위치 · 보고서 대상", f"<b>{e(sel_name)}</b>" + (f" <span class='muted'>(PNU {e(pi['pnu'])})</span>" if pi else "")),
           ("도로명주소", e(res.get("address") or "")),
           ("위경도 (WGS84)", f'<span class="mono">{res["lat"]:.6f}, {res["lon"]:.6f}</span>'),
           ("입력", input_txt),
           ("위치 확인 방법", e(res["location_method"])),
           ("평가 필지 선택", e(res["parcel_method"])),
           ("행정구역", f"화성시 {e(res['gu'])} {e(res['dong'])} <span class='muted'>({e(res['dong_method'])})</span>")]
    if pi:
        loc += [("지목 · 이용상황", f"{e(pi['jimok'] or '정보 없음')} · {e(pi['landuse'] or '정보 없음')}"),
                ("용도지역", e(" / ".join(z for z in [pi["zone1"], pi["zone2"]] if z and z != "지정되지않음") or "정보 없음")),
                ("대지 면적", f"{f(pi['area_m2'], '㎡')} ({f(pi['area_m2'] / 3.3058 if pi['area_m2'] else None, '평')})"),
                ("공시지가 (2026)", f(pi["price_won_m2"], "원/㎡"))]
    ind_rows = []
    for part, lab in [("trade", "상권"), ("site", "부지")]:
        avail = sum(v["weight"] for v in res["indicators"].values() if v["part"] == part and v["score"] is not None)
        for k, v in res["indicators"].items():
            if v["part"] != part:
                continue
            raw = v["raw"] if isinstance(v["raw"], str) else f(v["raw"], v["unit"])
            contrib = wt[part] * v["weight"] * v["score"] / avail if v["score"] is not None and avail else None
            bar = f'<div class="bar"><span style="width:{v["score"]:.0f}%"></span></div>' if v["score"] is not None else '<span class="muted">결측</span>'
            ind_rows.append([f'<span class="part">{lab}</span>{e(v["name"])}', e(raw), bar, f(v["score"], nd=1),
                             f"{v['weight']:.3f}", f(contrib, nd=2), e(core.IND[k]["as_of"].split(" (")[0])])
    comp = lambda o: e(", ".join(f"{k} {v}" for k, v in o.items()) or "없음")
    tr, dg, cn = ctx["traffic_nearest"], ctx["dong"] or {}, ctx["cannibal"]
    ctx_rows = [("가장 가까운 맥도날드", e(", ".join(f"{m['name']} {m['distance_m']:,}m" for m in ctx["nearest_mcdonalds"]))),
                ("3km 안 맥도날드", f"{ctx['mcd_within_3km']}곳"),
                ("자기잠식 (Huff)", f"새 매장이 {core.CFG['cannibal']['radius_m'] // 1000}km 상권에서 끌어올 인구 약 {cn['captured_pop']:,.0f}명 중 "
                 f"<b>{cn['overlap']:.0%}</b>가 기존 맥도날드 {core.CFG['cannibal']['served_radius_m'] / 1000:g}km 핵심 상권 안 "
                 f"(주의 {cn['caution']:.0%} = 기존 매장 {cn['calib_n']}곳의 중앙값, 경고 {cn['warning']:.0%} = 90백분위)"
                 + (f" · 이 자리에서 영업 중인 {e(', '.join(x['name'] for x in cn['existing_here']))}은 계산에서 뺌" if cn["existing_here"] else "")),
                ("버거 경쟁점 1km", comp(ctx["competitors"]["1km"])), ("버거 경쟁점 3km", comp(ctx["competitors"]["3km"])),
                ("1km 세대 수 (2024)", f"{ctx['households_1km']:,}세대"),
                ("행정동 유동인구 (참고)", (f"{e(dg.get('name', ''))} 시간당 평균 {dg['flow']['per_hour_10_21']:,}명 (10~21시, 평일:주말 5:2) · "
                                         f"{dg['flow']['per_km2']:,}명/km² · 화성 {dg['flow']['of']}개 행정동 중 밀도 {dg['flow']['rank_density']}위 "
                                         f"<span class='muted'>(경기도 통신 기반 {e(dg['flow']['as_of'])}, 행정동 하나에 같은 값 → 점수 제외)</span>") if dg.get("flow") else "정보 없음"),
                ("행정동 10~39세 비율", f"{e(dg.get('name', ''))} {dg['age_10_39_share']:.1%} (주민등록 {e(dg['as_of'])})" if dg.get("age_10_39_share") else "정보 없음"),
                ("가장 가까운 교통량 측정 교차로", f"{e(tr['name'])} ({tr['distance_m']:,}m) — 하루 평균 {tr['vol_day']:,}대 (모든 접근로 합, {e(tr['period'])}, {tr['days']}일)"
                 + (" <span class='muted'>※ 1km 넘게 떨어져 이 자리 교통량으로 볼 수 없음</span>" if tr["distance_m"] > 1000 else ""))]
    calc = (f"상권 점수 = Σ(가중치 × 지표 점수) = {f(res['trade_score'], nd=2)}\n"
            f"부지 점수 = Σ(가중치 × 지표 점수) / Σ(쓴 가중치) = {f(res['site_score'], nd=2)}\n"
            + (f"종합 점수 = {wt['trade']} × {res['trade_score']:.2f} + {wt['site']} × {res['site_score']:.2f} = {res['score']:.2f}"
               f"\n등급 백분위 = 영업 중 음식점 자리 {len(core.COMM):,}곳의 종합 점수 대비 {pct:.1f}  ·  "
               f"출점 가능 필지 {len(core.REF):,}곳 대비 {res['percentile_city']:.1f} (참고)" if res["score"] is not None else "종합 점수: 산출 불가"))
    analog = ""
    if res["analogs"]:
        analog = "<h3>상권이 가장 닮은 기존 맥도날드 (상권 지표 6개 기준)</h3>" + table(
            ["매장", "지역", "형태", "상권 점수", "닮음 거리(작을수록 비슷)"],
            [[e(a["name"]), e(a["sgg"]), "DT" if a["is_dt"] else "인라인", f"{a['trade_score']:.1f}", f"{a['similarity_dist']:.1f}"] for a in res["analogs"]],
            num=(3, 4))
    score_txt = f"{res['score']:.1f}" if res["score"] is not None else "–"
    cuts_txt = ", ".join(f"상위 {100 - g['min_pct']}% {g['level']}" for g in core.CFG["grades"] if g["min_pct"] > 0)
    adjust_line = ""
    if pct is not None and lv in "ABCD" and core.grade(pct)["level"] != lv:
        adjust_line = (f'<div class="adjust"><b>등급 조정</b> 백분위로는 {core.grade(pct)["level"]}'
                       f' → 아래 사유로 {e(lv)}</div>')
    pct_txt = "" if pct is None else f"{pct:.1f}"
    body = f"""
<header class="doc-head">
  <div class="doctype">맥도날드 화성시 입지 보고서</div>
  <h1>{e(sel_name)}</h1>
  <div class="meta"><span>{e(res['gu'])} {e(res['dong'])}</span><span class="mono">{res["lat"]:.6f}, {res["lon"]:.6f}</span>
  <span>작성 {now_kst()}</span><span>모델 {e(core.CFG['version'])}</span><span>{e(core.CFG.get('team', ''))}</span></div>
</header>
<div class="verdict">
  <div class="grade" style="background:{LEVEL_COLOR.get(lv, '#6b6760')}" data-level="{e(lv)}">{e(lv)}</div>
  <div>
    <div class="v-title" data-opinion="{e(res['opinion'])}">{e(res['opinion'])}</div>
    <div class="v-sub">매장 형태 <span data-form="{e(res['store_form'])}">{e(res['store_form'])}</span></div>
    <div class="v-sub">상권 {f(res['trade_score'], nd=1)} · 부지 {f(res['site_score'], nd=1)} · 법규 검사 {e(ko['status'])}</div>
  </div>
  <div class="figure">
    <div><span class="of">상위 </span><span class="num" data-percentile="{pct_txt}">{'–' if pct is None else f'{100 - pct:.1f}'}</span><span class="of">%</span></div>
    <div class="cap" data-score="{score_txt}">{'종합 점수 산출 불가' if pct is None else f'영업 중 음식점 자리 {len(core.COMM):,}곳 중 · 종합 점수 {score_txt}'}</div>
    {'' if pct is None or res.get('percentile_city') is None else f'<div class="cap">화성 전역(출점 가능 필지 {len(core.REF):,}곳) 기준 상위 {100 - res["percentile_city"]:.1f}%</div>'}
  </div>
</div>
{ruler(pct)}
{adjust_line}
{''.join(f'<div class="adjust">{e(n)}</div>' for n in res['notes'])}
<div class="howto"><b>읽는 법</b>
<span>① 종합 점수(0~100) = 상권 지표 6개와 부지 지표 6개를 가중 평균한 값.</span>
<span>② 등급(A~D)은 이 점수가 화성시에서 지금 영업 중인 음식점 자리 가운데 몇 등인지({cuts_txt})로 정함.</span>
<span>③ 법규 탈락·매장 형태·기존 맥도날드와의 상권 겹침이 있으면 위 사유대로 등급을 낮춤. 매출 예측이 아닌 상대 비교입니다.</span>
<span>④ 백분위 두 개: 등급은 '이미 음식점이 영업 중인 자리' 대비(상가 거리끼리 비교), 화성 전역 백분위는 출점 가능한 모든 필지 대비(논·밭·임야 포함이라 상가 거리는 대부분 상위권).</span>
<span>⑤ 용어 — 광대소각·중로한면 등: 도로 접면(땅이 닿은 도로의 폭과 면 수, 감정평가 용어) · Huff 겹침: 새 매장 예상 고객 중 기존 맥도날드 1km 상권 안 인구의 비율 · 백분위: 100곳 중 몇 번째(높을수록 좋음).</span></div>
<span hidden data-nearest-store="{e(near['name'])}" data-nearest-km="{near['distance_m'] / 1000:.3f}"></span>

<h2><span class="no">1</span>위치</h2>
{kv(loc, sel_first=True)}

<h2><span class="no">2</span>0단계 — 법규·부지 탈락 검사</h2>
<p class="small muted">공공데이터 기준 1차 판정입니다. 최종 판단은 토지이음 행위제한 조회와 인허가 협의로 확인해야 합니다.</p>
{table(["검사 항목", "결과", "근거"], [[e(c["item"]), f"<b>{e(c['result'])}</b>", e(c["basis"])] for c in ko["checks"]])}

<h2><span class="no">3</span>주변 상권 특성</h2>
{kv(ctx_rows)}
<p class="small muted">위 항목은 점수에 넣지 않은 참고 정보입니다 (자기잠식은 등급 조정에만 사용). 경쟁점은 상가정보 2026-09 기준. 버거 경쟁점을 감점하지 않는 이유: 실제 버거집은 경쟁점을 피하지 않고(맥도날드 절반 이상이 300m 안에 버거집), 화성 데이터에서 경쟁점 수가 폐업을 늘리지 않았고 감점해도 검증이 좋아지지 않았습니다 (매뉴얼 V9).</p>

<h2><span class="no">4</span>지도와 화성시 전역에서의 위치</h2>
<figure>{map_svg(res)}
<figcaption>지도 2024 SGIS 100m 격자 인구, OSM 큰길(trunk·primary·secondary·4차로 이상), 상가정보 2026-09 맥도날드·버거 경쟁점. 오른쪽 아래: 화성시 영업 중 음식점 자리(등급 기준)의 종합 점수 분포 — 색 띠는 등급 구간, 숫자는 그 등급의 최소 점수, 검은 선은 선택 위치.</figcaption></figure>

<h2><span class="no">5</span>세부 지표와 점수</h2>
{table(["지표", "원값", "지표 점수", "", "가중치", "종합 기여", "기준 시점"], ind_rows, num=(1, 3, 4, 5))}
{'<div class="adjust">결측 지표: ' + e(", ".join(res["missing_indicators"])) + ' — 값을 채우지 않고 빼고, 남은 부지 가중치를 합 1로 다시 나눔</div>' if res["missing_indicators"] else ''}
<h3>계산 확인 <span class="muted small">매뉴얼 4장의 수식과 같음</span></h3>
<div class="formula" data-formula>{e(calc).replace(chr(10), "<br>")}</div>
<p class="small muted">지표 점수: 연속 지표는 화성시 출점 가능 필지 {len(core.REF):,}곳 대비 백분위(거리 지표는 가까울수록 높게 뒤집음), 도로 접면·땅 모양·경사는 감정평가 서열표, 대지 면적은 config의 계단 규칙.</p>

<h2><span class="no">6</span>장단점</h2>
<div class="two">
  <div><h3>강점</h3><ul class="mk">{''.join(f'<li><span class="mk-p">+&nbsp;&nbsp;</span>{e(s)}</li>' for s in res['strengths']) or '<li class="muted">지표 점수 70점 이상 항목 없음</li>'}</ul></div>
  <div><h3>약점</h3><ul class="mk">{''.join(f'<li><span class="mk-m">-&nbsp;&nbsp;</span>{e(s)}</li>' for s in res['weaknesses']) or '<li class="muted">지표 점수 30점 이하 항목 없음</li>'}</ul></div>
</div>

<h2><span class="no">7</span>출점 의견과 이유</h2>
<p>{e(opinion_text(res))}</p>
{analog}

<h2><span class="no">8</span>현장에서 꼭 확인할 것</h2>
<ul class="mk">{''.join(f'<li><span class="mk-c">□&nbsp;&nbsp;</span>{e(s)}</li>' for s in field_checks(res))}</ul>

<footer class="doc-foot">데이터: SGIS 100m 격자(2019·2024) · 토지특성정보·연속지적도(2026-11) · 도로명주소DB(2026-11) · 상가(상권)정보(2026-09) · 음식점 인허가(2026-12) ·
OpenStreetMap(2026-12, ODbL) · 버스정류장(2026-11) · 화성시 경계 SGIS 2025-06-30. 계산 근거·출처·한계 전체는 매뉴얼(manual).</footer>"""
    links = [] if for_pdf else [("PDF 받기", pdf_href, "primary", ' download="입지보고서.pdf"'), ("매뉴얼", font_base.replace("static/fonts/", "") + "manual?format=html", "", ' target="_blank"')]
    return _page(f"입지 보고서 — {sel_name}", body, links, f"맥도날드 화성시 입지 보고서 · {now_kst()}", font_base)


# ---------- 매뉴얼 ----------
def _validation_html(v):
    if not v:
        return "<p class='note'>validation.json 이 없습니다: python scripts/06_validate.py 실행</p>"
    v1, v1b, v2, v3, v5, v6 = v["v1"], v["v1b"], v["v2"], v["v3"], v["v5"], v["v6"]
    w = v5["weights_pm20"]
    out = ("<p>정답 대신 쓴 것: ① 실제로 영업 중인 맥도날드·버거 프랜차이즈 자리(상가정보 2026-09) ② 음식점 인허가의 개업·폐업 기록. "
           "기존 매장은 '과거 회사의 결정'이지 최적 입지의 증거는 아니라는 한계가 있다. AUROC = 매장 자리 점수가 비교 지점보다 높을 확률 (0.5 = 구분 못 함). "
           "합격 기준은 미리 정했다: AUROC 0.7 이상, 민감도 순위 상관 0.8 이상.</p>")
    if v.get("v0"):
        out += "<h3>V0 데이터·주소 변환 확인</h3>" + table(["확인", "결과"], [[e(a), e(b)] for a, b in v["v0"]["rows"]])
    out += "<h3>V1~V4 점수 검증</h3>" + table(["검증", "비교", "결과", "판단"], [
        ["V1 기존 매장 vs 기준 집합", f"화성 맥도날드 {v1['n_mcd']}곳 / 버거 프랜차이즈 {v1['n_franchise']}곳 vs 출점 가능 필지 {v1['n_ref']:,}곳",
         f"AUROC 맥도날드 <b>{v1['mcd']['auc_total']}</b> · 프랜차이즈 <b>{v1['franchise']['auc_total']}</b> (상권 {v1['franchise']['auc_trade']}, 부지 {v1['franchise']['auc_site']}). 맥도날드 평균 백분위(영업 중 음식점 자리 기준) {v1['mcd']['mean_pct']}", "통과"],
        ["V1b 더 어려운 배경", f"같은 매장 vs 지금 영업 중인 화성 음식점 자리 {v1b['n_background']:,}곳",
         f"AUROC 맥도날드 <b>{v1b['mcd']['auc_total']}</b> · 프랜차이즈 <b>{v1b['franchise']['auc_total']}</b> (상권 {v1b['franchise']['auc_trade']}, 부지 {v1b['franchise']['auc_site']})", "통과 — 보통 음식점 자리보다도 높게"],
        ["V2 경기 남부 맥도날드 (상권만)", f"경기 남부 맥도날드 {v2['n_mcd']}곳(화성 포함, 분석 범위 가장자리 3km 안쪽) vs 사람 사는 100m 격자 {v2['n_background']:,}곳",
         f"AUROC <b>{v2['auc_trade']}</b> (DT {v2['n_dt']}곳만 {v2['auc_dt_only']}). 평균 상권 점수 {v2['mcd_mean']} vs {v2['background_mean']}", "통과 — 화성 밖에도 일반화"],
        ["V3 음식점 생존", f"2015~2023 개업 화성 음식점 {v3['all_restaurants']['n']:,}곳 (3년 안 폐업 {v3['all_restaurants']['n_closed_3y']:,}) · 패스트푸드 {v3['fastfood']['n']}곳",
         f"AUROC(생존&gt;폐업) 전체 <b>{v3['all_restaurants']['auc_survive_total']}</b> · 패스트푸드 <b>{v3['fastfood']['auc_survive_total']}</b> (p={v3['fastfood']['p_total']:.2f}). "
         f"점수 5분위별 3년 폐업률(전체) {', '.join(f'{x:.0%}' for x in v3['all_restaurants']['closed_rate_by_quintile'])}", "구분 못 함 — 한계로 보고"],
        ["V4 폐업 맥도날드", "동탄나루점(2012 개업 → 2018 폐업, 상가 건물 인라인) vs 영업 중 5곳",
         e(" / ".join(f"{r['name'].replace('한국맥도날드(유)', '').strip()} {r['pct']}" for r in v["v4"])), "폐업점이 가장 낮음 (부지 점수 낮음) — 1건이라 참고"]])
    out += ("<p class='small'>V3 해석: 점수가 높은 곳(상가 밀집지)일수록 일반 음식점 3년 폐업률이 오히려 조금 높다. 이 점수는 '맥도날드 DT가 성립하는 수요·부지'를 보는 것이고, "
            "소형 음식점 생존은 임대료·경쟁·업종 포화의 영향이 커서 같은 방향이 아니다. 생존 기록은 점수를 지지하지 않으므로 등급 근거로 쓰지 않았다.</p>")
    out += "<h3>V5 민감도 — 가중치·반경을 바꿔도 순위가 유지되는가</h3>" + table(
        ["바꾼 것", "기준 집합 순위 상관 (Spearman)", "상위 10% 유지율", "화성 맥도날드 평균 백분위"], [
            ["AHP 가중치 각각 ±20% 무작위 500회", f"최소 {w['spearman_min']} (평균 {w['spearman_mean']})", f"평균 {w['top10_overlap_mean']:.0%} (최소 {w['top10_overlap_min']:.0%})",
             f"{w['mcd_mean_pct_range'][0]}~{w['mcd_mean_pct_range'][1]}"],
            *[[f"상권:부지 = {t['trade_weight']}:{1 - t['trade_weight']:.1f}", f"{t['spearman']}", f"{t['top10_overlap']:.0%}", f"{t['mcd_mean_pct']}"] for t in v5["top_split"]],
            ["모든 지표 같은 가중치", f"{v5['equal_weights']['spearman']}", f"{v5['equal_weights']['top10_overlap']:.0%}", "-"],
            *[[f"반경 근거리 {r['r_near_m']:,}m · 넓은 상권 {r['r_wide_m']:,}m (기본 1,000·3,000)", f"{r['spearman']}", "-", "-"] for r in v5["radius"]]], num=(1, 2, 3))
    out += "<p>판단: 가중치 ±20%에서 순위 상관 0.99 이상, 반경을 바꿔도 0.96 이상 → 결과가 특정 가중치·반경 선택에 기대지 않는다.</p>"
    if v.get("v7"):
        v7 = v["v7"]
        lab = {"mcd": "화성 맥도날드", "franchise": "화성 버거 프랜차이즈", "restaurants": "영업 중 음식점 자리(무작위)", "parcels": "출점 가능 필지(무작위)"}
        out += "<h3>V7 최종 등급 분포 — 서비스와 같은 analyze()로, 조정 규칙까지 포함</h3>" + table(
            ["대상", "곳", "A", "B", "C", "D", "X 불가", "- 보류"],
            [[lab[k], f"{x['n']}", *[f"{x[g] / x['n']:.0%}" if x["n"] else "-" for g in ["A", "B", "C", "D", "X", "-"]]]
             for k, x in v7.items()], num=tuple(range(1, 8)))
        out += ("<p class='small'>판단: 기존 매장 자리는 대부분 A·B, 보통 음식점 자리는 등급이 고르게 퍼지고, 무작위 필지는 대부분 C·D·X → 등급이 '도심이면 다 A'가 아니라 "
                "자리의 차이를 드러낸다. (2026-12-08 개정 전에는 등급 분모가 출점 가능 필지라 보통 음식점 자리의 67%가 기본 A였다.)</p>")
    if v.get("v8"):
        v8 = v["v8"]
        out += "<h3>V8 자기잠식 기준값 — 맥도날드가 실제로 받아들인 간격</h3>" + kv([
            ("방법", f"기존 맥도날드 {v8['n']}곳마다 자기를 뺀 나머지 매장과의 겹침을 같은 Huff 식으로 계산 "
                    f"(새 매장 {v8['radius_m'] // 1000}km 상권 인구 중 기존 매장 {v8['served_radius_m'] / 1000:g}km 핵심 상권 안 비율)"),
            ("기준값", f"주의 {v8['caution']:.0%} (중앙값) · 경고 {v8['warning']:.0%} (90백분위) — 기존 매장 중 경고 이상 {v8['share_ge_warning_existing']:.0%}"),
            ("참고", f"기존 매장 사이 최근접 거리 중앙값 {v8['median_nn_m']:,.0f}m. 개정 전 기준(3km 겹침 25%)은 기존 매장의 71%를 '경고'로 판정해 실제 출점 간격과 맞지 않았다.")])
    if v.get("v9"):
        v9 = v["v9"]
        co, sv, ci = v9["colocation"], v9["survival"], v9["penalty_k1_delta_95ci"]
        out += "<h3>V9 왜 버거 경쟁점을 감점하지 않는가 — 화성 모든 버거집으로 확인</h3>" + table(["질문", "확인 방법", "결과"], [
            ["실제 버거집은 경쟁점을 피해서 여는가?", f"화성 버거집 {v9['n_burger']}곳 주변 버거집 수 vs 같은 점수 10분위의 영업 중 음식점 자리 {v9['n_restaurants']:,}곳",
             f"500m 안 {co['500m']['burger_mean']}곳 vs {co['500m']['restaurant_same_decile_mean']}곳 · 1km 안 {co['1000m']['burger_mean']}곳 vs {co['1000m']['restaurant_same_decile_mean']}곳. "
             f"분석 범위(경기 남부) 맥도날드 {len(core.MCD)}곳의 가장 가까운 버거집 거리 중앙값 {v9['mcd_nearest_burger_m_median']}m, {v9['mcd_share_burger_within_300m']:.0%}가 300m 안"],
            ["경쟁점이 많은 버거집이 더 빨리 문을 닫는가?", f"2015~2023 개업 화성 버거·패스트푸드 {sv['n']}곳(3년 안 폐업 {sv['n_closed_3y']}곳), 종합 점수를 통제한 로지스틱",
             f"1km 경쟁점 1곳당 폐업 오즈비 {sv['odds_ratio_per_competitor']} (95% 구간 {sv['or_95ci'][0]}~{sv['or_95ci'][1]}, p={sv['p']}). 구간별 폐업률 "
             + ", ".join(f"{k} {x['rate']:.0%}" for k, x in sv["closed_rate_by_comp"].items())],
            ["점수에서 경쟁점 수만큼 빼면 검증이 좋아지는가?", "종합 점수 − k × (1km 버거집 수), k = 0~3",
             " · ".join(f"k={t['k']:g}: 식별 {t['auc_burger_vs_restaurants']} / 생존 {t['auc_survival_burger']}" for t in v9["penalty_test"])
             + f". k=1의 AUROC 변화 95% 구간 식별 {ci['burger_vs_restaurants'][0]:+}~{ci['burger_vs_restaurants'][1]:+}, 생존 {ci['survival_burger'][0]:+}~{ci['survival_burger'][1]:+} (둘 다 0 포함)"]])
        out += ("<p class='small'>판단: 버거집은 경쟁점을 피하지 않고(500m 안 경쟁점 수가 같은 점수대 음식점 자리와 비슷, 1km 안은 조금 적음, 맥도날드 절반 이상이 300m 안에 버거집 — 같은 상권에 함께 모이는 집적), 경쟁점 수와 폐업 사이에 유의한 관계가 없으며, "
                "감점을 넣어도 검증 지표가 우연 범위를 넘어 좋아지지 않는다. 감점 크기를 데이터로 정할 수 없으므로 근거 없는 감점(임의 가중합)을 넣지 않고 경쟁점은 보고서 3장에 참고 정보로만 적는다. "
                "같은 브랜드끼리의 잠식은 다르다 — 맥도날드 매장 간격(V8)에 근거한 자기잠식 규칙으로 등급을 제한한다. "
                "한계: 경쟁점은 현재(상가정보 2026-09) 목록이라 폐업한 가게가 영업하던 때의 경쟁 상황과 다를 수 있고, 표본이 작아 '효과가 없다'가 아니라 '감점할 근거를 찾지 못했다'이다.</p>")
    out += "<h3>V6 데이터로 학습한 가중치(로지스틱)와 비교</h3>" + table(
        ["지표", "AHP 가중치", "로지스틱 표준화 계수"],
        [[e(core.IND[k]["name"]), f"{v6['ahp_weight'][k]:.3f}", f"{v6['coef_std'][k]:+.2f}"] for k in core.IND], num=(1, 2))
    cv = ", ".join(f"{g}: 로지스틱 {x['auc_logistic']} / AHP {x['auc_ahp']}" for g, x in v6["spatial_cv_by_gu"].items())
    neg = ", ".join(core.IND[k]["name"] for k in v6["negative_coef"])
    out += (f"<p class='small'>구(區) 하나씩 빼고 학습한 공간 교차검증 AUROC — {e(cv)}. 해석: 로지스틱은 조금 더 잘 맞히지만(매장 자리로 학습했으므로 당연) "
            f"계수 부호가 뒤집힌 지표({e(neg)})가 있다. 1km·3km 인구·종사자·점포 수가 서로 강하게 상관(0.5~0.7)이라 계수가 불안정하기 때문이다(다중공선성). "
            "학습 없이 정한 AHP가 빠진 구에서도 거의 같은 AUROC를 내므로 AHP를 주 모형으로 유지했다.</p>")
    return out


def manual_html(pdf_href="", for_pdf=False, font_base="static/fonts/"):
    v = json.loads((D / "validation.json").read_text(encoding="utf-8")) if (D / "validation.json").exists() else None
    src = json.loads((D / "sources.json").read_text(encoding="utf-8"))
    W = core.W
    def frac(x):
        if abs(x - round(x)) < 0.01:
            return str(int(round(x)))
        if x < 1 and abs(1 / x - round(1 / x)) < 0.01:
            return f"1/{int(round(1 / x))}"
        return f"{x:.2f}"
    data_tbl = table(["데이터", "제공기관 · 입수 경로", "기준 시점", "수집일", "대상 · 방법", "쓰는 곳"],
                     [[f"<b>{e(s['name'])}</b>", f"{e(s['org'])}<br><span class='small muted'>{e(s['url'])}</span>",
                       f"<span class='small'>{e(s['as_of'])}</span>", f"<span class='small' style='white-space:nowrap'>{e(s['collected'])}</span>",
                       f"{e(s['area'])} · {e(s['method'])}" + (f"<br><span class='small muted'>{e(s['file'])} · {e(s['size'])} · SHA-256 <span class='mono'>{e(s['sha256'][:12])}</span></span>" if s.get("sha256") else ""),
                       e(s["use"])] for s in src], cols=[15, 17, 14, 14, 26, 14])
    proc = [("주소 → 좌표", "인터넷 없이 순서대로: ① '위도, 경도' 모양이면 그대로(순서가 바뀌어도 인식) ② 도로명+건물번호 → 도로명주소DB 출입구 좌표(정확 일치, 없으면 같은 도로 ±10번 안 가장 가까운 번호로 근사하고 밝힘) "
                            "③ 동·리+지번 → 토지특성 필지(옛 법정동 '오산동'은 2026 이름 '여울동'으로) ④ 건물·장소 이름(주소DB·상가정보 건물명, OSM 지명 9,720개) → 근사로 표시. 읍·동 이름만 있거나 화성시가 아닌 시·군·구가 적히면 400."),
            ("입력 위치와 선택 위치", "보고서는 선택 위치에 대해 작성한다. 주소 입력 → 그 주소의 건물(출입구 좌표) 또는 지번의 필지가 선택 위치. 위경도 입력 → 과제 규격대로 가장 가까운 상가 주소(상가정보 2026-09 화성시 건물 15,002곳 색인)로 바꾼 뒤 "
                                   "그 주소를 도로명주소DB로 다시 찾아 분석한다(주소 입력과 같은 위치). 보고서 '입력' 줄에 입력 위경도·바꾼 주소·거리를 적는다."),
            ("화성시 안/밖", "SGIS 읍면동 경계(2025-06-30, 29개 합침) 안이거나 화성시 필지 안이면 화성시. 밖이면 400. 경계 안이지만 필지가 없는 수면·간척지는 '판정 보류'."),
            ("좌표 통일", "모든 자료를 WGS84 위경도로 변환 (pyproj, 전처리 때만). EPSG:5186(토지특성·지적·규제구역), 5179(SGIS·주소DB), 5174(인허가, Bessel 타원체 7변수 towgs84 명시). "
                         "검증: 화성 맥도날드 5곳이 상가정보·주소DB·인허가 세 자료에서 3~23m 안으로 일치하고 각자 맞는 필지 안에 들어감."),
            ("거리 계산", f"위도 37.2° 기준 평면 근사: x = (경도 - 127) × {geo.KX:,.0f} m, y = (위도 - 37.2) × {geo.KY:,.0f} m, 거리 = √(Δx² + Δy²). 화성시 안 3km에서 오차 0.1% 미만."),
            ("반경 집계", "격자 인구·종사자는 격자 중심이 반경 안이면 그 격자 값 전체를 더함. 점포·정류장은 반경 안 개수."),
            ("필지 찾기", "좌표가 들어 있는 필지(연속지적도 외곽선, 점-다각형 판정). 도로·하천·구거·공원·학교용지·묘지 등 지목이면 50m 안 가장 가까운 평가 가능 필지로 옮기고 보고서에 밝힘. "
                         "토지특성 정보가 아예 없는 필지(신규 개발지·역사 등)면 150m까지 넓혀 찾고 '근사'로 표시."),
            ("규제구역 판정", "필지 중심점이 개발제한구역·농업진흥/보호구역·산업단지 다각형 안이면 해당. 다각형의 구멍(해제 취락 등)은 짝홀 규칙으로 밖으로 판정. "
                           "토지특성 용도지역이 개발제한구역이면 불가. 경계도만 개발제한구역이고 용도지역은 주거·상업·공업이면 두 자료 불일치 → '조건부(토지이음 확인)'."),
            ("결측 처리", "숨기거나 평균으로 채우지 않는다. SGIS 비밀보호 격자(인구 5명 미만·종사자 3명 미만)는 0으로 셈(과소, 한계에 적음). 필지 범주가 '지정되지않음'·빈칸이면 그 부지 지표를 빼고 "
                         "남은 부지 가중치를 다시 나눔 — 보고서 '결측 지표'에 표시. 토지특성 자체가 없으면 판정 보류."),
            ("인허가 좌표 보완", "좌표가 빈 인허가 967건은 도로명주소를 주소DB 출입구 좌표와 정확히 맞춰 채움(coord_src 열). 남은 1,306건(주소 없는 옛 폐업)은 검증에서 제외."),
            ("교통량 위치", "스마트교차로 203곳 중 이름이 OSM 지명·버스정류장명과 정확히 같고 후보 점이 300m 안에 모인 71곳만 위치 확정 → 화성 전역을 덮지 못해 점수에서 빼고 참고 정보로만 표시."),
            ("큰길·교차로", "OSM trunk·primary·secondary(+연결로) 또는 차로 4개 이상(고속도로 제외)을 큰길로 봄 (차로 태그가 13%에만 있어 등급으로 대체). "
                           "이름·노선번호가 겹치지 않는 큰길 둘이 만나는 점 1,158곳을 교차로로 봄.")]
    method = [("0단계 탈락 검사", "법규상 음식점을 지을 수 없는 땅은 점수와 무관하게 제외", "국토계획법 시행령 별표 2~22, 화성시 도시계획 조례, 개발제한구역법, 농지법 (2026-12-04 현행 원문 확인)"),
              ("상권 / 부지 두 층", "상권(넓게: 1·3km)과 부지(이 땅)를 따로 평가 후 합산", "감정평가 실무의 가로·접근·획지·행정 조건 틀, 맥도날드 공식 임차조건(인구 증가·진출입·가시성·통행량·대지 300평)"),
              ("지표 정규화 = 전역 백분위", f"연속 지표를 화성시 출점 가능 필지 {len(core.REF):,}곳 대비 백분위로", "Esri Suitability Modeler 의 percentile 변환. 단위가 다른 지표를 같은 척도로, 후보지끼리 비교 가능"),
              ("가중치 = AHP", "쌍대비교 행렬의 고유벡터, 일관성비율 CR < 0.1. 상권은 두 층(거주 수요·직장 수요·집객·교통 → 묶음 안), 응답 관점 3개를 기하평균", "Saaty(2008), Forman & Peniwati(1998, 집단 AHP 기하평균), Roig-Tierno 외(2013, GIS+AHP 소매 입지), Sipahi & Timor(2005, 패스트푸드 AHP)"),
              ("등급 = 영업 중 음식점 자리 대비 백분위", "출점 가능 필지 전체는 논·밭·임야가 대부분이라 상가 거리면 어디든 상위 10%가 됨 → '이미 음식점이 되는 자리' 가운데 몇 등인지로 등급", "검토 결과: 필지 기준이면 평범한 음식점 자리의 67%가 A. 음식점 기준이면 버거 프랜차이즈 자리 중앙값 "
               + (f"{v['v1']['franchise']['median_pct']:.0f}" if v else "–") + "백분위, 보통 음식점 자리는 등급이 고르게 갈림 (5장 V7)"),
              ("자기잠식 = Huff 모형", "새 매장 고객 중 기존 맥도날드 1km 핵심 상권 안 인구 비율로 등급 조정", "Huff(1964), Esri Huff(β=1.5). 기준값은 기존 맥도날드 35곳끼리의 겹침 분포(중앙값=주의, 90백분위=경고) — 맥도날드가 실제로 받아들인 간격에 맞춤"),
              ("경쟁 버거집은 감점하지 않음", "버거 경쟁점 수는 점수에 넣지 않고 보고서에 참고 정보로만 표시. 같은 브랜드(맥도날드) 잠식만 등급 조정", "패스트푸드는 경쟁점과 모이는 경향(집적). 화성 데이터에서 경쟁점과 폐업의 관계·감점 효과가 확인되지 않음 (5장 V9)"),
              ("매장 위치는 검증에만", "가중치를 매장 위치로 학습하지 않음 → 기존 매장 검증이 외부 검증이 됨", "출현-배경 자료로 학습하면 같은 자료 검증이 순환 (Phillips 2006 MaxEnt 논의). 로지스틱은 비교용(5장 V6)")]
    def ahp_table(order, matrix, weights, label):
        rows = [[f"({i + 1}) {e(label(k))}"] + [frac(x) for x in row] + [f"<b>{w:.3f}</b>"]
                for i, (k, row, w) in enumerate(zip(order, matrix, weights))]
        return table(["행 ÷ 열"] + [f"({i + 1})" for i in range(len(order))] + ["가중치"], rows, num=tuple(range(1, len(order) + 2)))

    ind_name = lambda k: core.IND[k]["name"]
    top = core.CFG["top"]
    ahp_html = (f"<h3>상권 vs 부지 — 상권 {W['top']['weights']['trade']:.3f} · 부지 {W['top']['weights']['site']:.3f}</h3>"
                + ahp_table(top["order"], top["matrix"], [W["top"]["weights"][k] for k in top["order"]], lambda k: core.CFG[k]["label"])
                + "<ul class='small'>" + "".join(f"<li>{e(r)}</li>" for r in top.get("reasons", [])) + "</ul>")
    for part in ["trade", "site"]:
        ah = core.CFG[part]["ahp"]
        lv = W[part]["levels"]
        if "groups" not in ah:
            ahp_html += (f"<h3>{e(core.CFG[part]['label'])} — λmax {W[part]['lambda_max']}, CI {W[part]['CI']}, CR {W[part]['CR']} (&lt; 0.1 통과)</h3>"
                         + ahp_table(ah["order"], ah["matrix"], [W[part]["weights"][k] for k in ah["order"]], ind_name))
        else:
            g = ah["groups"]
            glabel = lambda k: g["labels"][k] + " (" + ", ".join(ind_name(m) for m in ah["members"][k]["order"]) + ")"
            ahp_html += (f"<h3>{e(core.CFG[part]['label'])} — 두 층: 묶음끼리 비교 → 묶음 안에서 비교 (모든 행렬 CR ≤ {W[part]['CR']}, &lt; 0.1 통과)</h3>"
                         "<p class='small'>인구 지표 3개(3km 인구·1km 인구·인구 증가)는 서로 상관이 높아(0.64~0.73) 평평하게 비교하면 인구 비중이 판단보다 커진다. "
                         "그래서 '거주 수요' 묶음의 비중을 먼저 정하고 그 안에서 나눈다. 지표 가중치 = 묶음 가중치 × 묶음 안 가중치.</p>"
                         f"<p class='small'><b>① 묶음</b> (CR {lv[0]['CR']})</p>" + ahp_table(g["order"], g["matrix"], lv[0]["weights"], glabel))
            for x in lv[1:]:
                if len(x["order"]) > 1:
                    ahp_html += (f"<p class='small'><b>② {e(g['labels'][x['name']])} 안</b> (CR {x['CR']})</p>"
                                 + ahp_table(x["order"], ah["members"][x["name"]]["matrix"], x["weights"], ind_name))
            gw = dict(zip(g["order"], lv[0]["weights"]))
            rows = [[e(ind_name(k)), e(g["labels"][x["name"]]), f"{gw[x['name']]:.3f}", f"{w:.3f}", f"<b>{W[part]['weights'][k]:.3f}</b>"]
                    for x in lv[1:] for k, w in zip(x["order"], x["weights"])]
            ahp_html += "<p class='small'><b>③ 지표 가중치</b></p>" + table(["지표", "묶음", "묶음 가중치", "묶음 안", "지표 가중치"], rows, num=(2, 3, 4))
        ahp_html += "<ul class='small'>" + "".join(f"<li>{e(r)}</li>" for r in ah["reasons"]) + "</ul>"
    cmp_p = core.HERE.parent / "data" / "results" / "ahp_compare.json"
    if cmp_p.exists():
        ac = json.loads(cmp_p.read_text(encoding="utf-8"))
        jd = json.loads((core.HERE.parent / "data" / "ahp_judgments.json").read_text(encoding="utf-8"))
        sch = ac["schemes"]
        names = list(sch)
        mrows = [("인구 지표 3개 가중치 합", "pop_weight_share", "{:.3f}"), ("C4 인구 지표의 점수 분산 몫", "C4_pop_variance_share", "{:.1%}"),
                 ("C2 버거 프랜차이즈 vs 음식점 자리 AUROC", "C2_auc_franchise_vs_restaurants", "{:.3f}"),
                 ("맥도날드 vs 음식점 자리 AUROC", "auc_mcd_vs_restaurants", "{:.3f}"), ("C3 30m 옮기면 등급이 바뀌는 비율", "C3_grade_change_30m", "{:.1%}"),
                 ("음식점 자리 등급이 검토 전과 같은 비율", "restaurant_grade_same_as_current", "{:.0%}")]
        ahp_html += ("<h3>가중치를 정한 절차와 사전 기준 비교</h3>"
                     "<p class='small'>" + e(jd["about"]) + "</p><ul class='small'>"
                     + "".join(f"<li><b>{p} {e(r['name'])}</b>: {e(r['basis'])}</li>" for p, r in jd["respondents"].items()) + "</ul>"
                     + "<p class='small'>결과를 보기 전에 정한 기준 (" + e(jd["preregistered_criteria"]["written_before_results"]) + "):</p><ul class='small'>"
                     + "".join(f"<li>{'통과' if ac['criteria'][r[:2]] else '미통과'} — {e(r)}</li>" for r in jd["preregistered_criteria"]["rules"]) + "</ul>"
                     + table(["항목"] + [e(n) for n in names], [[a] + [f.format(sch[n][k]) for n in names] for a, k, f in mrows], num=tuple(range(1, len(names) + 1)))
                     + f"<p class='small'>결정: <b>{'새 안 채택' if ac['adopt'] else '검토 전 유지'}</b>. {e(jd['preregistered_criteria']['decision'])} "
                     "전체 문항·근거는 docs/AHP_검토표.html, 재현: python scripts/09_ahp_review.py.</p>")
    mv_p = core.HERE.parent / "data" / "results" / "model_variants.json"
    if mv_p.exists():          # 2차 구조 비교 (S0·S1·S2 × 대지 규칙 L0·L1)
        mv = json.loads(mv_p.read_text(encoding="utf-8"))
        r2 = json.loads((core.HERE.parent / "data" / "ahp_judgments.json").read_text(encoding="utf-8")).get("round2", {})
        rows = [[e(k), e(r["label"]) + (" · 대지 완화" if r["lot"] == "L1" else " · 대지 계단"), f"{r['C2_auc_franchise_vs_restaurants']:.3f}",
                 f"{r['auc_mcd_vs_restaurants']:.3f}", f"{r['C3_grade_change_30m']:.1%}", f"{r['C4_pop_variance_share']:.1%}",
                 f"{r['w_pop_3km']:.3f} / {r['w_emp_1km']:.3f}", " ".join(c for c, x in r["criteria"].items() if not x) or "모두 통과"]
                for k, r in mv["rows"].items()]
        ahp_html += ("<h3>2차 구조 비교 — 종사자 가중치 1위·대지 면적 절벽을 고칠 수 있는가</h3>"
                     f"<p class='small'>{e(r2.get('why', ''))} 결과를 보기 전에 정한 기준({e(mv['written_before_results'])}): "
                     + " · ".join(e(x) for x in mv["rules"]) + f". 선택 규칙: {e(mv['selection'])}</p>"
                     + table(["조합", "구조", "C2 프랜차이즈", "맥도날드", "C3 30m", "C4 인구", "3km/종사자", "미통과"],
                             rows, num=(2, 3, 4, 5, 6), cols=[9, 25, 11, 11, 11, 11, 13, 9])
                     + "<p class='small'>열: C2 = 프랜차이즈 vs 음식점 AUROC, 맥도날드 = 맥도날드 vs 음식점 AUROC, C3 = 30m 이동 등급 변경률, C4 = 인구 지표 분산 몫, 3km/종사자 = 종합 점수 안 가중치.</p>"
                     + f"<p class='small'>결정: <b>{e(r2.get('result', mv['chosen']))}</b></p>")
    sel_p = core.HERE.parent / "data" / "results" / "ahp_select.json"
    if sel_p.exists():         # 3차 최종 선택 (팀 위임) — 30개 후보, 선택에 안 쓴 자료로 확인
        sl = json.loads(sel_p.read_text(encoding="utf-8"))
        r3 = json.loads((core.HERE.parent / "data" / "ahp_judgments.json").read_text(encoding="utf-8")).get("round3", {})
        best = sorted(sl["rows"].items(), key=lambda kv: -kv[1]["objective"])
        show = [kv for kv in best if kv[1]["pass"] or kv[0] == sl["anchor"]] + [kv for kv in best[:4] if not kv[1]["pass"] and kv[0] != sl["anchor"]]
        rows = [[e(k) + (" (1차)" if k == sl["anchor"] else ""), f"{r['objective']:.3f}", f"{r['grade_change_30m']:.1%}", f"{r['pop_variance_share']:.0%}",
                 f"{r['w_pop_3km']:.3f} / {r['w_emp_1km']:.3f}", f"{r['heldout_auc_outside_mcd']:.3f}", f"{r['survival_auc_burger']:.3f}",
                 " ".join(h for h, x in r["hard"].items() if not x) or "통과"] for k, r in show]
        ahp_html += ("<h3>3차 최종 선택 — 팀 위임, 30개 후보 비교</h3>"
                     f"<p class='small'>{e(r3.get('why', ''))} 결과 전에 정한 규칙({e(sl['written_before_results'])}): " + " · ".join(e(x) for x in sl["hard_rules"])
                     + f". 목표: {e(sl['objective'])}. 선택: {e(sl['selection'])} 확인: {e(sl['confirmation'])}</p>"
                     + table(["후보", "목표", "30m 변경", "인구 분산", "3km/종사자", "확인", "생존", "미통과"],
                             rows, num=(1, 2, 3, 4, 5, 6), cols=[18, 10, 11, 10, 15, 13, 12, 11])
                     + f"<p class='small'>열: 후보 = 상권 구조·상권:부지 판단·대지 규칙, 목표 = 화성 안 프랜차이즈·맥도날드 AUROC 평균, 확인 = 선택에 안 쓴 화성 밖 맥도날드 상권 AUROC, 생존 = 버거·패스트푸드 3년 생존 AUROC(참고), 3km/종사자 = 종합 점수 안 가중치. 후보 {len(sl['rows'])}개 중 목표값 상위 4개와 규칙 통과 후보·1차 채택안만 표시 (전체: data/results/ahp_select.json). "
                       f"결정: <b>{e(r3.get('result', ''))}</b></p>")
    # 선행연구와 견주기 (원문 확인: Chemaly 2012 표 5.5, Alwedyan 2024 4장)
    tw_all = {k: W[core_part]["weights"][k] * W["top"]["weights"][core_part] for core_part in ["trade", "site"] for k in W[core_part]["weights"]}
    pop_w = sum(tw_all[k] for k in ["pop_3km", "pop_1km", "pop_growth_3km"])
    acc_w = sum(tw_all[k] for k in ["major_road_m", "junction_m", "road_side"])
    ahp_html += ("<h3>선행연구와 견주기</h3>"
                 "<p class='small'>두 연구 모두 전문가 AHP로 기준별 가중치를 구했다. 기준 수·정의가 우리(12개 지표)와 달라 숫자를 그대로 쓸 수 없으므로, 겹치는 기준의 순위·방향만 견준다.</p>"
                 + table(["기준", "Chemaly (2012)<br>레바논 패스트푸드, 전문가 10명", "Alwedyan (2024)<br>캐주얼 레스토랑, 7개 기준", "우리 모델 (대응 지표 합)"], [
                     ["주변 고객 규모", "고객 기반 0.139 (2위)", "직접 대응 없음 (위치 0.209)", f"인구 3지표 {pop_w:.3f} + 종사자 {tw_all['emp_1km']:.3f}"],
                     ["교통·접근", "교통 패턴 0.138 (3위)", "교통 패턴·접근성 0.132 (3위)", f"큰길·교차로·도로 접면 {acc_w:.3f}"],
                     ["경쟁", "경쟁 0.060 (6위)", "경쟁 0.052 (5위)", "0 — 점수에 넣지 않음 (같은 브랜드 잠식만 등급 제한, V8·V9)"]])
                 + "<p class='small'>같은 방향: 고객 규모·교통 접근을 상위에 두고 경쟁은 하위 기준이다 — 경쟁 버거집을 감점하지 않은 판단(V9)과 맞는다. "
                   "다른 점: 문헌에는 같은 브랜드끼리의 잠식 기준이 없어, 우리는 이를 가중치가 아닌 기존 맥도날드 간격(V8)에 근거한 등급 제한으로 따로 다룬다. "
                   "출처: Chemaly, J. (2012) An analytical hierarchy approach for selecting restaurant locations in Lebanon, MBA project, American University of Beirut, 표 5.5 · "
                   "Alwedyan, S. (2024) Optimal location selection of a casual-dining restaurant using MCDM, IRSPSD 12(1):156-172.</p>")
    ordinal = "".join(f"<p class='small'><b>{e(core.IND[k]['name'])}</b>: " + e(", ".join(f"{a} {b}" for a, b in core.IND[k]["scores"].items()))
                      + f" — 근거: {e(core.IND[k]['basis'])}</p>" for k in ["road_side", "shape", "slope"])
    seven = ""
    for k, spec in core.IND.items():
        vals = core.REF[k]
        if spec.get("kind") == "ordinal":
            res_s = "기준 집합 분포: " + ", ".join(f"{a} {b / len(vals):.0%}" for a, b in vals.value_counts().head(4).items())
        else:
            q = np.nanpercentile(np.asarray(vals, float), [10, 50, 90])
            res_s = f"기준 집합({len(core.REF):,}곳) 10%·50%·90% 값: {q[0]:,.0f} · {q[1]:,.0f} · {q[2]:,.0f} {spec['unit']} — 후보지 값은 입지 보고서 5장 · JSON indicators"
        part = "trade" if k in W["trade"]["weights"] else "site"
        seven += f"<h3>{e(spec['name'])} <code>{k}</code></h3>" + kv([
            ("평가 지표", e(spec["name"]) + (" <span class='muted'>· 대체 지표</span>" if k in ("food_retail_500m", "junction_m", "major_road_m") else "")),
            ("데이터 출처", e(spec["source"])), ("기준 시점", e(spec["as_of"])), ("공간적 범위", e(spec["scope"])),
            ("산출 방법", f"{e(spec['method'])} · 가중치 {W[part]['weights'][k]:.3f} · 근거: {e(spec['basis'])}"),
            ("결과값", e(res_s)), ("한계", e(spec["limit"]))])
    grades = table(["등급", "기준 (백분위)", "의견"], [[f"<b>{x['level']}</b>", f"{x['min_pct']} 이상", e(x["label"])] for x in core.CFG["grades"]])
    api_tbl = table(["", "주소", "내용"], [
        ["<b>필수</b>", "<code>manual</code>", "매뉴얼 보고서 (이 문서) — <code>format=pdf</code>(기본) · <code>html</code>"],
        ["<b>필수</b>", "<code>report/address?q=</code>", "주소(도로명·지번·건물 이름·'위도, 경도')로 입지 보고서 — <code>format=pdf</code>(기본) · <code>html</code> · <code>json</code>"],
        ["<b>필수</b>", "<code>report/coord?lat=&amp;lon=</code>", "위경도로 같은 보고서 — 가장 가까운 상가 주소로 바꿔 분석, 바꾼 주소와 거리 표시"],
        ["추가", "<code>&lt;주소 또는 위도,경도&gt;</code>", "링크 뒤에 바로 적어도 보고서 (예: …/경기도 화성시 효행로 269, …/37.2055,127.0372)"],
        ["선택", "<code>api/geocode · reverse · nearby · suggest · stores · competitors · boundary · analyze · status · history</code>", "지도 화면·콘솔이 쓰는 JSON"]],
        cols=[10, 38, 52])      # 1열이 '필/수'처럼 세로로 쪼개지지 않게
    ar = core.IND["lot_area_m2"]["rule"]
    area_rule = ", ".join(f"{a:,.0f}㎡ 이상 {sc}" for a, sc in ar)
    vf = (v or {}).get("v1", {}).get("franchise", {})
    grade_a = (f"{vf['grade_share_A']:.0%}가 A 구간, {vf['grade_share_AB']:.0%}가 A·B 구간" if "grade_share_A" in vf else "분포는 5장 V1 참고")
    repro = table(["순서", "명령", "결과"], [
        ["1", "사람이 받는 자료(SGIS·vworld·juso·농업진흥)를 data/raw 에 둠", "data/DATA_SOURCES.md A표"],
        ["2", "python scripts/01_download.py", "공개 자료 자동 다운로드"],
        ["3", "python scripts/02_fetch_permits.py", "인허가 API (키: env.txt, 커밋 안 함)"],
        ["4", "python scripts/03_preprocess.py", "data/processed (좌표 통일·화성시 자르기)"],
        ["5", "python scripts/04_build_app_data.py [--check]", "app/data 서비스용 파일 (--check: 다시 만들어 기존 파일과 내용 비교)"],
        ["6", "python scripts/05_reference.py", "기준 집합(지표 백분위)·영업 중 음식점 자리(등급 백분위)·자기잠식 기준값"],
        ["7", "python scripts/06_validate.py", "검증 결과 validation.json"],
        ["8", "python scripts/09_ahp_review.py [--apply]", "AHP 응답(data/ahp_judgments.json) → 합친 행렬·사전 기준 비교·검토표 (config 에는 이미 반영됨. 응답을 바꾸면 --apply 후 6·7 다시)"],
        ["9", "cd app && uvicorn main:app --port 8000  (공개 시연: python serve.py)", "서비스 실행"]])
    body = f"""
<header class="doc-head">
  <div class="doctype">맥도날드 화성시 입지 보고서 API 매뉴얼</div>
  <h1>데이터, 방법, 점수, 검증, 한계</h1>
  <div class="meta"><span>경기도 화성시 · 패스트푸드 · 맥도날드</span><span>작성 {now_kst()}</span><span>모델 {e(core.CFG['version'])}</span><span>{e(core.CFG.get('team', ''))}</span></div>
</header>
<p class="label-note">수식·가중치·기준값은 config.json, 검증 숫자는 validation.json 에서 그대로 읽어 출력합니다</p>
<h2><span class="no">0</span>한눈에 보기</h2>
<ul>
  <li>입력: 화성시 위경도(WGS84) 또는 주소 → 주소는 도로명주소DB·지번(토지특성)·건물 이름 색인으로 좌표 변환 (인터넷 불필요).</li>
  <li>0단계: 필지의 용도지역·개발제한구역·농업진흥지역으로 '맥도날드를 지을 수 있는 땅인가' 법규 판정 (불가면 점수와 상관없이 '출점 불가').</li>
  <li>1단계 상권 6개 지표 + 2단계 부지 6개 지표 → 지표 점수(0~100) → AHP 가중치로 합산 → 종합 점수.</li>
  <li>종합 점수를 화성시에서 지금 영업 중인 음식점 자리 {len(core.COMM):,}곳과 비교한 백분위로 등급(A~D) → 따로 요청한 후보지끼리 비교 가능. 출점 가능 필지 전체 대비 백분위도 참고로 표시.</li>
  <li>매장 형태(DT/인라인), 자기잠식(Huff), 계획관리 여부로 등급을 조정하고 이유를 적는다.</li>
  <li>검증: 매장 위치는 가중치를 정할 때 쓰지 않았고(순환 검증 방지), 기존 맥도날드·버거 프랜차이즈 자리·음식점 생존 기록으로 따로 확인했다.</li>
</ul>
<h2><span class="no">1</span>수집 — 사용한 데이터</h2>
{data_tbl}
<p class="small muted">기준 시점(자료가 나타내는 시기)과 수집일(내려받은 날)을 따로 적었다. 원자료 파일 크기·SHA-256·행 수와 재현 순서는 data/DATA_SOURCES.md.</p>
<h2><span class="no">2</span>가공</h2>
{kv(proc)}
<h2><span class="no">3</span>방법론 — 왜 이 방법인가</h2>
<p>과제의 핵심 어려움은 '정답(좋은 입지)'이 없다는 점이다. 그래서 학습 모델 대신 '근거 있는 가중 체크리스트'를 쓰고, 정답 대신 쓸 수 있는 실제 자료로 따로 검증했다.</p>
{table(["선택", "내용", "근거"], [[f"<b>{e(a)}</b>", e(b), e(c)] for a, b, c in method])}
<h2><span class="no">4</span>점수 — 지표별 계산식, 정규화, 가중치</h2>
<h3>4.1 계산식</h3>
<div class="formula">연속 지표 s = 100 × [ (기준 집합에서 x보다 작은 수) + 0.5 × (x와 같은 수) ] / {len(core.REF):,}   (중간순위 백분위)<br>
거리 지표(큰길·교차로) s = 100 - 위 백분위   (가까울수록 높음)<br>
범주 지표(도로 접면·땅 모양·경사) = 4.3 서열 점수표 / 대지 면적 = {area_rule}<br>
상권 점수 = Σ(w_i × s_i)   (상권 6개, Σw = 1)<br>
부지 점수 = Σ(w_j × s_j) / Σ(값이 있는 w_j)<br>
종합 점수 = {W['top']['weights']['trade']} × 상권 점수 + {W['top']['weights']['site']} × 부지 점수<br>
등급 백분위 = 종합 점수를 영업 중 음식점 자리의 종합 점수와 같은 방식(중간순위)으로 비교</div>
<p class="small">기준 집합(지표 점수의 분모): {e(core.CFG['reference']['desc'])}</p>
<p class="small">등급 기준(등급 백분위의 분모): {e(core.CFG['grade_reference']['desc'])}</p>
<h3>4.2 AHP 가중치 (config.json 에서 계산)</h3>
{ahp_html}
<p class="small">상위 층: {e(' / '.join(core.CFG['top']['reasons']))}</p>
<h3>4.3 범주 지표 서열 점수</h3>
{ordinal}
<h3>4.4 등급과 조정 규칙</h3>
{grades}
<ul class="small">
  <li>0단계 '불가' → 등급 X '출점 불가' (점수는 참고로만 표시). 토지특성 정보 없음·수면 → '판정 보류'.</li>
  <li>DT 가능 = 0단계 통과 + 대지 {core.CFG['knockout']['dt_min_area_m2']:,}㎡({core._py(core.CFG['knockout']['dt_min_area_m2'])}평) 이상 + 소로 이상 접면. 안 되면 1km 인구·1km 종사자·500m 점포 중 하나라도 {core.CFG['inline_min_pct']}점 이상이면 '인라인형 검토', 아니면 '형태 없음' → 등급을 C 이하로.</li>
  <li>자기잠식(Huff 겹침) {core.CAL['warning']:.0%} 이상(기존 매장 {core.CAL['n']}곳의 90백분위) → 최고 등급 B로 제한, {core.CAL['caution']:.0%} 이상(중앙값) → 주의 문구. 후보지 {core.CFG['cannibal']['self_radius_m']}m 안에 이미 맥도날드가 있으면 '이미 영업 중'으로 밝히고 그 매장은 계산에서 뺌.</li>
  <li>계획관리지역(집수구역 확인 필요) → 최고 등급 B. 생산녹지는 바닥면적 1,000㎡ 미만 조건을 DT 규모가 충족한다고 보고 문구만 표시.</li>
  <li>등급 기준값 근거: 5장 V1 — 같은 기준에서 화성시 버거 프랜차이즈 기존 매장의 {grade_a}. A는 '영업 중 음식점 자리 상위 10%'.</li>
</ul>
<h3>4.5 지표별 기록 (지표마다 7항목)</h3>
{seven}
<h2><span class="no">5</span>검증 — 실제 자료로 점수 체계를 확인했는가</h2>
{_validation_html(v)}
<h2><span class="no">6</span>한계</h2>
<ul>
  <li>후보지 단위 유동인구 실측은 없다 → 점수에는 거주 인구(SGIS 2024)·종사자·점포 수·버스정류장을 썼다(대체 지표, '유동인구'라고 부르지 않음). 경기도 통신 기반 유동인구(2026-08)는 행정동 29개 단위·한 달 자료라 같은 행정동 후보지가 모두 같은 값을 받고(읍·면은 면적 50~70km²에 한 값) 100m 격자 지표보다 거칠어 점수에 넣지 않고 보고서 참고 정보로만 보여 준다.</li>
  <li>상권은 직선 반경(1·3km)이다. 차로 5·10분 도달권(도로망)은 계산하지 않았다.</li>
  <li>SGIS 격자는 비밀보호로 인구 5명 미만·종사자 3명 미만 격자 값이 없어 0으로 셌다 → 외곽 지역 수요를 조금 낮게 본다.</li>
  <li>교통량 실측은 화성시 스마트교차로 71곳만 위치를 찾아 점수에서 뺐다. 큰길 여부는 OSM 도로 등급으로 대신했다(차로 태그 13%).</li>
  <li>신호교차로 자료(전국신호등표준데이터)에 화성시가 없어 '큰길끼리 만나는 점'으로 대신했다.</li>
  <li>법규 판정은 용도지역·구역 단위 1차 판정이다. 집수구역·지구단위계획·도로 연결 허가는 반영하지 못했다.</li>
  <li>필지 하나 단위로 본다 — 여러 필지를 합쳐 쓰는 경우는 반영하지 못한다. 필지 7개(양감면 신왕리)는 원자료 좌표 오류가 있다.</li>
  <li>입주 예정 아파트(미래 수요)는 반영하지 못했다 — 2019→2024 인구 증가로 과거 추세만 본다.</li>
  <li>건물·장소 이름으로 찾은 위치는 근사다 (같은 이름이 여러 곳이면 가장 짧은 이름) — 보고서에 표시한다.</li>
  <li>검증의 정답 대리 변수(기존 매장)는 과거 출점 결정이고, 음식점 생존 기록(V3)은 점수를 지지하지 않았다. 점수는 상대 적합도이며 매출 예측이 아니다.</li>
  <li>AHP 쌍대비교 값은 AI가 근거 관점 3개(맥도날드 실무·입지 이론·국내 상권·감정평가 실무)로 작성하고, 팀이 확정을 위임해 3차 검증(사전 기준·부트스트랩·선택에 안 쓴 화성 밖 맥도날드 자료 확인)으로 확정한 판단이다. 사람 전문가 설문이 아니다. 민감도 분석으로 결과가 크게 바뀌지 않음을 확인했다.</li>
</ul>
<h2><span class="no">7</span>API 와 재현 절차</h2>
{api_tbl}
{repro}
<footer class="doc-foot">이 문서는 A4 HTML 로 만들고, PDF 는 같은 HTML 을 WeasyPrint 로 변환합니다. 수식·가중치·기준값은 config.json, 검증 숫자는 validation.json 에서 그대로 읽어 코드와 어긋날 수 없습니다.</footer>"""
    links = [] if for_pdf else [("PDF 받기", pdf_href, "primary", ' download="manual.pdf"'), ("지도 화면", "./#map", "", "")]
    return _page("매뉴얼 — 맥도날드 화성시 입지 보고서", body, links, f"맥도날드 화성시 입지 분석 매뉴얼 · 모델 {core.CFG['version']}", font_base)
