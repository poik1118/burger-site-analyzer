"""08. PDF 용 Pretendard 줄이기 — app/static/fonts/Pretendard-*.otf → app/static/fonts/pdf/Pretendard-*.otf

왜: 이 서버에는 HarfBuzz-subset 이 없어 WeasyPrint 가 PDF 마다 fontTools 로 1.5MB 글꼴을 줄이느라 보고서 하나에 17초가 걸렸다.
KS X 1001 한글 2,350자 + 라틴·문장부호·기호만 남긴 글꼴(약 430KB)을 미리 만들어 두면 같은 PDF 가 2초.
목록 밖 글자(드문 한글·한자)는 PDF 에서 시스템 글꼴로 대체된다 (화면용 woff2 는 그대로 전체 글자).
실행: python scripts/08_pdf_fonts.py
"""
from pathlib import Path

from fontTools import subset

FONTS = Path(__file__).resolve().parents[1] / "app" / "static" / "fonts"
RANGES = [(0x20, 0x7E), (0xA0, 0xFF), (0x0370, 0x03FF), (0x2000, 0x206F), (0x2070, 0x209F), (0x2100, 0x214F), (0x2190, 0x21FF),
          (0x2200, 0x22FF), (0x2460, 0x24FF), (0x25A0, 0x25FF), (0x3000, 0x303F), (0x3131, 0x318E), (0x3200, 0x32FF),
          (0x3380, 0x33FF), (0xFF01, 0xFF5E)]


def unicodes():
    u = {c for a, b in RANGES for c in range(a, b + 1)}
    # KS X 1001 완성형 한글 2,350자 = EUC-KR 2바이트로 바로 표현되는 음절 (그 밖은 8바이트 조합형으로 바뀜)
    u |= {c for c in range(0xAC00, 0xD7A4) if len(chr(c).encode("euc_kr")) == 2}
    return sorted(u)


def main():
    out = FONTS / "pdf"
    out.mkdir(exist_ok=True)
    opts = subset.Options()
    opts.layout_features = ["*"]
    opts.hinting = False
    u = unicodes()
    for w in ["Regular", "Medium", "Bold"]:
        f = subset.load_font(str(FONTS / f"Pretendard-{w}.otf"), opts)
        s = subset.Subsetter(opts)
        s.populate(unicodes=u)
        s.subset(f)
        subset.save_font(f, str(out / f"Pretendard-{w}.otf"), opts)
        print(w, f"{(out / f'Pretendard-{w}.otf').stat().st_size / 1024:,.0f} KB")
    print(f"글자 {len(u):,}개 → {out}")


if __name__ == "__main__":
    main()
