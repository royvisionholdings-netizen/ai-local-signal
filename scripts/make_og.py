#!/usr/bin/env python3
"""assets/og-image.png (1200×630) 생성 — v2 오픈그래프/트위터 카드 이미지.
Pretendard 폰트(없으면 시스템 Noto Sans CJK KR)로 그린다.
    python3 scripts/make_og.py
"""
from pathlib import Path
import math
import os

from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "og-image.png"

W, H = 1200, 630
FONT_DIRS = [Path(p) for p in [
    os.environ.get("OG_FONT_DIR", ""),
    "/usr/share/fonts",
    "/usr/local/share/fonts",
] if p]
ALL_FONTS = None


def _all_fonts():
    global ALL_FONTS
    if ALL_FONTS is None:
        files = []
        for d in FONT_DIRS:
            if d.is_dir():
                files += [p for p in d.rglob("*") if p.suffix.lower() in (".ttf", ".otf", ".ttc")]
        ALL_FONTS = files
    return ALL_FONTS
WEIGHTS = {"Black": "Black", "ExtraBold": "ExtraBold", "Bold": "Bold", "SemiBold": "SemiBold", "Medium": "Medium", "Regular": "Regular"}

CREAM = (246, 245, 241)
ACCENT = (231, 163, 119)
CLAY = (224, 138, 84)
DEEP_TOP = (24, 58, 48)
DEEP_BOT = (10, 30, 25)


def find_font(weight: str):
    files = _all_fonts()
    for name in (f"Pretendard-{weight}.ttf", f"NotoSansCJKkr-{weight}.ttf", "NotoSansCJKkr-Regular.ttf", "NotoSansCJK-Regular.ttc"):
        for p in files:
            if p.name == name:
                return str(p)
    raise SystemExit("Korean font not found (set OG_FONT_DIR)")


_fc = {}


def F(weight: str, size: int):
    key = (weight, size)
    if key not in _fc:
        _fc[key] = ImageFont.truetype(find_font(weight), size)
    return _fc[key]


def main():
    # 배경 그라데이션
    img = Image.new("RGB", (W, H))
    px = img.load()
    for y in range(H):
        t = y / (H - 1)
        c = tuple(int(DEEP_TOP[i] * (1 - t) + DEEP_BOT[i] * t) for i in range(3))
        for x in range(W):
            px[x, y] = c
    img = img.convert("RGBA")

    # 레이더 링 (오른쪽 게이지 주변)
    ring = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ring)
    cx, cy = 1010, 200
    for r, a in ((250, 30), (200, 34), (152, 40), (112, 46)):
        rd.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(130, 200, 175, a), width=2)
    # 스윕(부채꼴) 강조
    rd.pieslice([cx - 250, cy - 250, cx + 250, cy + 250], start=-70, end=-20, fill=(130, 200, 175, 16))
    img = Image.alpha_composite(img, ring)

    d = ImageDraw.Draw(img)

    # 상단 배지
    badge = "GenRank.com 개발 트랙 공모전 출품작 · 참가번호 1167"
    d.rounded_rectangle([64, 52, 64 + 520, 52 + 44], radius=22, fill=CLAY + (255,))
    d.text((64 + 22, 52 + 22), badge, font=F("Bold", 19), fill=(255, 255, 255), anchor="lm")

    # 타이틀
    d.text((64, 150), "AI 사장님 레이더", font=F("ExtraBold", 82), fill=CREAM)
    d.text((64, 252), "v2 — 우리 가게 AI 추천 준비도 진단기", font=F("Bold", 40), fill=ACCENT)
    d.text((64, 308), "6문항으로 0~100점 · 오늘 바로 실행할 처방전", font=F("Medium", 27), fill=(226, 232, 228, 235))

    # 핵심 수치 타일
    tiles = [
        ("2,939", "질문 × AI 6곳 (2026-12-27 회차)"),
        ("196.2점", "전국 1위 컴포즈커피"),
        ("89.6%", "AI 답변 출처 인용률"),
        ("33.3%", "제주 1위 언급률 · 128곳 언급"),
    ]
    ty, th, gap = 388, 100, 12
    tw = 250
    tx = 64
    for i, (big, small) in enumerate(tiles):
        x = tx + i * (tw + gap)
        d.rounded_rectangle([x, ty, x + tw, ty + th], radius=16, fill=(24, 54, 45, 220), outline=(90, 130, 115, 120), width=1)
        d.text((x + 18, ty + 14), big, font=F("ExtraBold", 38), fill=CREAM)
        d.text((x + 18, ty + 68), small, font=F("Medium", 15), fill=(200, 214, 207, 220))

    # 하단 출처 배지 + URL
    d.rounded_rectangle([64, 528, 64 + 262, 528 + 54], radius=27, fill=CREAM)
    d.text((64 + 131, 528 + 27), "출처: GenRank.com", font=F("ExtraBold", 24), fill=(18, 40, 33), anchor="mm")
    d.text((344, 555), "royvisionholdings-netizen.github.io/ai-local-signal/", font=F("SemiBold", 21), fill=(214, 224, 219, 230), anchor="lm")

    # 오른쪽 원형 게이지 (0~100)
    gcx, gcy, gr = 1010, 200, 96
    d.arc([gcx - gr, gcy - gr, gcx + gr, gcy + gr], start=135, end=405, fill=(246, 245, 241, 46), width=18)
    d.arc([gcx - gr, gcy - gr, gcx + gr, gcy + gr], start=135, end=350, fill=ACCENT + (255,), width=18)
    d.ellipse([gcx - gr - 14, gcy - gr - 14, gcx + gr + 14, gcy + gr + 14], outline=(246, 245, 241, 34), width=2)
    d.text((gcx, gcy - 12), "0~100", font=F("ExtraBold", 44), fill=CREAM, anchor="mm")
    d.text((gcx, gcy + 30), "AI 추천 준비도", font=F("Bold", 17), fill=(214, 224, 219, 235), anchor="mm")

    # 게이지 아래 라벨
    d.text((gcx, gcy + 142), "진단 → 퀴즈 → 매트릭스 → 처방전", font=F("SemiBold", 17), fill=(200, 214, 207, 215), anchor="mm")

    # 은은한 비네팅
    vig = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    vd = ImageDraw.Draw(vig)
    vd.rectangle([0, 0, W, 8], fill=(0, 0, 0, 60))
    img = Image.alpha_composite(img, vig.filter(ImageFilter.GaussianBlur(6)))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(OUT, "PNG", optimize=True)
    print("wrote", OUT, img.size)


if __name__ == "__main__":
    main()
