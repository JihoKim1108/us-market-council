"""Share image (1200x630 PNG) for og:image, drawn from stored run data only."""
from __future__ import annotations

import logging
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

log = logging.getLogger(__name__)

FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",
    "/System/Library/Fonts/Supplemental/AppleGothic.ttf",
]

W, H = 1200, 630
BG, FG, MUTED, ACCENT, LINE = (247, 247, 245), (28, 28, 30), (107, 107, 112), (31, 78, 140), (214, 214, 210)


def find_font() -> str | None:
    for f in FONT_CANDIDATES:
        if Path(f).exists():
            return f
    return None


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, width: int, max_lines: int) -> list[str]:
    """Word-boundary wrap (Korean words are space separated); ellipsis when truncated."""
    words, lines, cur = text.split(), [], ""
    for i, w in enumerate(words):
        cand = (cur + " " + w).strip()
        if draw.textlength(cand, font=font) <= width or not cur:
            cur = cand
            continue
        lines.append(cur)
        cur = w
        if len(lines) == max_lines:
            rest = " ".join(words[i:])
            if rest:
                last = lines[-1]
                while last and draw.textlength(last + " …", font=font) > width:
                    last = last[:-1]
                lines[-1] = last.rstrip() + " …"
            return lines
    if cur:
        lines.append(cur)
    return lines


def render_og(path: Path, run_date: str, regime: str | None, summary: str | None, mean: float | None,
              stance: str | None, scores: list[float]) -> bool:
    """Write the PNG and return True; return False (no image) when no CJK font is available."""
    font_path = find_font()
    if not font_path:
        log.warning("no CJK font found; og image skipped")
        return False
    def F(size: int):
        return ImageFont.truetype(font_path, size)
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    badge = "AI INVESTMENT COMMITTEE"
    bw = d.textlength(badge, font=F(22))
    d.rounded_rectangle((60, 50, 60 + bw + 40, 92), radius=21, fill=ACCENT)
    d.text((80, 58), badge, font=F(22), fill=(255, 255, 255))
    d.text((60, 112), f"미국 시장 7인 AI 에이전트 주간 브리핑 · {run_date}", font=F(34), fill=FG)
    y = 176
    if regime:
        for line in _wrap(d, regime, F(46), W - 120, 2):
            d.text((60, y), line, font=F(46), fill=FG)
            y += 60
    if summary:
        y += 6
        for line in _wrap(d, summary, F(28), W - 120, 2):
            d.text((60, y), line, font=F(28), fill=MUTED)
            y += 40
    # score track
    ty = 500
    x0, x1 = 120, W - 120
    def X(v): return x0 + (v + 5) / 10 * (x1 - x0)
    d.line((x0, ty, x1, ty), fill=LINE, width=6)
    d.line((X(0), ty - 18, X(0), ty + 18), fill=MUTED, width=2)
    seen: dict[float, int] = {}
    for v in scores:                      # tied scores stack upward so every member is visible
        k = seen.get(v, 0)
        seen[v] = k + 1
        cy = ty - k * 22
        d.ellipse((X(v) - 10, cy - 10, X(v) + 10, cy + 10), fill=(120, 140, 170))
    if mean is not None:
        mx = X(mean)
        top = ty - 22 * (max(seen.values()) - 1) if seen else ty
        d.polygon([(mx - 14, top - 44), (mx + 14, top - 44), (mx, top - 22)], fill=ACCENT)
        label = f"위원회 평균 {mean:+.2f}" + (f" · {stance}" if stance else "")
        d.text((60, max(y + 16, 380)), label, font=F(30), fill=ACCENT)
    d.text((x0 - 20, ty + 26), "-5 경계", font=F(22), fill=MUTED)
    d.text((X(0) - 6, ty + 26), "0", font=F(22), fill=MUTED)
    d.text((x1 - 70, ty + 26), "+5 낙관", font=F(22), fill=MUTED)
    d.text((60, H - 40), "투자 권유 아님 · 공개 저작 기반 프레임워크를 적용한 AI 생성물이며 해당 인물의 견해가 아님 · 데이터: FRED·FactSet",
           font=F(18), fill=MUTED)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, "PNG", optimize=True)
    return True
