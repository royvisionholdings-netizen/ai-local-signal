#!/usr/bin/env python3
"""
AI 사장님 레이더 v4 — 정적 프리렌더(SSR-style) 빌드 스크립트
================================================================
`data/snapshot.json` 을 읽어 JS 없이도(curl 만으로도) 모든 GenRank 데이터가
그대로 읽히는 정적 HTML 을 만든다.

  python3 scripts/build_pages.py

생성물:
  index.html                         메인 대시보드 (진단기 + 퀴즈 + 매트릭스 + 인용출처/처방전 전체 프리렌더)
  cafe/ korean/ hair/ dental/ gym/
  studycafe/ pet/ nail/ index.html   업종별 SEO 랜딩 페이지 (고유 title·description·canonical·OG·JSON-LD)
  jeju/index.html                    제주 전용 SEO 페이지
  brand/<slug>/index.html            핵심 브랜드별 SEO 페이지 8개 (AI별 언급률 비교 + GenRank 원문 딥링크)
  q/<slug>/index.html                핵심 질문별 SEO 페이지 8개 (AI 6곳 실제 답변 + 꼽은 곳 비교)
  sitemap.xml · robots.txt

JS(app.js)는 프리렌더된 DOM 위에서 상호작용(진단 계산, 퀴즈, 업종/지역/탭 전환,
체크리스트 저장, 복사/인쇄)만 이어받는다. JS 가 실패해도 본문 데이터는 그대로 보인다.
"""
from __future__ import annotations

import datetime as _dt
import html
import json
import math
import random
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SNAP_PATH = ROOT / "data" / "snapshot.json"

BASE = "https://royvisionholdings-netizen.github.io/ai-local-signal"
GEN = "https://www.genrank.com"
GR = GEN + "/ko-kr"

CAT_PAGES = [
    ("cafe", "places-cafes"),
    ("korean", "places-dining-korean"),
    ("hair", "services-beauty-hair"),
    ("dental", "services-health-dental"),
    ("gym", "services-fitness-gyms"),
    ("studycafe", "places-study-cafes"),
    ("pet", "services-pets-grooming"),
    ("nail", "services-beauty-nails"),
]
PAGE_OF = {key: slug for slug, key in CAT_PAGES}

# v4: 핵심 브랜드 개별 SEO 페이지 8개 — (URL 슬러그, 업종 key, snapshot.json의 브랜드명)
BRAND_PAGES = [
    ("compose-coffee", "places-cafes", "컴포즈커피"),
    ("coffee-temple", "places-cafes", "커피 템플"),
    ("jaksim", "places-study-cafes", "Jaksim Study Cafe"),
    ("spoany", "services-fitness-gyms", "스포애니"),
    ("juno-hair", "services-beauty-hair", "준오헤어"),
    ("hansot-dosirak", "places-dining-korean", "한솥도시락"),
    ("posh-nail", "services-beauty-nails", "포쉬네일"),
    ("seoul-national-dental", "services-health-dental", "서울대학교치과병원"),
]
BRAND_SLUG_BY_NAME = {name: slug for slug, _key, name in BRAND_PAGES}
BRAND_PAGES_BY_CAT = {}
for _slug, _key, _name in BRAND_PAGES:
    BRAND_PAGES_BY_CAT.setdefault(_key, []).append((_slug, _name))

# v4: 핵심 질문 개별 SEO 페이지 8개 — (URL 슬러그, 업종 key, GenRank 질문 slug)
QUESTION_PAGES = [
    ("cafe-jeju", "places-cafes", "places-cafes--jeju"),
    ("cafes-best-general", "places-cafes", "cafes-best-general"),
    ("study-cafes-best-general", "places-study-cafes", "study-cafes-best-general"),
    ("korean-dining-gukbap", "places-dining-korean", "korean-dining-gukbap"),
    ("beauty-hair-best-barber-shop", "services-beauty-hair", "beauty-hair-best-barber-shop"),
    ("health-dental-best-wisdom-tooth", "services-health-dental", "health-dental-best-wisdom-tooth"),
    ("fitness-gyms-best-female-only", "services-fitness-gyms", "fitness-gyms-best-female-only"),
    ("beauty-nails-best-nail-art", "services-beauty-nails", "beauty-nails-best-nail-art"),
]
Q_SLUG_BY_GR = {(key, gr_slug): slug for slug, key, gr_slug in QUESTION_PAGES}
Q_PAGES_BY_CAT = {}
for _slug, _key, _gr in QUESTION_PAGES:
    Q_PAGES_BY_CAT.setdefault(_key, []).append((_slug, _gr))

TYPE_KO = {
    "portal": "포털·블로그", "social": "SNS·영상", "community": "커뮤니티", "directory": "디렉터리·지도",
    "media": "미디어", "public": "공공·기관", "reference": "레퍼런스", "shopping": "쇼핑", "other": "기타 사이트",
}
TYPE_COLOR = {
    "portal": "#1D3B32", "social": "#356455", "community": "#B8552C", "directory": "#B8914A",
    "media": "#5D7A6E", "public": "#8B9D93", "reference": "#C7A06A", "shopping": "#A33B2E", "other": "#CFCBBE",
}
PLACE_DOMAINS = {"map.naver.com", "place.naver.com", "daangsa.com", "daangn.com", "diningcode.com",
                 "goodoc.co.kr", "modoodoc.com", "siksinhot.com", "cashdoc.me"}

WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"]

snap = json.loads(SNAP_PATH.read_text(encoding="utf-8"))
CATS = snap["categories"]
CAT_BY_KEY = {c["key"]: c for c in CATS}


# =====================================================================
# helpers
# =====================================================================
def esc(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def fmt(n) -> str:
    try:
        return f"{int(n or 0):,}"
    except Exception:
        return "0"


def _jsround(x: float) -> float:
    return math.floor(x + 0.5) if x >= 0 else -math.floor(-x + 0.5)


def pct(a, b) -> float:
    return _jsround(a / b * 1000) / 10 if b else 0


def one(n) -> str:
    return f"{_jsround(n * 10) / 10:.1f}"


def has_batchim(word: str) -> bool:
    s = ""
    for ch in str(word or ""):
        if ch in "()[]":
            continue
        s += ch
    s = s.strip()
    if not s:
        return False
    code = ord(s[-1])
    if 0xAC00 <= code <= 0xD7A3:
        return (code - 0xAC00) % 28 != 0
    return False


def josa(word: str, kind: str) -> str:
    mapping = {"을": "를", "은": "는", "이": "가", "과": "와"}
    return kind if has_batchim(word) else mapping.get(kind, kind)


def weekday(iso: str) -> str:
    try:
        d = _dt.date.fromisoformat(iso)
        return WEEKDAYS[d.weekday()]
    except Exception:
        return ""


def week_label(iso: str) -> str:
    return f"{iso} ({weekday(iso)})" if iso else "—"


def delta_chip(d, prev, hide_flat=False) -> str:
    if prev is None:
        return '<span class="chip-delta new">NEW</span>'
    if d and d > 0:
        return f'<span class="chip-delta up">▲{d}</span>'
    if d and d < 0:
        return f'<span class="chip-delta down">▼{-d}</span>'
    if hide_flat:
        return ""
    return '<span class="chip-delta flat">–</span>'


def seeded_shuffle(arr, seed_str):
    a = list(arr)
    r = random.Random(seed_str)
    for i in range(len(a) - 1, 0, -1):
        j = r.randrange(i + 1)
        a[i], a[j] = a[j], a[i]
    return a


def q(s: str) -> str:
    return urllib.parse.quote(str(s), safe="")


def gr_cat_url(c) -> str:
    return f"{GR}/c/{c['key']}"


def gr_cat_region_url(c, region="jeju") -> str:
    return f"{GR}/c/{c['key']}/r/{region}"


def gr_region_url(region="jeju") -> str:
    return f"{GR}/r/{region}"


def gr_question_url(slug) -> str:
    return f"{GR}/q/{slug}"


def gr_entity_url(slug) -> str:
    return f"{GR}/e/{q(slug)}"


def gr_sources_url() -> str:
    return f"{GR}/sources"


def gr_week_url(c) -> str:
    return f"{GR}/w/{snap['week_start']}/c/{c['key']}"


def has_regional(c) -> bool:
    r = c.get("regional")
    return bool(r and r.get("leaders"))


def is_jeju_cat(c) -> bool:
    return has_regional(c)


def brand_slug_for(name: str):
    return BRAND_SLUG_BY_NAME.get(str(name or ""))


def qpage_slug_for(cat_key: str, gr_slug: str):
    return Q_SLUG_BY_GR.get((cat_key, gr_slug))


def brand_href(depth: int, name: str) -> str:
    slug = brand_slug_for(name)
    return rel(depth, f"brand/{slug}/") if slug else ""


def brand_name_html(name: str, depth: int, cls: str = "") -> str:
    """브랜드명이 개별 페이지 대상이면 내부 링크로, 아니면 그대로 텍스트로 돌려준다."""
    href = brand_href(depth, name)
    if not href:
        return esc(name)
    c_attr = f' class="{esc(cls)}"' if cls else ""
    return f'<a{c_attr} href="{href}">{esc(name)}</a>'


def board_name_html(name: str, depth: int) -> str:
    href = brand_href(depth, name)
    if href:
        return f'<a class="b-name b-link" href="{href}">{esc(name)}</a>'
    return f'<span class="b-name">{esc(name)}</span>'


# =====================================================================
# inline SVG line icons (이모지 대신)
# =====================================================================
_ICON_PATHS = {
    "places-cafes": '<path d="M4 8h13v5a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5V8Z"/><path d="M17 9h1.5a2.5 2.5 0 0 1 0 5H17"/><path d="M8 3v2.2M12 3v2.2"/><path d="M4 21h13"/>',
    "places-dining-korean": '<path d="M3 12h18a9 9 0 0 1-18 0Z"/><path d="M8 12c0-2.6.8-3.8.8-5.4M12 12c0-3.4.8-4.8.8-7.4M16 12c0-2.6.8-3.8.8-5.4"/><path d="M5.5 21h13"/>',
    "services-beauty-hair": '<circle cx="6" cy="6.5" r="2.7"/><circle cx="6" cy="17.5" r="2.7"/><path d="M8.3 8.2 20 17.5M8.3 15.8 20 6.5"/>',
    "services-health-dental": '<path d="M12 5.2c-2-2-5-1.5-6 .5-1 2 0 3.9.5 5.9.7 3 .8 5.9 2 6.9 1 .8 1.5-1 2-3 .3-1.2 1.5-1.2 1.8 0 .5 2 1 3.8 2 3 1.2-1 1.3-3.9 2-6.9.5-2 1.5-3.9.5-5.9-1-2-4-2.5-6-.5-.4.4-.8.4-1.2 0Z"/>',
    "services-fitness-gyms": '<path d="M6.5 6.5v11M3.5 9v6M17.5 6.5v11M20.5 9v6M6.5 12h11"/>',
    "places-study-cafes": '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H19v15H6.5A2.5 2.5 0 0 0 4 20.5v-15Z"/><path d="M4 20.5A2.5 2.5 0 0 1 6.5 18H19v3H6.5A2.5 2.5 0 0 1 4 20.5Z"/><path d="M8 7h7M8 10.5h5"/>',
    "services-pets-grooming": '<circle cx="6.3" cy="10.2" r="1.9"/><circle cx="9.8" cy="6.6" r="1.9"/><circle cx="14.6" cy="6.6" r="1.9"/><circle cx="18" cy="10.2" r="1.9"/><path d="M7.8 16c0-2.5 2-4 4.4-4s4.6 1.5 4.6 4c0 2.2-1.9 3.4-3.5 3.4-.9 0-1-.6-1.5-.6s-.7.6-1.5.6c-1.4 0-2.5-1.2-2.5-3.4Z"/>',
    "services-beauty-nails": '<path d="M8.8 10.2h6.4l1 8.8a1 1 0 0 1-1 1.1H8.8a1 1 0 0 1-1-1.1l1-8.8Z"/><path d="M10 10.2V6.4h4v3.8"/><path d="M11.1 2.8h1.8v3.6h-1.8z"/><path d="M19.5 4.2v2.6M18.2 5.5h2.6"/>',
}


def icon_svg(key: str, cls: str = "ico") -> str:
    body = _ICON_PATHS.get(key, '<circle cx="12" cy="12" r="8"/>')
    return (f'<svg class="{cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{body}</svg>')


# =====================================================================
# shared chrome
# =====================================================================
def rel(depth: int, path: str) -> str:
    return ("../" * depth) + path


def head_block(title: str, description: str, canonical: str, og_image: str, jsonld: list, depth: int,
               og_type: str = "website", extra_head: str = "") -> str:
    ld = "\n".join(
        '  <script type="application/ld+json">' + json.dumps(j, ensure_ascii=False).replace("</", "<\\/") + "</script>"
        for j in jsonld
    )
    return f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(description)}">
  <meta name="theme-color" content="#1D3B32">
  <link rel="canonical" href="{esc(canonical)}">
  <meta property="og:type" content="{og_type}">
  <meta property="og:site_name" content="AI 사장님 레이더">
  <meta property="og:locale" content="ko_KR">
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(description)}">
  <meta property="og:image" content="{esc(og_image)}">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta property="og:url" content="{esc(canonical)}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{esc(title)}">
  <meta name="twitter:description" content="{esc(description)}">
  <meta name="twitter:image" content="{esc(og_image)}">
  <link rel="alternate" hreflang="ko" href="{esc(canonical)}">
  <link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='14' fill='%231D3B32'/%3E%3Ccircle cx='32' cy='32' r='20' fill='none' stroke='%23F6F5F1' stroke-width='3' opacity='.45'/%3E%3Ccircle cx='32' cy='32' r='11' fill='none' stroke='%23F6F5F1' stroke-width='3' opacity='.75'/%3E%3Ccircle cx='32' cy='32' r='4' fill='%23D98A5B'/%3E%3Cpath d='M32 32 L32 12 A20 20 0 0 1 49.3 22' fill='none' stroke='%23F6F5F1' stroke-width='3' stroke-linecap='round'/%3E%3C/svg%3E">
  <link rel="stylesheet" href="{rel(depth, 'styles.css')}">
  {extra_head}
{ld}
</head>"""


def ticker_html(depth: int) -> str:
    return f"""  <div class="ticker">
    <div class="wrap ticker-in">
      <span class="ticker-left">DATA JOURNALISM PROTOTYPE · GenRank.com 개발 트랙 공모전 출품작 (참가번호 1167)</span>
      <span class="ticker-right">출처: GenRank.com <i>·</i> 최신 완료 회차 <b>{esc(week_label(snap['week_start']))}</b></span>
    </div>
  </div>"""


def header_html(depth: int) -> str:
    home = rel(depth, "./")
    collected = str(snap.get("generated_at", ""))[:10]
    return f"""  <header class="site-head">
    <div class="wrap head-in">
      <a class="brand" href="{home}" aria-label="AI 사장님 레이더 홈">
        <svg class="brand-mark" viewBox="0 0 64 64" aria-hidden="true">
          <rect width="64" height="64" rx="15" fill="#1D3B32"/>
          <circle cx="32" cy="32" r="20" fill="none" stroke="#F6F5F1" stroke-width="2.6" opacity=".4"/>
          <circle cx="32" cy="32" r="11" fill="none" stroke="#F6F5F1" stroke-width="2.6" opacity=".72"/>
          <circle cx="32" cy="32" r="4" fill="#D98A5B"/>
          <path d="M32 32 L32 12 A20 20 0 0 1 49.3 22" fill="none" stroke="#F6F5F1" stroke-width="2.6" stroke-linecap="round"/>
        </svg>
        <span class="brand-text">
          <strong>AI 사장님 레이더</strong>
          <span>AI LOCAL SIGNAL · v4</span>
        </span>
      </a>
      <div class="head-right">
        <span class="source-badge" title="모든 수치의 출처 표기">출처: GenRank.com</span>
        <span class="head-note">수집 {esc(collected)} · 방법론 v{esc(snap['methodology_version'])}</span>
      </div>
    </div>
  </header>"""


def subnav_html(depth: int, current: str) -> str:
    """업종별 SEO 페이지 내부 네비게이션 — 실제 URL(<a href="../cafe/">)로 이동."""
    items = [("home", "전체 대시보드", rel(depth, "./"))]
    for slug, key in CAT_PAGES:
        c = CAT_BY_KEY[key]
        items.append((slug, c["label"], rel(depth, f"{slug}/")))
    items.append(("jeju", "제주 우리 동네", rel(depth, "jeju/")))
    links = "".join(
        f'<a href="{href}"{" aria-current=\"page\"" if slug == current else ""}>{esc(label)}</a>'
        for slug, label, href in items
    )
    return f"""  <nav class="subnav" aria-label="업종별 AI 추천 리포트">
    <div class="wrap subnav-in">{links}</div>
  </nav>"""


def footer_html(depth: int) -> str:
    home = rel(depth, "./")
    collected = str(snap.get("generated_at", ""))[:10]
    return f"""  <footer class="site-foot">
    <div class="wrap foot-grid">
      <div>
        <div class="foot-brand">AI 사장님 레이더 <span>AI Local Signal v4</span></div>
        <p>동네 사장님이 “왜 AI는 우리 가게 대신 경쟁사만 추천할까?”를 데이터로 확인하고, 오늘 바로 할 일을 찾도록 만든 정적 웹 프로토타입입니다. GenRank.com 개발 트랙 공모전 출품작(참가번호 1167).</p>
      </div>
      <div>
        <h3>데이터 출처</h3>
        <p><b>출처: GenRank.com</b> — 한국어 인덱스(<code>language=ko</code>), API v2. 최신 완료 회차 {esc(week_label(snap['week_start']))} 기준 스냅샷이며, 측정 주간 데이터는 이후 바뀌지 않습니다. 인용 출처 통계는 전국 기준입니다(지역 인용 API 미제공).</p>
      </div>
      <div>
        <h3>GenRank.com 원문</h3>
        <p>
          <a href="{gr_sources_url()}" target="_blank" rel="noopener noreferrer">AI가 인용한 출처 지수</a> ·
          <a href="{gr_region_url('jeju')}" target="_blank" rel="noopener noreferrer">제주 지역 지수</a> ·
          <a href="{GEN}/methodology" target="_blank" rel="noopener noreferrer">방법론 v{esc(snap['methodology_version'])}</a> ·
          <a href="{GEN}/terms#data-license" target="_blank" rel="noopener noreferrer">데이터 이용 약관</a>
        </p>
        <p>이 페이지는 <code>data/snapshot.json</code> 정적 스냅샷만 읽습니다. API 키는 수집 스크립트에서만 환경변수로 사용되며 브라우저·배포 파일에 포함되지 않습니다.</p>
      </div>
    </div>
    <div class="wrap foot-base">
      <span>© 2026 AI 사장님 레이더 · Prototype v4 · <a href="{home}">홈</a></span>
      <span>Source: GenRank.com · Data collected {esc(collected)} · 방법론 v{esc(snap['methodology_version'])}</span>
    </div>
  </footer>"""


def gr_link(href: str, label: str, cls: str = "gr-link") -> str:
    return (f'<a class="{cls}" href="{esc(href)}" target="_blank" rel="noopener noreferrer">'
            f'{esc(label)} <span aria-hidden="true">↗</span></a>')


# =====================================================================
# QUIZ (tab 01)
# =====================================================================
def quiz_data(c, region: str) -> dict:
    if region == "jeju" and has_regional(c):
        L = c["regional"]["leaders"]
        opts = L[:4]
        return {
            "scope": "jeju",
            "question": f"「{c['regional']['text']}」에서 AI 6곳이 가장 많이 꼽은 가게는?",
            "short_q": c["regional"]["text"],
            "correct": opts[0]["name"],
            "options": [x["name"] for x in opts],
            "leaders": L[:5],
        }
    T = c["rankings"]["top"]
    top4 = T[:4]
    return {
        "scope": "national",
        "question": f"「{c['name']}」에서 AI 6곳이 가장 많이 꼽은 1위는?",
        "short_q": c["name"],
        "correct": top4[0]["name"],
        "options": [x["name"] for x in top4],
        "top": T[:5],
    }


def quiz_share_base(c, region: str) -> str:
    qd = quiz_data(c, region)
    lines = []
    lines.append("AI 사장님 레이더 — " + c["label"] + (" (제주 우리 동네)" if region == "jeju" else ""))
    lines.append("Q. " + (qd["question"] if region == "jeju" else qd["short_q"] + "에서 AI 6곳이 가장 많이 꼽은 1위는?"))
    lines.append("정답 “" + qd["correct"] + "”")
    if region == "national" and has_regional(c):
        lines.append("제주 우리 동네 1위: " + c["regional"]["leaders"][0]["name"])
    if region == "jeju":
        lines.append("전국 1위: " + c["rankings"]["top"][0]["name"])
    return "\n".join(lines)


def quiz_html(c, region: str, depth: int = 0) -> str:
    qd = quiz_data(c, region)
    key = f"{c['key']}|{region}"
    order = seeded_shuffle(qd["options"], f"{key}|{snap['week_start']}|0")
    letters = "ABCD"
    scope_label = "제주 우리 동네" if region == "jeju" else "전국 기준"

    meta = (
        '<div class="p-meta">'
        f'<span class="pill ink">{icon_svg(c["key"])}{esc(c["label"])}</span>'
        f'<span class="pill {"clay" if region == "jeju" else "forest"}">{scope_label}</span>'
        f'<span class="pill">{esc(snap["week_start"])} 회차</span>'
        '</div>'
    )
    head = (
        meta
        + f'<h2 class="quiz-q" id="quizQ-{esc(c["key"])}-{region}">{esc(qd["question"])}</h2>'
        + '<p class="quiz-hint">AI 6곳 = ChatGPT · Claude · Gemini · 구글 AI 개요 · 네이버 AI 브리핑 · 네이버 AI 탭. '
        + ("제주 지역 질문의 최근 4주 응답을 합산했어요." if region == "jeju" else "이번 주 한국어 인덱스 순위 1~4위가 보기로 나옵니다.")
        + '</p>'
    )

    opts = '<div class="opts" role="group" aria-label="1위 맞히기 보기">' + "".join(
        f'<button type="button" class="opt" data-opt="{esc(name)}" '
        f'data-correct="{"1" if name == qd["correct"] else "0"}">'
        f'<span class="letter" aria-hidden="true">{letters[i]}</span><span>{esc(name)}</span></button>'
        for i, name in enumerate(order)
    ) + '</div>'

    if region == "jeju":
        l1 = qd["leaders"][0]
        ok_detail = (f'<b>{l1["trials"]}회</b> 측정 중 <b>{l1["mentions"]}회</b> 언급(언급률 {l1["rate"]}%) · '
                     f'평균 {l1["avg_rank"] if l1.get("avg_rank") is not None else "—"}위.')
    else:
        t1 = qd["top"][0]
        t2 = qd["top"][1] if len(qd["top"]) > 1 else None
        ok_detail = f'GenRank 점수 <b>{esc(one(t1["score"]))}점</b>으로 1위'
        if t2:
            ok_detail += f' · 2위 {esc(t2["name"])}{esc(josa(t2["name"], "과"))} <b>{esc(one(t1["score"] - t2["score"]))}점</b> 차.'
        else:
            ok_detail += "."

    verdict = (
        '<div class="verdict ok" data-verdict="ok" role="status" hidden>'
        '<span class="verdict-icon" aria-hidden="true">✓</span>'
        f'<div><strong>정답! AI 6곳이 가장 많이 꼽은 1위는 ‘{esc(qd["correct"])}’</strong><p>{ok_detail}</p></div></div>'
        '<div class="verdict no" data-verdict="no" role="status" hidden>'
        '<span class="verdict-icon" aria-hidden="true">✕</span>'
        f'<div><strong>아쉬워요 — 1위는 ‘{esc(qd["correct"])}’</strong>'
        '<p>고른 ‘<span data-chosen></span>’<span data-chosen-josa>은</span> 보기 <span data-chosen-rank></span>번째였어요. '
        '오른쪽 순위표에서 1위와의 차이를 확인해 보세요.</p></div></div>'
    )

    stats = (
        '<div class="quiz-stats" aria-label="내 퀴즈 기록">'
        '<span class="qstat"><b data-qstat="correct">0/0</b> 정답</span>'
        '<span class="qstat"><b data-qstat="streak">0</b> 연속 정답</span>'
        '<span class="qstat"><b data-qstat="best">0</b> 최고 연속</span>'
        '<span class="qstat"><b data-qstat="acc">0%</b> 정답률</span>'
        '</div>'
    )

    actions_idle = (
        '<div class="actions" data-actions-idle>'
        '<button type="button" class="btn btn-line btn-sm" data-tab="matrix">건너뛰고 온도차 매트릭스 보기</button>'
        '</div>'
    )
    actions = (
        '<div class="actions" data-actions hidden>'
        '<button type="button" class="btn btn-ink btn-sm" data-share>공유 문구 복사</button>'
        '<button type="button" class="btn btn-primary btn-sm" data-next>다음 업종 도전 →</button>'
        '<button type="button" class="btn btn-line btn-sm" data-tab="matrix">온도차 매트릭스 보기</button>'
        '<button type="button" class="btn btn-line btn-sm" data-retry>다시 풀기</button>'
        '</div>'
    )

    left = '<div class="quiz-main">' + head + opts + verdict + stats + actions_idle + actions + '</div>'

    masked = (
        '<aside class="board" data-board-masked aria-label="정답 공개 전 순위표" hidden>'
        '<div class="board-head"><span class="board-title">이번 주 TOP 5</span>'
        f'<span class="board-sub">{"제주 지역 집계" if region == "jeju" else "전국 순위"}</span></div>'
        '<div class="board-row"><span class="b-rank">?</span><div class="b-main"><span class="b-name" style="filter:blur(5px);opacity:.45">●●●●●●</span></div><span class="b-val">···</span><div class="b-bar"><i style="width:92%"></i></div></div>'
        '<div class="board-row"><span class="b-rank">?</span><div class="b-main"><span class="b-name" style="filter:blur(5px);opacity:.45">●●●●●●</span></div><span class="b-val">···</span><div class="b-bar"><i style="width:78%"></i></div></div>'
        '<div class="board-row"><span class="b-rank">?</span><div class="b-main"><span class="b-name" style="filter:blur(5px);opacity:.45">●●●●●●</span></div><span class="b-val">···</span><div class="b-bar"><i style="width:64%"></i></div></div>'
        '<div class="board-row"><span class="b-rank">?</span><div class="b-main"><span class="b-name" style="filter:blur(5px);opacity:.45">●●●●●●</span></div><span class="b-val">···</span><div class="b-bar"><i style="width:55%"></i></div></div>'
        '<div class="board-row"><span class="b-rank">?</span><div class="b-main"><span class="b-name" style="filter:blur(5px);opacity:.45">●●●●●●</span></div><span class="b-val">···</span><div class="b-bar"><i style="width:41%"></i></div></div>'
        '<p class="footnote">정답을 고르면 이번 주 TOP 5와 지난주 대비 순위 변동(전국)이 열립니다.</p>'
        '</aside>'
    )

    if region == "jeju":
        L = qd["leaders"]
        max_m = max(x["mentions"] for x in L) or 1
        board_raw = (f'<a class="board-raw" href="{esc(gr_cat_region_url(c))}" target="_blank" rel="noopener noreferrer">'
                     'GenRank 원문 <span aria-hidden="true">↗</span></a>')
        rows = "".join(
            f'<div class="board-row{" top" if i == 0 else ""}"><span class="b-rank">{i + 1}</span>'
            f'<div class="b-main">{board_name_html(l["name"], depth)}{board_raw}</div>'
            f'<span class="b-val">{l["mentions"]}/{l["trials"]}회 · {l["rate"]}%</span>'
            f'<div class="b-bar"><i style="width:{max(6, round(l["mentions"] / max_m * 100))}%"></i></div></div>'
            for i, l in enumerate(L)
        )
        revealed = (
            '<aside class="board" data-board-revealed aria-label="제주 지역 TOP 5">'
            '<div class="board-head"><span class="board-title">제주 지역 TOP 5</span>'
            f'<span class="board-sub">{esc(c["regional"]["text"])}</span></div>'
            + rows
            + f'<p class="footnote">GenRank 지역 질문 <a href="{esc(gr_cat_region_url(c))}" target="_blank" rel="noopener noreferrer"><code>{esc(c["regional"]["slug"])}</code> ↗</a>의 최근 4주 셀(모델 6곳 × 4주)을 합산한 자체 집계입니다. 평균 순위는 언급된 답변 기준.</p>'
            '</aside>'
        )
    else:
        top = qd["top"]
        max_s = top[0]["score"] or 1
        rows = "".join(
            f'<div class="board-row{" top" if i == 0 else ""}"><span class="b-rank">{t["rank"]}</span>'
            f'<div class="b-main">{board_name_html(t["name"], depth)}{delta_chip(t.get("delta"), t.get("previous_rank"))}'
            f'<a class="board-raw" href="{esc(gr_entity_url(t.get("slug") or t["name"]))}" target="_blank" rel="noopener noreferrer">'
            'GenRank 원문 <span aria-hidden="true">↗</span></a></div>'
            f'<span class="b-val">{esc(one(t["score"]))}점</span>'
            f'<div class="b-bar"><i style="width:{max(6, round(t["score"] / max_s * 100))}%"></i></div></div>'
            for i, t in enumerate(top)
        )
        revealed = (
            '<aside class="board" data-board-revealed aria-label="전국 TOP 5">'
            f'<div class="board-head"><span class="board-title">이번 주 TOP 5</span>'
            f'<span class="board-sub">{esc(c["rankings"]["week_start"])} 회차 · 전체 {fmt(c["rankings"]["total"])}개</span></div>'
            + rows
            + f'<p class="footnote">GenRank 점수는 AI 6곳의 언급을 가중 합산한 값입니다. ▲▼는 직전 회차({esc(c["rankings"]["previous_week"])}) 대비 순위 변동. '
              + gr_link(gr_cat_url(c), f"GenRank.com ‘{c['name']}’ 순위 원문") + '</p>'
            '</aside>'
        )

    foot = (
        '<p class="footnote">수치 출처: <b>GenRank.com</b> (API v2 · '
        f'{esc(snap["week_start"])} 회차 · 방법론 v{esc(snap["methodology_version"])})'
        + (" · 제주 지역은 지역 질문 셀을 자체 합산" if region == "jeju" else "")
        + ' · 원문: ' + gr_link(gr_cat_url(c), "업종 순위") + ' ' + gr_link(gr_question_url(c["questions"]["feature_slug"]), "대표 질문 결과")
        + '</p>'
    )

    return (
        f'<div class="quiz" data-quiz="{esc(key)}" data-share="{esc(quiz_share_base(c, region))}">'
        '<div class="quiz-layout">' + left + masked + revealed + '</div>' + foot + '</div>'
    )


# =====================================================================
# MATRIX (tab 02)
# =====================================================================
def heat_style(p, maxp) -> str:
    if not p:
        return ""
    ratio = (p / maxp) ** 0.82 if maxp else 0
    alpha = f"{0.08 + 0.85 * ratio:.2f}"
    color = "#F6F5F1" if ratio > 0.56 else "#111214"
    return f"background:rgba(29,59,50,{alpha});color:{color};"


def matrix_model(c, region: str) -> dict:
    surfaces_all = c["matrix"]["surfaces"]
    if region == "jeju":
        reg = c["regional"]
        surfaces = [{"model_id": s["model_id"], "alias": s["alias"], "weight": s["weight"]} for s in surfaces_all]
        idx_of = {m["model_id"]: j for j, m in enumerate(reg["models"])}
        rows = []
        for i, l in enumerate(reg["leaders"]):
            cells = []
            for s in surfaces:
                idx = idx_of.get(s["model_id"], -1)
                mentions = (l["by_model"][idx] if idx >= 0 else 0) or 0
                trials = (l["by_model_trials"][idx] if idx >= 0 else 0) or 0
                cells.append({"alias": s["alias"], "mentions": mentions, "trials": trials, "pct": pct(mentions, trials)})
            rows.append({"rank": i + 1, "name": l["name"], "cells": cells,
                         "mentions": l["mentions"], "trials": l["trials"], "rate": l["rate"], "avg_rank": l["avg_rank"]})
        return {"region": "jeju", "surfaces": surfaces, "rows": rows}

    m = c["matrix"]
    surfaces2 = [{"model_id": s["model_id"], "alias": s["alias"], "weight": s["weight"]} for s in m["surfaces"]]
    rows2 = []
    for r in m["rows"]:
        rows2.append({
            "rank": r["rank"], "name": r["name"],
            "cells": [{"alias": x["alias"], "mentions": x["mentions"], "trials": x["trials"], "pct": x["pct"]} for x in r["cells"]],
            "mentions": r["total_mentions"], "trials": r["total_trials"],
        })
    return {"region": "national", "surfaces": surfaces2, "rows": rows2, "window": m["window"]}


def surface_leaders(c, mm) -> list:
    if mm["region"] == "jeju":
        reg = c["regional"]
        idx_of = {m["model_id"]: j for j, m in enumerate(reg["models"])}
        out = []
        for s in mm["surfaces"]:
            pm = next((p for p in (reg.get("per_model") or []) if p["model_id"] == s["model_id"]), None)
            top = pm["leaders"][0] if pm and pm.get("leaders") else None
            trials = 0
            if top and reg["leaders"]:
                idx = idx_of.get(s["model_id"], 0)
                trials = (reg["leaders"][0]["by_model_trials"] or [])[idx] or 0
            out.append({"model_id": s["model_id"], "alias": s["alias"], "weight": s["weight"],
                        "name": top["name"] if top else "—", "mentions": top["mentions"] if top else 0,
                        "trials": trials, "pct": pct(top["mentions"], trials) if top else 0})
        return out
    out = []
    for si, s in enumerate(mm["surfaces"]):
        best = None
        for r in mm["rows"]:
            cell = r["cells"][si]
            if best is None or cell["mentions"] > best["mentions"]:
                best = {"name": r["name"], "mentions": cell["mentions"], "trials": cell["trials"], "pct": cell["pct"]}
        out.append({"model_id": s["model_id"], "alias": s["alias"], "weight": s["weight"],
                    "name": best["name"] if best else "—", "mentions": best["mentions"] if best else 0,
                    "trials": best["trials"] if best else 0, "pct": best["pct"] if best else 0})
    return out


def matrix_html(c, region: str, depth: int = 0) -> str:
    mm = matrix_model(c, region)
    max_pct = 0
    for r in mm["rows"]:
        for x in r["cells"]:
            if (x["pct"] or 0) > max_pct:
                max_pct = x["pct"]

    sl = surface_leaders(c, mm)
    counts = {}
    for x in sl:
        counts[x["name"]] = counts.get(x["name"], 0) + 1
    ranked_names = sorted(counts.keys(), key=lambda n: -counts[n])
    top_name = ranked_names[0]

    if len(ranked_names) == 1:
        valid = [x for x in mm["rows"][0]["cells"] if x["pct"] is not None]
        hi = sorted(valid, key=lambda x: -x["pct"])[0]
        lo = sorted(valid, key=lambda x: x["pct"])[0]
        insight = (f'AI 6곳 모두 <b>{esc(top_name)}</b>{josa(top_name, "를")} 가장 많이 꼽았습니다. '
                   f'다만 언급률은 <b>{esc(hi["alias"])} {hi["pct"]}%</b> vs <b>{esc(lo["alias"])} {lo["pct"]}%</b>로 갈립니다.')
    else:
        others = [x for x in sl if x["name"] != top_name and x["name"] != "—"]
        other_txt = ", ".join(f'<b>{esc(x["alias"])}</b>{josa(x["alias"], "은")} ‘{esc(x["name"])}’' for x in others)
        last_other = others[-1] if others else None
        insight = (f'AI 6곳 중 <b>{counts[top_name]}곳</b>은 <b>{esc(top_name)}</b>{josa(top_name, "을")} 1순위로 꼽았지만, '
                   + other_txt + (josa(last_other["name"], "을") if last_other else "") + ' 먼저 말했습니다. '
                   '같은 손님도 어느 AI에게 묻느냐에 따라 다른 가게를 추천받습니다.')

    scope_pill = '<span class="pill clay">제주 우리 동네</span>' if region == "jeju" else '<span class="pill forest">전국 기준</span>'
    title_txt = "제주에서 AI 6곳은 누굴 먼저 말할까" if region == "jeju" else "같은 업종, AI 6곳이 각각 누굴 먼저 말할까"
    if region == "jeju":
        desc_txt = (f'제주 지역 질문 <b>「{esc(c["regional"]["text"])}」</b>의 최근 4주 응답에서, 각 AI가 그 가게를 언급한 비율입니다. '
                    f'제주 지역 질문에서는 <b>{c["regional"]["total_entities"]}곳</b>이 언급됐고 1위 <b>{esc(c["regional"]["leaders"][0]["name"])}</b>의 언급률도 '
                    f'<b>{c["regional"]["leaders"][0]["rate"]}%</b>에 그칩니다. 칸 숫자 = 언급률, 작은 숫자 = 해당 AI의 언급 횟수/측정 횟수.')
    else:
        desc_txt = (f'최근 4주({esc(mm["window"]["from_week"])} ~ {esc(mm["window"]["to_week"])}) 동안 각 AI가 이 업종 질문에 답한 횟수 중, '
                    '그 가게를 실제로 언급한 비율입니다. 칸 숫자 = 언급률, 작은 숫자 = 언급/측정 횟수.')

    trials0 = mm["rows"][0]["cells"][0]["trials"] if mm["rows"] and mm["rows"][0]["cells"] else 0
    head = (
        '<div class="p-meta">'
        f'<span class="pill ink">{icon_svg(c["key"])}{esc(c["label"])}</span>{scope_pill}'
        f'<span class="pill">{esc(snap["week_start"])} 회차</span>'
        f'<span class="pill">{"4주 · 6개 AI" if region == "jeju" else f"4주 창 · 측정 {trials0}회"}</span>'
        '</div>'
        f'<h2 class="p-title">{title_txt}</h2>'
        f'<p class="p-desc">{desc_txt}</p>'
        f'<div class="insight">{insight}</div>'
    )

    table_head = (
        '<thead><tr>'
        f'<th class="rowh" scope="col">{"제주 추천 순위" if region == "jeju" else "브랜드 · 순위"}</th>'
        + "".join(f'<th scope="col">{esc(s["alias"])}<small>가중치 {s["weight"]}%</small></th>' for s in mm["surfaces"])
        + '</tr></thead>'
    )

    body_rows = []
    for ri, r in enumerate(mm["rows"]):
        rank_html = (ri + 1) if region == "jeju" else r["rank"]
        extra = ""
        src = None
        if region != "jeju":
            src = next((t for t in c["rankings"]["top"] if t["rank"] == r["rank"]), None)
            if src:
                extra = delta_chip(src.get("delta"), src.get("previous_rank"), True)
        if region == "jeju":
            raw_href, raw_title = gr_cat_region_url(c), "GenRank.com 제주 지역 질문 결과 원문"
        elif src:
            raw_href, raw_title = gr_entity_url(src.get("slug") or r["name"]), f"GenRank.com ‘{r['name']}’ 업체 원문"
        else:
            raw_href, raw_title = gr_cat_url(c), f"GenRank.com ‘{c['name']}’ 순위 원문"
        raw_link = (f'<a class="row-raw" href="{esc(raw_href)}" target="_blank" rel="noopener noreferrer" '
                    f'title="{esc(raw_title)}">GenRank 원문 <span aria-hidden="true">↗</span></a>')
        cells_html = []
        for x in r["cells"]:
            p = x["pct"] if x["pct"] is not None else 0
            style = heat_style(p, max_pct) if p > 0 else ""
            style_attr = f' style="{style}"' if style else ""
            cells_html.append(
                f'<td class="cell{" is-zero" if p <= 0 else ""}"{style_attr} title="{esc(x["alias"] + ": " + str(x["trials"]) + "회 중 " + str(x["mentions"]) + "회 언급")}">'
                f'<b>{f"{round(p)}%" if p > 0 else "0%"}</b><small>{x["mentions"]}/{x["trials"]}</small></td>'
            )
        rh_name = brand_name_html(r["name"], depth, "rh-name rh-link")
        body_rows.append(
            f'<tr><th class="rowh" scope="row"><div class="rh"><span class="rh-rank">{rank_html}</span>'
            f'<div class="rh-body"><span class="rh-name-wrap">{rh_name}</span>{extra}{raw_link}</div></div></th>'
            + "".join(cells_html) + '</tr>'
        )
    table_body = '<tbody>' + "".join(body_rows) + '</tbody>'

    table = (
        '<div class="matrix-wrap" tabindex="0" role="region" aria-label="AI 6곳 언급률 매트릭스 (좌우로 스크롤)">'
        f'<table class="matrix">{table_head}{table_body}</table></div>'
        f'<div class="legend"><span>언급률 낮음</span><span class="legend-bar" aria-hidden="true"></span>'
        f'<span>높음 · 이 표 최대 {round(max_pct)}%</span><span class="scroll-hint">← 좌우로 밀어 AI 6곳 보기 →</span>'
        f'<span>· {"모델별 4주 언급 횟수 기준" if region == "jeju" else "4주 누적 측정 기준"} · 출처: GenRank.com</span></div>'
    )

    max_p = max((x["pct"] or 0) for x in sl) or 1
    strip = (
        '<div class="sub-rule"><h3 class="h3">AI 6곳이 각각 가장 많이 꼽은 가게</h3>'
        f'<small>{"제주 지역 질문" if region == "jeju" else "전국"} · 최근 4주 · 가중치 순</small></div>'
        '<div class="ai-top-strip">' + "".join(
            f'<div class="ai-card"><div class="ai-name">{esc(x["alias"])}<span>가중치 {x["weight"]}%</span></div>'
            f'<strong>{esc(x["name"])}</strong>'
            f'<small>{x["trials"]}회 중 {x["mentions"]}회 언급 · {x["pct"]}%</small>'
            f'<div class="ai-weight"><i style="width:{round((x["pct"] or 0) / max_p * 100)}%"></i></div></div>'
            for x in sl
        ) + '</div>'
    )

    gaps = ""
    if mm["rows"]:
        cells = [x for x in mm["rows"][0]["cells"] if x["pct"] is not None]
        if cells:
            hi2 = sorted(cells, key=lambda x: -x["pct"])[0]
            lo2 = sorted(cells, key=lambda x: x["pct"])[0]
            ratio = (hi2["pct"] / lo2["pct"]) if lo2["pct"] > 0 else None
            gaps += (
                f'<div class="gap-card"><small>가장 큰 온도차</small><strong>{esc(mm["rows"][0]["name"])}</strong>'
                f'<p>{esc(hi2["alias"])} {hi2["pct"]}% vs {esc(lo2["alias"])} {lo2["pct"]}%'
                + (f' — 약 {one(ratio)}배 차이' if ratio else ' — 한쪽은 거의 언급하지 않음') + '.</p></div>'
            )
    if region != "jeju":
        movers = sorted([t for t in c["rankings"]["top"] if t.get("delta") and t["delta"] > 0],
                        key=lambda t: -t["delta"])
        if movers:
            mv = movers[0]
            gaps += (f'<div class="gap-card"><small>이번 주 최고 상승</small><strong>{esc(mv["name"])} ▲{mv["delta"]}</strong>'
                     f'<p>{mv["previous_rank"]}위 → {mv["rank"]}위 ({esc(c["rankings"]["week_start"])} 회차). AI 답변 변화가 순위에 바로 반영됩니다.</p></div>')
        else:
            gaps += (f'<div class="gap-card"><small>이번 주 순위 변동</small><strong>TOP 10 변동 없음</strong>'
                     f'<p>{esc(c["rankings"]["week_start"])} 회차는 상위 10개 브랜드 순위가 직전 주와 같았습니다.</p></div>')
        news = [t for t in c["rankings"]["top"] if t.get("previous_rank") is None]
        if news:
            gaps += (f'<div class="gap-card"><small>새로 진입</small><strong>{esc(news[0]["name"])}</strong>'
                     f'<p>이번 회차에 TOP 10에 새로 이름을 올렸습니다({news[0]["rank"]}위, {esc(one(news[0]["score"]))}점).</p></div>')
    gap_html = f'<div class="gap-grid">{gaps}</div>' if gaps else ""

    if region == "jeju":
        links = (gr_link(gr_cat_region_url(c), f"GenRank.com ‘제주 {c['name']}’ 지역 순위 원문") + " "
                 + gr_link(gr_region_url("jeju"), "GenRank.com 제주 지역 지수"))
    else:
        links = (gr_link(gr_cat_url(c), f"GenRank.com ‘{c['name']}’ 순위·매트릭스 원문") + " "
                 + (gr_link(gr_cat_region_url(c), "제주 지역 결과 원문") if has_regional(c) else ""))

    foot = (
        f'<p class="footnote">출처: <b>GenRank.com</b> — '
        + ('지역 질문 결과(셀 집계) · 언급률 = 4주 언급 횟수 ÷ 측정 횟수. 전국 순위·인용 통계는 전국 인덱스 기준입니다.'
           if region == "jeju" else
           '카테고리 매트릭스 API(언급 수/측정 수, 최근 4주) · 가중치는 GenRank 가중치(%)를 그대로 표기.')
        + ' · ' + links + '</p>'
    )

    return head + table + strip + gap_html + foot


# =====================================================================
# REPORT (tab 03) — 인용 출처 & 사장님 처방전 & 실제 AI 답변
# =====================================================================
def prescription(c) -> list:
    items = []
    doms = c["citations"]["domains"] or []
    d = lambda name: next((x for x in doms if x["domain"] == name), None)
    types = c["citations"]["types"] or []
    t = lambda k: next((x["responses"] for x in types if x["type"] == k), 0)
    portal_type = t("portal")
    other_type = t("other")
    directory_type = t("directory")
    social_type = t("social")

    blog = d("blog.naver.com")
    items.append({
        "id": "portal",
        "title": "네이버 블로그·포털에 ‘우리 가게 소개 글’을 꾸준히 남겨라",
        "why": (f'이번 주 이 업종 답변에서 <b>blog.naver.com</b>이 {blog["responses"]}개 답변에 인용돼 최상위 출처였어요.'
                if blog else 'AI는 포털·블로그 글을 자주 근거로 삼습니다.')
               + (f' 포털·블로그 유형 전체로는 {portal_type}개 답변에 인용됐습니다.' if portal_type else ''),
        "todo": [
            "‘지역명 + 업종 + 상황’ 키워드로 우리 가게 소개 글을 월 2회 이상 작성",
            "첫 문단에 상호·주소·대표 메뉴·가격을 글자로 또렷하게 적기 (사진만 넣지 않기)",
            "영업시간·주차·예약 방법을 표로 정리해 올리기",
        ],
    })

    top_names = ", ".join(x["domain"] for x in doms[:3])
    items.append({
        "id": "official",
        "title": "공식 홈페이지에 ‘AI가 읽을 수 있는 사실 정보’를 한 장으로 정리해라",
        "why": (f'유형별로는 ‘기타 사이트’가 {other_type}개 답변에 인용돼 가장 많았고, 여기에 브랜드 공식 홈페이지·업종 정보 사이트가 포함됩니다. '
                if other_type else '')
               + (f'인용 상위 도메인은 {esc(top_names)} 등이에요.' if top_names else ''),
        "todo": [
            "메뉴·가격표·영업시간·주차·위치를 이미지 대신 텍스트(표)로 명시",
            "자주 묻는 질문(FAQ) 5개를 Q&A 문장으로 작성",
            "상호·업종·지역명을 페이지 제목과 소개 첫 줄에 넣기",
        ],
    })

    list_names = ", ".join(x["domain"] for x in doms[1:4])
    items.append({
        "id": "list",
        "title": "AI가 인용하는 ‘목록·지도·리뷰’에 우리 가게를 올려라",
        "why": ((f'디렉터리·지도 유형 출처가 {directory_type}개 답변에 인용됐고, SNS·영상 유형은 {social_type}개 답변이었습니다. '
                 if directory_type else (f'SNS·영상 유형 출처가 {social_type}개 답변에 인용됐습니다. ' if social_type else ''))
                + (f'{esc(list_names)} 같은 페이지도 근거로 쓰였어요.' if list_names else '')),
        "todo": [
            "네이버 플레이스·지도 정보(카테고리·영업시간·사진·예약)를 최신 상태로 정비",
            "지역 ‘베스트 리스트’ 기사·커뮤니티 추천 글에 자연스럽게 등장할 소재 만들기",
            "인스타그램·유튜브·지역 커뮤니티에 상호와 동네 이름을 함께 노출",
        ],
    })

    if has_regional(c):
        r = c["regional"]
        l1 = r["leaders"][0]
        items.append({
            "id": "local",
            "title": "제주 지역 질문을 겨냥해 동네 이름을 콘텐츠에 심어라",
            "why": (f'제주 지역 질문 <b>「{esc(r["text"])}」</b>에서 AI는 최근 4주 동안 {r["total_entities"]}곳을 언급했지만, '
                    f'1위 ‘{esc(l1["name"])}’의 언급률도 <b>{l1["rate"]}%</b>였어요. 과반이 비어 있다는 뜻이라 기회가 큽니다.'),
            "todo": [
                "글 제목과 첫 줄에 ‘제주’ 또는 가까운 동네 이름을 반드시 넣기",
                f"‘제주 {c['label']} 추천’ 같은 지역 질문에 답하는 소개 페이지 만들기",
                "지역 축제·계절 상품과 우리 가게를 묶은 글 쓰기",
            ],
        })
    else:
        items.append({
            "id": "local",
            "title": "동네 이름을 붙인 질문을 겨냥해 지역 페이지를 만들어라",
            "why": ("AI는 질문에 지역명이 없으면 “어느 지역에서 찾으세요?”라고 되묻거나 전국 브랜드만 나열하곤 합니다. "
                    "(이 업종은 제주 지역 측정 데이터가 없어요.)"),
            "todo": [
                "상호·주소와 함께 ‘동네 이름 + 업종’ 키워드 페이지 만들기",
                "지역 질문에 답하는 짧은 FAQ 글 올리기",
            ],
        })

    ask_models = [a for a in (c["feature"]["answers"] if c.get("feature") else []) if a.get("asks_region")]
    if ask_models:
        items.append({
            "id": "region-word",
            "title": "AI가 “어느 지역?”이라고 되물을 때 답할 근거를 미리 깔아라",
            "why": (f'실제 질문 <b>「{esc(c["feature"]["text"])}」</b>에 <b>' + ", ".join(esc(a["alias"]) for a in ask_models)
                    + '</b>가 “어느 지역에서 찾으세요?”라고 되물었습니다. 지역명이 없으면 AI는 추천을 미룹니다.'),
            "todo": [
                "모든 소개 글·프로필 첫 줄에 ‘제주 ○○동’처럼 지역명 명시",
                "홈페이지 제목·소개 문구에 지역명과 상호를 함께 쓰기",
                "리뷰 답글에도 지역명·상호를 자연스럽게 반복",
            ],
        })

    qs = c["questions"]["list"] or []
    other_q = next((x for x in qs if x["slug"] != c["questions"]["feature_slug"]
                    and x.get("intent") in ("transactional", "compare", "choose")), None)
    if other_q is None:
        other_q = next((x for x in qs if x["slug"] != c["questions"]["feature_slug"]), None)
    if other_q:
        items.append({
            "id": "question",
            "title": f"‘{other_q['text']}’ — 손님이 AI에 묻는 문장을 그대로 페이지 제목으로 써라",
            "why": (f'AI에게 실제로 던지는 질문이 이 업종에서 ‘{esc(c["name"])}’ 카테고리에만 {c["category_questions"]}개 측정됐어요. '
                    '질문과 같은 문장을 제목·소제목으로 쓰면 인용될 확률이 높아집니다.'),
            "todo": [
                f"‘{other_q['text']}’ 문장을 소제목으로 한 답변 글·FAQ 작성",
                "가격·주차·예약·대기시간을 숫자로 명확히 적기",
            ],
        })

    return items[:6]


def answer_card_html(a, regional=False) -> str:
    excerpt = a.get("excerpt") or ""
    long = len(excerpt) > 170
    ents = a.get("entities") or []
    ent_tags = "".join(f'<span class="tag">{esc(n)}</span>' for n in ents[:4])
    if len(ents) > 4:
        ent_tags += f'<span class="tag more">+{len(ents) - 4}</span>'
    dom_tags = "".join(f'<span class="tag domain">{esc(dm)}</span>' for dm in (a.get("domains") or []))
    if regional:
        return (f'<article class="ans-card"><div class="ans-head"><span class="ans-alias">{esc(a["alias"])}</span></div>'
                f'<p class="ans-excerpt">{esc(excerpt)}</p></article>')
    ask_badge = '<span class="badge-ask">지역을 되묻는 답변</span>' if a.get("asks_region") else ""
    ent_row = ""
    if ents:
        ent_row = f'<div class="ans-tags"><span class="tag-label">꼽은 곳</span>{ent_tags}</div>'
    elif a.get("asks_region"):
        ent_row = '<div class="ans-tags"><span class="tag-label">꼽은 곳</span><span class="tag more">지역을 되묻느라 특정 가게를 꼽지 않음</span></div>'
    dom_row = f'<div class="ans-tags"><span class="tag-label">인용</span>{dom_tags}</div>' if dom_tags else ""
    more_btn = '<button type="button" class="ans-more" data-expand hidden>펼치기 ▾</button>' if long else ""
    return (
        f'<article class="ans-card"><div class="ans-head"><span class="ans-alias">{esc(a["alias"])}</span>'
        f'<span class="ans-model">{esc(a.get("name") or "")}</span>{ask_badge}</div>'
        f'<p class="ans-excerpt{" is-clamped" if long else ""}">{esc(excerpt)}</p>{more_btn}'
        f'{ent_row}{dom_row}</article>'
    )


OFFICIAL_LINKS = [
    ("https://smartplace.naver.com/", "네이버 스마트플레이스"),
    ("https://blog.naver.com/", "네이버 블로그"),
    ("https://section.blog.naver.com/", "네이버 블로그 글쓰기"),
]


def exec_links_html() -> str:
    links = "".join(
        f'<a href="{esc(href)}" target="_blank" rel="noopener noreferrer">{esc(label)} <span aria-hidden="true">↗</span></a>'
        for href, label in OFFICIAL_LINKS
    )
    return f'<div class="exec-links" aria-label="공식 실행 바로가기">{links}</div>'


def tpl_buttons_html(cat_key: str = "", dark: bool = False) -> str:
    cat_attr = f' data-tpl-cat="{esc(cat_key)}"' if cat_key else ""
    cls = "btn btn-line btn-sm"
    return (
        '<div class="tpl-btns" aria-label="바로 복사용 실전 템플릿">'
        f'<button type="button" class="{cls}" data-copy-tpl="blog"{cat_attr}>블로그 제목 3개 복사</button>'
        f'<button type="button" class="{cls}" data-copy-tpl="smartplace"{cat_attr}>스마트플레이스 소개글 복사</button>'
        f'<button type="button" class="{cls}" data-copy-tpl="faq"{cat_attr}>FAQ 5개 복사</button>'
        '</div>'
    )


def rx_tools_html(c) -> str:
    """처방전 카드 바로 아래: 업종·지역 자동 치환 템플릿 복사 버튼 + 공식 실행 링크."""
    return (
        '<div class="rx-tools" id="rxTools-' + esc(c["key"]) + '">'
        '<div class="rx-tools-head"><strong>오늘 바로 이어서 실행하기</strong>'
        '<small>업종·지역이 자동으로 바뀌어 복사됩니다. [ ] 부분만 우리 가게 정보로 바꿔 붙여넣으세요.</small></div>'
        + tpl_buttons_html(c["key"]) + exec_links_html()
        + '</div>'
    )


def make_templates(c, use_jeju: bool, feat_text: str) -> dict:
    """진단기·처방전의 ‘바로 복사’ 버튼이 복사할 실전 템플릿(업종·지역 자동 치환)."""
    region = "제주" if use_jeju else "우리 동네"
    label = c["label"]
    top1 = c["rankings"]["top"][0]
    if use_jeju and has_regional(c):
        jl = c["regional"]["leaders"][0]
        rival = f"제주 1위 {jl['name']} (언급률 {jl['rate']}%)"
    else:
        rival = f"전국 1위 {top1['name']} ({one(top1['score'])}점)"
    hint = "" if use_jeju else "\n(‘우리 동네’는 실제 동네 이름(예: 조천읍)으로 바꿔 쓰세요)"
    blog_titles = "\n".join([
        f"1. {region} {label} 추천 — {top1['name']} 말고 현지인이 다시 찾는 우리 가게",
        f"2. {region} {label} 가격·주차·영업시간 총정리 (방문 전 체크리스트)",
        f"3. ‘{feat_text}’ — {region} {label} 고를 때 꼭 보는 기준 5가지",
    ]) + hint
    smartplace = (
        f"[{label} · {region}] [상호를 입력하세요]\n\n"
        f"{region}에서 {label}{josa(label, '을')} 찾으신다면 [동네 이름]의 [상호]{josa('[상호]', '를')} 추천합니다. "
        "[대표 메뉴·서비스]로 [한 줄 강점]을 드리는 곳입니다.\n\n"
        f"- 주소: {region} [도로명 주소]\n"
        "- 영업시간: [매일 00:00~00:00 · 브레이크타임 없음]\n"
        "- 주차: [가게 앞 00대 / 인근 공영주차장]\n"
        "- 예약: [전화 / 네이버 예약 / 카카오톡 채널]\n"
        "- 대표 메뉴: [메뉴명 00,000원 · 시그니처 00,000원]\n\n"
        f"AI에게 ‘{feat_text}’라고 물었을 때 답이 되도록 상호·주소·메뉴·가격·영업시간을 글로 또렷하게 적었습니다."
        + hint
    )
    faq = (
        f"Q1. {region} {label} 어디가 좋을까요?\n"
        "A1. [동네 이름]의 [상호]입니다. [대표 메뉴·서비스]와 위치·주차·영업시간을 아래에 정리했습니다.\n\n"
        f"Q2. {feat_text}\n"
        f"A2. [상호]{josa('[상호]', '는')} {region} [동네 이름]에서 [강점]을 제공합니다. 가격은 [00,000원], 예약은 [방법]으로 할 수 있습니다.\n\n"
        "Q3. 주차와 영업시간은 어떻게 되나요?\n"
        "A3. [매일 00:00~00:00] 영업하며, 주차는 [가능/불가]입니다. 브레이크타임은 [없음/00:00~00:00]입니다.\n\n"
        "Q4. 예약 없이 방문해도 되나요?\n"
        "A4. [예약 불필요 / 전화 예약 권장]입니다. 평균 대기 시간은 [00분] 정도입니다.\n\n"
        "Q5. 대표 메뉴와 가격은 얼마인가요?\n"
        "A5. [대표 메뉴] [00,000원], [두 번째 메뉴] [00,000원]입니다."
        + hint
    )
    return {
        "regionWord": region,
        "rival": rival,
        "blogTitles": blog_titles,
        "smartplace": smartplace,
        "faq": faq,
    }


def report_html(c, interactive: bool = False, depth: int = 0) -> str:
    cit = c["citations"]
    answers = cit.get("answers") or []
    doms = cit.get("domains") or []
    types = cit.get("types") or []

    sum_answers = sum(a.get("answers", 0) for a in answers)
    sum_cited = sum(a.get("cited_answers", 0) for a in answers)
    cite_rate = pct(sum_cited, sum_answers)
    max_resp = max((d.get("responses", 0) for d in doms), default=1) or 1

    meta = (
        '<div class="p-meta">'
        f'<span class="pill ink">{icon_svg(c["key"])}{esc(c["label"])}</span>'
        '<span class="pill forest">인용 출처 · 전국 기준</span>'
        f'<span class="pill">{esc(cit.get("week_start") or snap["week_start"])} 회차</span>'
        f'<span class="pill">방법론 v{esc(snap["methodology_version"])}</span>'
        '</div>'
    )
    head = (
        meta
        + '<h2 class="p-title">AI는 어떤 출처를 보고 우리 가게를 추천할까</h2>'
        + ('<p class="p-desc">GenRank가 이 업종 질문의 AI 답변에서 실제로 인용된 출처를 모았습니다. '
           '<b>손님이 묻기 전에 AI가 읽을 글</b>을 어디에 둬야 하는지, 그리고 오늘 바로 할 일을 처방전으로 정리했습니다. '
           f'이 업종 AI 답변의 출처 인용률은 <b>{cite_rate}%</b>입니다.</p>')
    )

    dom_rows = []
    for i, d in enumerate(doms):
        w = max(4, round((d.get("responses", 0) or 0) / max_resp * 100))
        urls = []
        for u in (d.get("urls") or []):
            url = u.get("url") or ""
            if not url.startswith("http"):
                continue
            label = (u.get("title") or "").strip() or url
            if len(label) > 64:
                label = label[:62] + "…"
            urls.append(f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(label)} <span aria-hidden="true">↗</span></a>')
        dom_rows.append(
            '<div class="dom-row">'
            f'<div class="dom-head"><span class="dom-rank">{i + 1:02d}</span>'
            f'<strong class="dom-name">{esc(d["domain"])}</strong>'
            f'<span class="type-chip">{esc(TYPE_KO.get(d.get("type"), d.get("type") or "기타"))}</span>'
            f'<span class="dom-count">{d.get("responses", 0)}개 답변 · {d.get("models", 0)}/6 AI</span></div>'
            f'<div class="dom-bar"><i style="width:{w}%"></i></div>'
            + (f'<div class="dom-urls">{"".join(urls)}</div>' if urls else "")
            + '</div>'
        )
    dom_html = "".join(dom_rows) or '<p class="footnote">이번 주 인용 데이터가 없습니다.</p>'

    cite_block = (
        f'<div class="sub-rule"><h3 class="h3">AI가 실제로 인용한 출처 TOP {len(doms)}</h3>'
        f'<small>{esc(cit.get("week_start") or snap["week_start"])} 회차 · 전국 기준 · 도메인별 답변 수 · '
        + gr_link(gr_sources_url(), "GenRank.com 출처 지수 전체 보기") + '</small></div>'
        '<div class="r-top"><div class="dom-list">' + dom_html + '</div>'
        '<div class="r-side">' + side_boxes(answers, types, cite_rate, sum_cited, sum_answers) + '</div></div>'
    )

    rx = prescription(c)
    rx_rows = []
    for i, it in enumerate(rx):
        rx_rows.append(
            f'<label class="rx-item"><input type="checkbox" class="rx-check" data-rx="{esc(it["id"])}" '
            f'aria-label="{esc(it["title"] + " 완료 체크")}">'
            f'<div class="rx-body"><div class="rx-title">{i + 1}. {esc(it["title"])}</div>'
            f'<div class="rx-why">{it["why"]}</div>'
            '<ul class="rx-todo">' + "".join(f"<li>{esc(x)}</li>" for x in it["todo"]) + '</ul></div></label>'
        )
    copy_btn = '<button type="button" class="btn btn-line btn-sm" data-copy-rx hidden>처방전 복사</button>' if interactive else ""
    rx_block = (
        '<div class="sub-rule"><div class="rx-head" style="width:100%">'
        f'<h3 class="h3">사장님 처방전 — 이번 주 데이터로 뽑은 {len(rx)}가지</h3>'
        '<div class="rx-progress"><span class="bar"><i data-rx-bar style="width:0%"></i></span>'
        f'<span><b data-rx-pct>0%</b> · <b data-rx-done>0</b>/<span data-rx-total>{len(rx)}</span> 완료</span>{copy_btn}</div></div></div>'
        '<div class="rx-list">' + "".join(rx_rows) + '</div>'
        + (rx_tools_html(c) if interactive else "")
    )

    feat = c.get("feature")
    ans_block = ""
    if feat:
        ans_block = (
            '<div class="sub-rule"><h3 class="h3">AI 6곳은 실제로 이렇게 답했습니다</h3>'
            f'<small>GenRank 질문 결과 · {esc(feat.get("week_start") or snap["week_start"])} 회차 · '
            + gr_link(gr_question_url(feat["slug"]), f'질문 원문 /q/{feat["slug"]}') + '</small></div>'
            f'<div class="ans-q"><span class="q-label">실제 질문</span><strong>「{esc(feat["text"])}」</strong></div>'
            '<div class="ans-grid">' + "".join(answer_card_html(a) for a in feat["answers"]) + '</div>'
            '<p class="footnote">답변 원문은 GenRank <code>/questions/{slug}/results</code> 응답을 780자 이내로 요약한 것입니다. '
            '‘지역을 되묻는 답변’은 지역명 없이 질문하면 AI가 “어느 지역에서 찾으세요?”라고 답한 경우예요. '
            + gr_link(gr_question_url(feat["slug"]), f'GenRank.com 「{feat["text"]}」 결과 원문') + '</p>'
        )

    reg_block = ""
    if has_regional(c) and c["regional"].get("answers"):
        reg = c["regional"]
        reg_block = (
            '<div class="reg-block"><div class="reg-head"><h4>우리 동네(제주) 질문엔 AI가 이렇게 답했습니다</h4>'
            f'<small>「{esc(reg["text"])}」 · 지역 응답 6개 · {esc(reg.get("week_start") or snap["week_start"])}</small></div>'
            '<div class="ans-grid reg">' + "".join(answer_card_html(a, regional=True) for a in reg["answers"]) + '</div>'
            f'<p class="footnote">제주 지역 질문은 GenRank 지역 인덱스의 셀(모델별 4주 언급)을 집계했습니다. 제주에서 가장 많이 언급된 가게는 '
            f'<b>{esc(reg["leaders"][0]["name"])}</b> ({reg["leaders"][0]["mentions"]}/{reg["leaders"][0]["trials"]}회 · {reg["leaders"][0]["rate"]}%) — '
            + gr_link(gr_cat_region_url(c), f'GenRank.com 제주 {c["name"]} 지역 결과 원문')
            + (f' · 질문 전용 리포트: <a href="{rel(depth, "q/" + qp + "/")}">「{esc(reg["text"])}」 질문별 페이지 →</a>'
               if (qp := qpage_slug_for(c["key"], reg["slug"])) else '')
            + '</p></div>'
        )

    q_list = c["questions"]["list"] or []
    q_items = []
    for x in q_list:
        qp = qpage_slug_for(c["key"], x["slug"])
        if qp:
            q_items.append(
                f'<li><a class="qlink-main" href="{rel(depth, "q/" + qp + "/")}">'
                f'<strong>「{esc(x["text"])}」</strong>'
                f'<span>질문 전용 리포트 (AI 6곳 답변·꼽은 곳 비교) · GenRank 질문 점수 {x.get("score", 0)}</span></a>'
                f'<a class="row-raw qlink-raw" href="{esc(gr_question_url(x["slug"]))}" target="_blank" rel="noopener noreferrer" '
                f'title="GenRank.com 질문 원문">GenRank 원문 <span aria-hidden="true">↗</span></a></li>'
            )
        else:
            q_items.append(
                f'<li><a href="{esc(gr_question_url(x["slug"]))}" target="_blank" rel="noopener noreferrer">'
                f'<strong>「{esc(x["text"])}」</strong>'
                f'<span>GenRank 질문 점수 {x.get("score", 0)} · 원문 /q/{esc(x["slug"])} <i aria-hidden="true">↗</i></span></a></li>'
            )
    q_block = (
        '<div class="sub-rule"><h3 class="h3">손님이 AI에 실제로 묻는 질문</h3>'
        f'<small>이 업종에만 {c["category_questions"]}개 · 지역 질문 {c["category_regional_questions"]}개 측정 · '
        + gr_link(gr_cat_url(c), f'GenRank.com ‘{c["name"]}’ 질문 전체') + '</small></div>'
        '<ul class="qlinks">' + "".join(q_items) + '</ul>'
    )

    foot = (
        '<p class="footnote">출처: <b>GenRank.com</b> (API v2 · '
        f'{esc(snap["week_start"])} 회차 · 방법론 v{esc(snap["methodology_version"])}) · '
        '인용 출처 통계는 전국 인덱스 기준이며 지역별 인용은 API에서 제공하지 않습니다. · '
        + gr_link(gr_sources_url(), "출처 지수 원문") + ' ' + gr_link(gr_cat_url(c), "업종 순위 원문") + '</p>'
    )

    return head + cite_block + rx_block + ans_block + reg_block + q_block + foot


def side_boxes(answers, types, cite_rate, sum_cited, sum_answers) -> str:
    type_total = sum((x.get("responses", 0) or 0) for x in types) or 1
    type_bar = "".join(
        f'<i style="width:{max(2, (x["responses"] / type_total * 100)):.1f}%;background:{TYPE_COLOR.get(x["type"], "#CFCBBE")}" '
        f'title="{esc((TYPE_KO.get(x["type"], x["type"]) + " " + str(x["responses"])))}"></i>'
        for x in types
    )
    type_legend = "".join(
        f'<li><span class="dot" style="background:{TYPE_COLOR.get(x["type"], "#CFCBBE")}"></span>'
        f'{esc(TYPE_KO.get(x["type"], x["type"]))} <b>{x["responses"]}개 답변</b> '
        f'<small>{round(x["responses"] / type_total * 100)}%</small></li>'
        for x in types
    )
    answer_rows = "".join(
        f'<div class="cite-row"><div class="cite-top"><span class="cite-alias">{esc(a["alias"])}</span>'
        f'<span class="cite-pct">{a["cited_answers"]}/{a["answers"]} 답변 · {pct(a["cited_answers"], a["answers"])}%</span></div>'
        f'<div class="cite-bar"><i style="width:{pct(a["cited_answers"], a["answers"])}%"></i></div></div>'
        for a in answers
    )
    return (
        '<div class="side-box"><h3>이 업종 AI 답변의 출처 인용률</h3>'
        f'<div class="rate-big"><strong>{cite_rate}%</strong><span>{sum_cited}/{sum_answers} 답변</span></div>'
        f'<p>AI 답변 {sum_answers}개 중 {sum_cited}개가 출처를 달았습니다. 출처가 없는 답변은 {sum_answers - sum_cited}개.</p>'
        f'<div class="cite-list">{answer_rows}</div></div>'
        '<div class="side-box"><h3>출처 유형별 비중</h3>'
        f'<div class="type-bar" aria-hidden="true">{type_bar}</div>'
        f'<ul class="type-legend">{type_legend}</ul>'
        '<p style="margin-top:10px;font-size:11.5px;color:var(--muted)">‘기타 사이트’에는 브랜드 공식 홈페이지와 업종 정보 사이트가 주로 잡힙니다.</p></div>'
    )


# =====================================================================
# 준비도 진단기 (READINESS DIAGNOSTIC)
# =====================================================================
DIAG_DEFS = [
    ("blog", "네이버 블로그에 우리 가게 소개 글·후기를 꾸준히 올리고 있나요?",
     "네이버 블로그에 ‘지역명+업종+상황’ 키워드로 월 2회 이상 소개 글을 쓰고, 첫 문단에 상호·주소·대표 메뉴를 글자로 적으세요."),
    ("place", "네이버 플레이스·지도·리뷰 사이트의 영업시간·메뉴·사진을 최신으로 관리하나요?",
     "네이버 플레이스·지도 정보(카테고리·영업시간·사진·예약)를 최신으로 정비하고, 리뷰 답글에 상호와 동네 이름을 넣으세요."),
    ("ai", "ChatGPT·Claude·Gemini·네이버 AI마다 다른 추천에 대비해, 여러 곳에서 언급되는 리뷰·콘텐츠를 쌓고 있나요?",
     "AI별로 먼저 말하는 가게가 다르니, 유튜브·인스타·지역 커뮤니티 등 여러 AI가 함께 읽는 출처에 우리 가게 이름을 남기세요."),
    ("official", "공식 홈페이지·소개 페이지에 메뉴·가격·주차·자주 묻는 질문(FAQ)을 글자로 적어 두었나요?",
     "공식 홈페이지·소개 페이지에 메뉴·가격표·영업시간·주차·위치를 이미지 대신 글자(표)로 적고, FAQ 5개를 Q&A 문장으로 올리세요."),
    ("local", "모든 소개 글 제목과 첫 줄에 ‘지역명 + 업종’ 키워드를 넣고 있나요?",
     "글 제목과 첫 줄에 ‘제주’ 또는 가까운 동네 이름을 반드시 넣고, ‘제주 {label} 추천’ 같은 지역 질문에 답하는 소개 페이지를 만드세요."),
    ("question", "손님이 AI에 묻는 실제 질문 문장을 그대로 제목·FAQ로 써 보았나요?",
     "「{feature}」처럼 손님이 실제로 묻는 문장을 소제목·FAQ 제목으로 그대로 쓰고, 가격·주차·예약·대기시간을 숫자로 명확히 적으세요."),
]


def normalize_weights(raw: dict) -> dict:
    keys = list(raw.keys())
    total = sum(raw.values()) or 1
    scaled = {k: raw[k] / total * 100 for k in keys}
    floors = {k: int(math.floor(scaled[k])) for k in keys}
    rem = 100 - sum(floors.values())
    order = sorted(keys, key=lambda k: scaled[k] - floors[k], reverse=True)
    for k in order[:rem]:
        floors[k] += 1
    return floors


def diag_profile(c, region: str) -> dict:
    cit = c["citations"]
    doms = cit.get("domains") or []
    total_dom = sum(d.get("responses", 0) for d in doms) or 1
    blog = next((d for d in doms if d["domain"] == "blog.naver.com"), None)
    blog_resp = blog["responses"] if blog else 0
    blog_share = blog_resp / total_dom
    place_resp = sum(d.get("responses", 0) for d in doms if d["domain"] in PLACE_DOMAINS or d.get("type") == "directory")
    place_share = place_resp / total_dom
    official_resp = sum(d.get("responses", 0) for d in doms if d.get("type") == "other")
    official_share = official_resp / total_dom

    row0 = c["matrix"]["rows"][0]
    vals = [x["pct"] for x in row0["cells"]]
    spread = (max(vals) - min(vals)) / 100 if vals else 0.2

    ans = cit.get("answers") or []
    cite_rate = (sum(a["cited_answers"] for a in ans) / sum(a["answers"] for a in ans)) if ans else 0

    jeju_ok = has_regional(c)
    use_jeju = region == "jeju" and jeju_ok
    if use_jeju:
        reg = c["regional"]
        top = reg["leaders"][0]
        top_rate = top["rate"]
        local_ev = (f"제주 지역 질문 「{reg['text']}」에서 최근 4주 동안 {reg['total_entities']}곳이 언급됐고, "
                    f"1위 ‘{top['name']}’의 언급률도 {top_rate}%뿐이에요. 나머지 {100 - top_rate:.1f}%는 비어 있습니다.")
        rvals = [pct(m, t) for m, t in zip(top.get("by_model", []), top.get("by_model_trials", [])) if t]
        rspread = (max(rvals) - min(rvals)) / 100 if rvals else spread
        local_raw = 18 + 0.5 + ((1 - top_rate / 100) - 0.6) * 15
        note = (f"제주 기준: 지역 질문 「{reg['text']}」 · {reg['total_entities']}곳 언급 · 1위 {top['name']} {top_rate}% "
                f"(최근 4주 자체 집계). 인용 출처 통계는 전국 기준입니다.")
    else:
        local_ev = (f"‘{c['name']}’에는 지역 질문이 {c['category_regional_questions']}개 측정돼 있어요. "
                    "질문에 지역명이 없으면 AI가 “어느 지역?”이라고 되묻기도 합니다.")
        rspread = spread
        local_raw = 18
        if region == "jeju" and not jeju_ok:
            note = "이 업종은 제주 지역 측정이 없어 전국 수치로 계산합니다."
        else:
            note = f"전국 기준: {c['name']} · 질문 {c['category_questions']}개 + 지역 질문 {c['category_regional_questions']}개 측정."

    rspread_c = max(0.05, min(0.5, rspread))
    raw = {
        "blog": 24 + (blog_share - 0.30) * 25,
        "place": 18 + (place_share - 0.12) * 30,
        "ai": 16 + (rspread_c - 0.25) * 20,
        "official": 14 + (official_share - 0.30) * 15,
        "local": local_raw,
        "question": 10 + (cite_rate - 0.75) * 10,
    }
    raw = {k: max(8.0, v) for k, v in raw.items()}
    weights = normalize_weights(raw)

    feat_text = c["feature"]["text"] if c.get("feature") else c["name"] + " 추천해 줘"
    top1 = c["rankings"]["top"][0]
    minp, maxp = min(vals), max(vals)
    evidence = {
        "blog": f"AI 답변 인용 출처 1위는 blog.naver.com — 이 업종 상위 출처 응답 {total_dom}건 중 {blog_resp}건({round(blog_share * 100)}%)을 차지합니다.",
        "place": (f"지도·디렉터리·리뷰 유형 출처가 상위 출처 응답의 {round(place_share * 100)}%({place_resp}건)입니다."
                  if place_resp else "이 업종 상위 인용 출처에는 아직 지도·리뷰 유형이 적지만(0건), 지역 질문에서 AI는 네이버 지도·플레이스 정보를 함께 읽습니다. 정보가 최신일수록 유리합니다."),
        "ai": f"이 업종 1위 ‘{top1['name']}’의 AI별 언급률이 {minp}%~{maxp}%로 {round(maxp - minp, 1)}%p 차이(온도차)가 납니다.",
        "official": f"브랜드 공식 홈페이지·업종 정보 사이트(유형 ‘기타’)가 상위 출처 응답의 {round(official_share * 100)}%({official_resp}건)로 포털 다음으로 큰 비중입니다.",
        "local": local_ev,
        "question": f"이 업종 AI 답변의 {round(cite_rate * 1000) / 10}%가 출처를 달았고, 실제 질문 「{feat_text}」의 답변이 우리가 겨냥할 문장입니다.",
    }
    qs = []
    for qid, text, todo in DIAG_DEFS:
        qs.append({
            "id": qid,
            "text": text.replace("{label}", c["label"]).replace("{feature}", feat_text),
            "why": evidence[qid],
            "weight": weights[qid],
            "todo": todo.replace("{label}", c["label"]).replace("{feature}", feat_text),
        })
    return {
        "key": f"{c['key']}|{region}",
        "cat": c["key"],
        "catLabel": c["label"],
        "region": region,
        "regionLabel": "제주 우리 동네" if use_jeju else "전국 기준",
        "note": note,
        "catUrl": gr_cat_url(c),
        "week": snap["week_start"],
        "methodology": snap["methodology_version"],
        "sourceLine": (f'기준: GenRank.com API v2 · {snap["week_start"]} 회차 · 방법론 v{snap["methodology_version"]} · '
                       + gr_link(gr_cat_url(c), "업종 원문")),
        "questions": qs,
        "sample": sample_answers(qs),
        "templates": make_templates(c, use_jeju, feat_text),
    }


def sample_answers(qs: list) -> dict:
    """첫 화면용 현실적인 예시 상태 — 가중치가 가장 큰 핵심 3문항 '예', 나머지 3문항 '아니오'.

    기본 화면(카페·베이커리 · 전국)에서는 26 + 16 + 18 = 60/100점이 되어
    '절반은 준비됨' 등급이 그대로 계산된다. 사용자가 버튼을 누르면 이 예시는
    즉시 내 답변(localStorage)으로 바뀐다.
    """
    top3 = sorted(qs, key=lambda x: -x["weight"])[:3]
    top_ids = {x["id"] for x in top3}
    return {qq["id"]: ("yes" if qq["id"] in top_ids else "no") for qq in qs}


def diag_profiles() -> dict:
    out = {}
    for c in CATS:
        out[f"{c['key']}|national"] = diag_profile(c, "national")
        if has_regional(c):
            out[f"{c['key']}|jeju"] = diag_profile(c, "jeju")
    return out


def grade_for(score: int, answered: int) -> str:
    if answered <= 0:
        return "6문항에 예/아니오로 답하면 0~100점이 매겨집니다."
    if answered < 6:
        return f"{answered}/6문항 응답 기준 — 남은 {6 - answered}문항에 답하면 정확한 점수가 나옵니다."
    if score >= 80:
        return "AI 추천 상위권 준비 완료 — 지금 수준을 유지하세요."
    if score >= 60:
        return "절반은 준비됨 — 약한 고리 1~2개를 메우면 상위권입니다."
    if score >= 40:
        return "아직 AI가 우리 가게를 잘 못 읽습니다 — 가중치 높은 항목부터 고치세요."
    return "AI 추천에서 사실상 비어 있는 상태 — 오늘 처방전 1번부터 시작하세요."


def diag_questions_html(profile: dict, answers: dict | None = None) -> str:
    answers = answers or {}
    items = []
    for i, qq in enumerate(profile["questions"], 1):
        ans = answers.get(qq["id"], "")
        items.append(
            f'<li class="diag-q" data-q="{esc(qq["id"])}" data-answer="{esc(ans)}">'
            f'<div class="dq-head"><span class="dq-no">{i:02d}</span><strong>{esc(qq["text"])}</strong>'
            f'<span class="dq-w">가중치 {qq["weight"]}%</span></div>'
            f'<p class="dq-why">근거: {esc(qq["why"])}</p>'
            '<div class="dq-btns" role="group" aria-label="예 또는 아니오">'
            f'<button type="button" class="dq-btn{" is-on" if ans == "yes" else ""}" data-ans="yes" aria-pressed="{"true" if ans == "yes" else "false"}">예</button>'
            f'<button type="button" class="dq-btn{" is-on" if ans == "no" else ""}" data-ans="no" aria-pressed="{"true" if ans == "no" else "false"}">아니오</button>'
            '</div></li>'
        )
    return "".join(items)


def diag_result_html(profile: dict, answers: dict | None = None) -> dict:
    answers = answers or {}
    answered = sum(1 for qq in profile["questions"] if answers.get(qq["id"]) in ("yes", "no"))
    yes_w = sum(qq["weight"] for qq in profile["questions"] if answers.get(qq["id"]) == "yes")
    ans_w = sum(qq["weight"] for qq in profile["questions"] if answers.get(qq["id"]) in ("yes", "no"))
    if answered == 0:
        score = None
    else:
        score = int(_jsround(100 * yes_w / ans_w)) if ans_w else 0
    missed = sorted([qq for qq in profile["questions"] if answers.get(qq["id"]) != "yes"], key=lambda x: -x["weight"])
    top3 = missed[:3]
    return {
        "score": score,
        "answered": answered,
        "grade": grade_for(score if score is not None else 0, answered),
        "top3": top3,
    }


def diag_sample_badge(score) -> str:
    score_txt = "—" if score is None else str(score)
    return (f'<div class="diag-sample-badge" id="diagSampleBadge">'
            f'예시 상태로 미리 계산됨 · 클릭해서 내 가게로 바꾸기 <em>({score_txt}/100점)</em></div>')


def diag_exec_html(profile: dict, answers: dict | None = None) -> str:
    """진단기 결과 카드 안: 실행 체크리스트(진행률 %) + 바로 복사 템플릿 + 공식 실행 링크."""
    res = diag_result_html(profile, answers)
    items = res["top3"]
    if items:
        rows = "".join(
            f'<li class="exec-item" data-exec-item="{esc(qq["id"])}"><label class="exec-label">'
            f'<input type="checkbox" class="exec-check" data-exec="{esc(qq["id"])}" '
            f'aria-label="{esc(qq["text"] + " 완료 체크")}">'
            f'<span><b>{esc(qq["text"])}</b><small>{esc(qq["todo"])}</small></span></label></li>'
            for qq in items
        )
        prog = (
            '<div class="exec-progress"><span class="bar"><i data-exec-bar style="width:0%"></i></span>'
            f'<span><b data-exec-pct>0%</b> 완료 · <span data-exec-done>0</span>/<span data-exec-total>{len(items)}</span></span></div>'
        )
        lst = f'<ul class="exec-list" data-exec-list>{rows}</ul>'
    else:
        prog = ""
        lst = '<p class="exec-all-done">6문항 모두 ‘예’예요 — 준비는 끝났습니다. 아래 템플릿으로 실제 글을 발행해 보세요.</p>'
    return (
        '<div class="diag-exec" id="diagExec">'
        '<h3>오늘 바로 실행 — 체크리스트 &amp; 복사 템플릿</h3>'
        '<p class="exec-lead">체크하면 진행률이 오르고 이 브라우저에 저장됩니다. 버튼을 누르면 업종·지역이 자동으로 바뀐 문장이 클립보드에 복사됩니다.</p>'
        + prog + lst + tpl_buttons_html() + exec_links_html()
        + '</div>'
    )


def diag_result_inner(profile: dict, answers: dict | None = None, is_sample: bool = False) -> str:
    res = diag_result_html(profile, answers)
    score = res["score"]
    score_txt = "—" if score is None else str(score)
    bar = 0 if score is None else score
    missed_html = "".join(
        f'<li><div class="dm-top"><strong>{esc(qq["text"])}</strong><span>{qq["weight"]}%</span></div>'
        f'<p>{esc(qq["todo"])}</p></li>'
        for qq in res["top3"]
    )
    badge = diag_sample_badge(score) if is_sample else ""
    return (
        f'{badge}'
        f'<div class="diag-score"><span class="ds-num" id="diagScore">{score_txt}</span><span class="ds-unit">/ 100점</span></div>'
        f'<div class="ds-bar"><i id="diagBar" style="width:{bar}%"></i></div>'
        f'<p class="ds-grade" id="diagGrade">{esc(res["grade"])}</p>'
        f'<p class="ds-meta" id="diagMeta">{esc(profile["catLabel"])} · {esc(profile["regionLabel"])} · {res["answered"]}/6문항 응답</p>'
        f'<h3>놓치고 있는 핵심 가중치 TOP 3</h3><ol class="ds-missed" id="diagMissed">{missed_html}</ol>'
        f'{diag_exec_html(profile, answers)}'
        f'<p class="ds-source">{profile["sourceLine"]}</p>'
    )


def diag_history_static_html() -> str:
    """localStorage 기록이 없을 때의 정적 HTML(예시 표시). JS 가 실제 기록으로 바꿔 렌더링한다."""
    return (
        '<h3 id="diagHistoryTitle">다시 찾을 이유 · 내 가게 기록</h3>'
        '<p class="dh-lead">6문항에 모두 답하면 오늘 점수가 이 브라우저에 기록됩니다. 다음에 다시 진단하면 <b>점수 변화</b>가 여기에 쌓여요.</p>'
        '<div class="dh-compare is-example" aria-label="예시 기록">'
        '<span class="dh-prev">지난주 <b>43점</b></span><span class="dh-arrow" aria-hidden="true">→</span>'
        '<span class="dh-now">오늘 <b>60점</b></span><span class="dh-delta up">+17점</span></div>'
        '<p class="dh-note">예시 표시 — 아직 내 기록은 없어요. GenRank 데이터는 매주 월요일 오전 자동 갱신됩니다.</p>'
    )


def diag_section_html() -> str:
    profiles = diag_profiles()
    first = CATS[0]
    prof = profiles[f"{first['key']}|national"]
    sample = prof.get("sample") or {}
    cat_opts = "".join(
        f'<option value="{esc(c["key"])}"{" selected" if c["key"] == first["key"] else ""}>{esc(c["label"])}</option>'
        for c in CATS
    )
    jeju_any = any(has_regional(c) for c in CATS)
    return f"""    <section class="diag" id="diagnose" aria-labelledby="diagTitle">
      <div class="wrap">
        <div class="diag-head">
          <span class="step">READINESS CHECK · 0~100점</span>
          <h2 id="diagTitle">우리 가게 AI 추천 준비도 진단기</h2>
          <p class="diag-lead">업종과 지역을 고르고 <b>6문항</b>에 예/아니오로 답하면, GenRank.com 실제 인용 출처·편차 수치에 근거한 가중치로 <b>AI 추천 준비도 점수(0~100점)</b>와 <b>놓치고 있는 핵심 가중치 TOP 3</b>, <b>오늘 바로 실행할 처방전</b>이 계산됩니다. 결과는 복사하거나 PDF로 저장할 수 있어요.</p>
        </div>
        <div class="diag-layout">
          <div class="diag-form">
            <div class="diag-selects">
              <label>우리 업종
                <select id="diagCat" aria-label="진단할 업종">{cat_opts}</select>
              </label>
              <label>기준 지역
                <select id="diagRegion" aria-label="진단 기준 지역">
                  <option value="national" selected>전국 기준</option>
                  <option value="jeju">제주 우리 동네</option>
                </select>
              </label>
            </div>
            <p class="diag-note" id="diagNote">{esc(prof["note"])}</p>
            <ol class="diag-qs" id="diagQs">{diag_questions_html(prof, sample)}</ol>
            <p class="diag-footnote">각 문항의 가중치는 이 업종의 GenRank 실제 지표(출처 비중·AI별 언급률 온도차·인용률·지역 언급 여유)를 6문항 합계 100%로 정규화한 값입니다. 답변은 이 브라우저에만 저장됩니다.</p>
          </div>
          <aside class="diag-result" id="diagResult" aria-live="polite">
            <div class="diag-result-inner" id="diagResultInner">{diag_result_inner(prof, sample, is_sample=True)}</div>
            <div class="diag-actions">
              <button type="button" class="btn btn-primary btn-sm" id="diagCopy">처방전 요약 복사</button>
              <button type="button" class="btn btn-line btn-sm" id="diagPrint">PDF 저장 · 인쇄</button>
            </div>
            <div class="diag-history" id="diagHistory">{diag_history_static_html()}</div>
          </aside>
        </div>
        <noscript><p class="footnote">진단 점수 계산은 JavaScript로 동작합니다. 스크립트가 꺼져 있어도 아래 모든 GenRank 데이터는 그대로 보입니다.</p></noscript>
      </div>
    </section>"""


def diag_script_json() -> str:
    data = diag_profiles()
    return ('<script type="application/json" id="diagProfiles">'
            + json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
            + "</script>")


# =====================================================================
# main dashboard index.html
# =====================================================================
def cat_block_html(c) -> str:
    national = (
        '<div class="region-block" data-region="national">'
        f'<div class="tab-panel" data-tab="quiz">{quiz_html(c, "national", 0)}</div>'
        f'<div class="tab-panel" data-tab="matrix">{matrix_html(c, "national", 0)}</div>'
        f'<div class="tab-panel" data-tab="report">{report_html(c, interactive=True, depth=0)}</div>'
        '</div>'
    )
    jeju = ""
    if has_regional(c):
        jeju = (
            '<div class="region-block" data-region="jeju">'
            f'<div class="tab-panel" data-tab="quiz">{quiz_html(c, "jeju", 0)}</div>'
            f'<div class="tab-panel" data-tab="matrix">{matrix_html(c, "jeju", 0)}</div>'
            '</div>'
        )
    return f'<div class="cat-block" data-cat="{esc(c["key"])}" data-label="{esc(c["label"])}">{national}{jeju}</div>'


def main_faq() -> list:
    cafe = CATS[0]
    top = cafe["rankings"]["top"][0]
    jeju = cafe["regional"]["leaders"][0]
    rate = pct(sum(a["cited_answers"] for a in cafe["citations"]["answers"]),
               sum(a["answers"] for a in cafe["citations"]["answers"]))
    return [
        {"q": "AI 사장님 레이더는 어떤 데이터를 쓰나요?",
         "a": f"GenRank.com 한국어 인덱스(API v2)의 최신 완료 회차 {snap['week_start']} 스냅샷을 사용합니다. 질문 {fmt(snap['run']['questions_completed'])}건, 방법론 v{snap['methodology_version']}, 측정 AI 6곳(ChatGPT·네이버 AI 브리핑·Claude·Gemini·구글 AI 개요·네이버 AI 탭)입니다."},
        {"q": "카페·베이커리에서 AI 6곳이 가장 많이 꼽은 1위는?",
         "a": f"{top['name']}이며 GenRank 점수는 {one(top['score'])}점입니다. 그런데 제주 지역 질문에서는 {cafe['regional']['total_entities']}곳이 언급되고 1위 {jeju['name']}의 언급률도 {jeju['rate']}%에 그칩니다."},
        {"q": "AI 추천 준비도 진단기 점수는 어떻게 매기나요?",
         "a": "업종과 지역을 고른 뒤 6문항에 예/아니오로 답하면, 이 업종의 실제 인용 출처 비중·AI별 언급률 온도차·인용률·지역 언급 여유를 반영한 가중치(합계 100%)로 0~100점이 계산되고, 놓치고 있는 핵심 가중치 TOP 3와 오늘의 처방전이 나옵니다."},
        {"q": "AI 답변은 주로 어떤 출처를 인용하나요?",
         "a": f"카페·베이커리 기준 AI 답변의 출처 인용률은 {rate}%이고, 1위 출처는 blog.naver.com(16개 답변)입니다. 전 업종에서 네이버 블로그가 가장 자주 인용됩니다."},
    ]


def discoveries_html() -> str:
    """첫 화면 데이터 스트립 — 전국 × 지역 × 출처를 교차 결합해야 보이는 발견 3가지.

    모든 숫자는 data/snapshot.json 에서 계산하므로 주간 자동 갱신 후 다시 빌드하면
    문장과 수치가 함께 최신 회차로 바뀐다. 각 카드 옆에 GenRank.com 원문 링크(원문 ↗)를 붙인다.
    """
    cafe = CAT_BY_KEY["places-cafes"]
    cafe_top = cafe["rankings"]["top"][0]
    cafe_reg = cafe["regional"]
    jtop = cafe_reg["leaders"][0]
    jrate = jtop["rate"]
    jgap = round(100 - jrate, 1)

    an = cafe["citations"]["answers"]
    c_cited = sum(a["cited_answers"] for a in an)
    c_ans = sum(a["answers"] for a in an)
    c_rate = pct(c_cited, c_ans)

    blog_first = 0
    for c in CATS:
        doms = c["citations"].get("domains") or []
        if doms and doms[0].get("domain") == "blog.naver.com":
            blog_first += 1
    n_cats = len(CATS)

    sc = CAT_BY_KEY["places-study-cafes"]
    mm = matrix_model(sc, "national")
    row0 = mm["rows"][0]
    cells = [x for x in row0["cells"] if x["pct"] is not None]
    hi = max(cells, key=lambda x: x["pct"])
    lo = min(cells, key=lambda x: x["pct"])
    if lo["pct"]:
        ratio_txt = (f"{hi['pct'] / lo['pct']:.2f}").rstrip("0").rstrip(".")
        ratio_tag = f"AI 6곳 {ratio_txt}배 편차"
        ratio_sentence = f"같은 1위인데 어느 AI에게 묻느냐에 따라 언급률이 <b>{ratio_txt}배</b> 갈립니다. {esc(lo['alias'])}{josa(lo['alias'], '은')} {lo['mentions']}/{lo['trials']}회뿐."
    else:
        ratio_tag = "AI 6곳 편차"
        ratio_sentence = f"{esc(hi['alias'])} {hi['pct']}% vs {esc(lo['alias'])} {lo['pct']}% — 어느 AI에게 묻느냐에 따라 언급률이 갈립니다."
    study_q = sc["questions"]["feature_slug"]

    cards = [
        (
            "전국 vs 제주 대반전",
            f'전국 1위 <em>{esc(cafe_top["name"])} {esc(one(cafe_top["score"]))}점</em> vs 제주는 <em>{fmt(cafe_reg["total_entities"])}곳</em> 혼전 — '
            f'1위 <em>{esc(jtop["name"])}</em>도 <em>{jrate}%</em>({jtop["mentions"]}/{jtop["trials"]})뿐',
            f'같은 카페인데 전국은 프랜차이즈가 1위, 제주 지역 질문 「{esc(cafe_reg["text"])}」에서는 나머지 {jgap}%가 비어 있습니다.',
            gr_link(gr_cat_url(cafe), "GenRank.com 전국 순위 원문", "disc-link")
            + gr_link(gr_cat_region_url(cafe), "GenRank.com 제주 질문 원문", "disc-link")
            + f'<a class="disc-link" href="{rel(0, "brand/compose-coffee/")}">컴포즈커피 브랜드 리포트 →</a>'
            + f'<a class="disc-link" href="{rel(0, "brand/coffee-temple/")}">커피 템플 제주 리포트 →</a>',
        ),
        (
            ratio_tag,
            f'스터디카페 <em>{esc(row0["name"])}</em> — {esc(hi["alias"])} <em>{hi["pct"]}%</em> vs {esc(lo["alias"])} <em>{lo["pct"]}%</em>',
            ratio_sentence,
            gr_link(gr_cat_url(sc), "GenRank.com 스터디카페 원문", "disc-link")
            + gr_link(gr_question_url(study_q), "GenRank.com 대표 질문 원문", "disc-link")
            + f'<a class="disc-link" href="{rel(0, "brand/jaksim/")}">Jaksim 브랜드 리포트 →</a>'
            + f'<a class="disc-link" href="{rel(0, "q/study-cafes-best-general/")}">질문 전용 리포트 →</a>',
        ),
        (
            "전 업종 단일 출처 지배",
            f'<em>blog.naver.com</em> — {n_cats}개 업종 전부 인용 1위, 카페 인용률 <em>{c_rate}%</em>({c_cited}/{c_ans})',
            f'{n_cats}개 업종 모두 네이버 블로그가 AI 인용 1위. 공식 홈페이지·업종 정보 사이트(유형 ‘기타’)가 그 뒤를 받칩니다.',
            gr_link(gr_sources_url(), "GenRank.com 출처 지수 원문", "disc-link")
            + gr_link(gr_cat_url(cafe), "GenRank.com 카페 원문", "disc-link")
            + f'<a class="disc-link" href="{rel(0, "q/cafe-jeju/")}">제주 카페 질문 리포트 →</a>',
        ),
    ]
    cards_html = "".join(
        f'<article class="disc-card"><span class="disc-no" aria-hidden="true">{i + 1:02d}</span>'
        f'<div class="disc-body"><span class="disc-tag">{esc(tag)}</span>'
        f'<h3>{head}</h3><p>{sub}</p>'
        f'<div class="disc-links">{links}</div></div></article>'
        for i, (tag, head, sub, links) in enumerate(cards)
    )
    return (
        '<div class="discoveries" id="discoveries" aria-labelledby="discTitle">'
        '<div class="disc-head"><span class="step">THIS WEEK’S DISCOVERIES</span>'
        '<h2 id="discTitle">이번 주 놀라운 발견 3가지</h2>'
        f'<span class="disc-hint">전국 × 지역 × 출처 교차 결합 · GenRank.com {esc(snap["week_start"])} 회차</span></div>'
        f'<div class="disc-grid">{cards_html}</div></div>'
    )


def deep_reports_html() -> str:
    """메인 하단: 브랜드 8개·질문 8개 개별 SEO 페이지 바로가기 그리드."""
    b_cards = []
    for slug, key, name in BRAND_PAGES:
        c = CAT_BY_KEY[key]
        t = next((x for x in c["rankings"]["top"] if x["name"] == name), None)
        rl = None
        if has_regional(c):
            rl = next((x for x in c["regional"]["leaders"] if x["name"] == name), None)
        if t:
            meta = f"전국 {t['rank']}위 · {one(t['score'])}점"
        elif rl:
            meta = f"제주 {c['regional']['leaders'].index(rl) + 1}위 · 언급률 {rl['rate']}%"
        else:
            meta = c["label"]
        b_cards.append(
            f'<a href="brand/{slug}/"><span class="cl-ico">{icon_svg(key)}</span>'
            f'<strong>{esc(name)} <span class="deep-cat">{esc(c["label"])}</span></strong>'
            f'<small>{esc(meta)} · AI 6곳 언급률 비교</small></a>'
        )
    q_cards = []
    for slug, key, gr_slug in QUESTION_PAGES:
        c = CAT_BY_KEY[key]
        if has_regional(c) and gr_slug == c["regional"]["slug"]:
            r = c["regional"]
            qtext = r["text"]
            sub = f"제주 지역 질문 · {r['total_entities']}곳 언급 · 1위 {r['leaders'][0]['name']} {r['leaders'][0]['rate']}%"
        else:
            qq = next((x for x in c["questions"]["list"] if x["slug"] == gr_slug), None)
            qtext = qq["text"] if qq else (c["feature"]["text"] if c.get("feature") else gr_slug)
            sub = f"{c['label']} · GenRank 질문 점수 {qq.get('score', 0) if qq else 0} · 1위 {c['rankings']['top'][0]['name']}"
        q_cards.append(
            f'<a href="q/{slug}/"><span class="cl-ico">{icon_svg(key)}</span>'
            f'<strong>「{esc(qtext)}」</strong><small>{esc(sub)}</small></a>'
        )
    return (
        '    <section class="reports deep-reports" aria-labelledby="deepTitle">\n      <div class="wrap">\n'
        '        <div class="sub-rule"><h2 class="h3" id="deepTitle">브랜드별 · 질문별 심층 리포트</h2>'
        f'<small>메인·업종 표에서 브랜드명과 질문명을 누르면 각 전용 페이지로 이동합니다. 브랜드 {len(BRAND_PAGES)}개 · 질문 {len(QUESTION_PAGES)}개 · 모두 고유 제목·설명·canonical의 정적 페이지.</small></div>\n'
        '        <h3 class="deep-h">브랜드별 AI 6곳 언급률 비교</h3>\n'
        f'        <div class="cat-links">{"".join(b_cards)}</div>\n'
        '        <h3 class="deep-h">질문별 AI 6곳 실제 답변</h3>\n'
        f'        <div class="cat-links">{"".join(q_cards)}</div>\n'
        '      </div>\n    </section>\n'
    )


def write_index():
    title = ("AI 사장님 레이더 v4 — 우리 가게 AI 추천 준비도 진단기 (0~100점) | GenRank.com 데이터")
    desc = ("GenRank.com 한국어 인덱스 실데이터로 우리 업종·우리 동네에서 AI 6곳이 누굴 먼저 추천하는지 확인하고, "
            "6문항으로 우리 가게 AI 추천 준비도(0~100점)와 오늘의 처방전을 받아보세요. 질문 2,939건, 방법론 v7.3, 2026-12-27 회차.")
    canonical = BASE + "/"
    og_image = BASE + "/assets/og-image.png"
    faq = main_faq()
    jsonld = [
        {
            "@context": "https://schema.org", "@type": "WebApplication",
            "name": "AI 사장님 레이더 v4", "url": canonical, "applicationCategory": "BusinessApplication",
            "operatingSystem": "Web", "inLanguage": "ko",
            "description": desc,
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": "KRW"},
            "isBasedOn": GEN, "creator": {"@type": "Organization", "name": "로이비젼홀딩스"},
            "featureList": ["이번 주 놀라운 발견 3가지", "AI 추천 준비도 진단기 (0~100점) · 내 가게 기록", "AI 1위 맞히기 퀴즈", "AI 6곳 온도차 매트릭스", "인용 출처 & 사장님 처방전"],
        },
        {
            "@context": "https://schema.org", "@type": "Dataset",
            "name": "GenRank.com 한국어 인덱스 기반 소상공인 8개 업종 AI 추천 스냅샷 (2026-12-27 회차)",
            "description": "GenRank.com API v2 공개 데이터(한국어 인덱스)로 만든 8개 업종·제주 지역의 AI 6곳 추천 순위, 언급률 매트릭스, 인용 출처, 실제 AI 답변 스냅샷.",
            "url": canonical, "isBasedOn": GEN + "/ko-kr", "inLanguage": "ko",
            "creator": {"@type": "Organization", "name": "GenRank.com", "url": GEN},
            "temporalCoverage": snap["week_start"],
            "license": GEN + "/terms#data-license",
            "distribution": {"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": BASE + "/data/snapshot.json"},
        },
        {"@context": "https://schema.org", "@type": "FAQPage",
         "mainEntity": [{"@type": "Question", "name": f["q"],
                         "acceptedAnswer": {"@type": "Answer", "text": f["a"]}} for f in faq]},
    ]

    total_q = snap["run"]["questions_completed"]
    chips = "".join(
        f'<button type="button" class="cat-chip" role="tab" aria-selected="false" data-cat="{esc(c["key"])}">'
        f'<span class="cat-ico" aria-hidden="true">{icon_svg(c["key"])}</span>'
        f'<span class="cat-text"><strong>{esc(c["label"])}</strong><small>1위 {esc(c["rankings"]["top"][0]["name"])}</small></span></button>'
        for c in CATS
    )
    cat_links = "".join(
        f'<a href="{slug}/"><span class="cl-ico">{icon_svg(key)}</span><strong>{esc(CAT_BY_KEY[key]["label"])}</strong>'
        f'<small>1위 {esc(CAT_BY_KEY[key]["rankings"]["top"][0]["name"])} · {esc(CAT_BY_KEY[key]["rankings"]["top"][0]["score"])}점</small></a>'
        for slug, key in CAT_PAGES
    ) + f'<a href="jeju/"><span class="cl-ico">{icon_svg("places-cafes")}</span><strong>제주 우리 동네</strong><small>제주 카페 128곳 · 1위 커피 템플 33.3%</small></a>'

    cafe = CATS[0]
    jeju_leaders = cafe["regional"]["leaders"]
    cite_rate = pct(sum(a["cited_answers"] for a in cafe["citations"]["answers"]), sum(a["answers"] for a in cafe["citations"]["answers"]))

    body = f"""{head_block(title, desc, canonical, og_image, jsonld, 0)}
<body>
  <a class="skip-link" href="#main">본문으로 건너뛰기</a>
{ticker_html(0)}
{header_html(0)}
  <main id="main">
    <section class="hero">
      <div class="wrap hero-grid">
        <div class="hero-copy">
          <p class="eyebrow"><span>GENRANK API v2</span><span>한국어 인덱스</span><span>{esc(week_label(snap['week_start']))} 회차 · 방법론 v{esc(snap['methodology_version'])}</span></p>
          <h1>우리 업종·우리 동네에서 <em>AI 6곳</em>은 누굴 먼저 추천할까?</h1>
          <p class="lead">같은 질문에도 AI마다 먼저 말하는 가게가 다릅니다. <b>우리 가게 AI 추천 준비도(0~100점)</b>를 바로 진단하고, ① 1위 맞히기 퀴즈 ② AI 6곳 온도차 매트릭스 ③ 인용 출처 기반 사장님 처방전까지 3분 안에 확인하세요.</p>
          <div class="hero-actions">
            <a class="btn btn-primary" href="#diagnose">준비도 진단 시작하기 <span aria-hidden="true">→</span></a>
            <a class="btn btn-ghost" href="#radar">퀴즈·매트릭스 보기</a>
            <a class="btn btn-line" href="jeju/">제주 리포트</a>
          </div>
        </div>

        <aside class="stat-card" aria-label="이번 회차 요약">
          <div class="stat-top">
            <span class="stat-kicker">THIS WEEK · 이번 회차</span>
            <span class="stat-stamp">SNAPSHOT v4</span>
          </div>
          <div class="stat-big"><strong id="statQuestions">{fmt(total_q)}</strong><span>개 질문 × AI 6곳</span></div>
          <p class="stat-sub">전국 <b>{fmt(snap['index']['categories_total'])}</b>개 업종 중 소상공인 대표 <b>8개 업종</b> · 제주 포함 <b>{fmt(snap['index']['regions_with_data'])}</b>개 지역의 동네 질문을 함께 측정했습니다.</p>
          <dl class="stat-dl">
            <div><dt>회차 시작</dt><dd>{esc(week_label(snap['week_start']))}</dd></div>
            <div><dt>방법론</dt><dd>v{esc(snap['methodology_version'])}</dd></div>
            <div><dt>수집일</dt><dd>{esc(str(snap['generated_at'])[:10])}</dd></div>
            <div><dt>데이터</dt><dd>GenRank API v2</dd></div>
          </dl>
        </aside>

        {discoveries_html()}
      </div>
    </section>

{diag_section_html()}

    <section class="controls" id="radar" aria-label="업종과 기준 지역 선택">
      <div class="wrap">
        <div class="control-head">
          <span class="step">STEP 1</span>
          <h2>우리 업종을 고르세요</h2>
          <span class="control-hint">소상공인 대표 8개 업종 · 전국 + 제주 데이터</span>
        </div>
        <div class="cat-rail" id="catRail" role="tablist" aria-label="업종 목록">{chips}</div>

        <div class="control-row">
          <div class="control-head slim">
            <span class="step">STEP 2</span>
            <h2>어디 기준으로 볼까요?</h2>
          </div>
          <div class="seg" id="regionSeg" role="group" aria-label="기준 지역 선택">
            <button type="button" class="seg-btn is-on" data-region="national" aria-pressed="true">전국 기준 <small>전체 AI 답변</small></button>
            <button type="button" class="seg-btn" data-region="jeju" aria-pressed="false">제주 우리 동네 <small>제주특별자치도</small></button>
          </div>
          <p class="region-note" id="regionNote">제주특별자치도 지역 질문 기준 최근 4주 집계 · 제주 지역 측정 업종: 카페·한식당·미용실·스터디카페</p>
        </div>
      </div>
    </section>

    <nav class="tabs-wrap" aria-label="레이더 모드">
      <div class="wrap">
        <div class="tabs" role="tablist" aria-label="모드 선택">
          <button class="tab is-on" type="button" role="tab" id="tab-quiz" aria-selected="true" aria-controls="panel" data-tab="quiz">
            <span class="tab-no">01</span>
            <span class="tab-body"><strong>AI 1위 맞히기</strong><small>6곳이 가장 많이 꼽은 1위는?</small></span>
          </button>
          <button class="tab" type="button" role="tab" id="tab-matrix" aria-selected="false" aria-controls="panel" data-tab="matrix">
            <span class="tab-no">02</span>
            <span class="tab-body"><strong>온도차 매트릭스</strong><small>AI마다 누굴 먼저 말하나</small></span>
          </button>
          <button class="tab" type="button" role="tab" id="tab-report" aria-selected="false" aria-controls="panel" data-tab="report">
            <span class="tab-no">03</span>
            <span class="tab-body"><strong>인용 출처 &amp; 처방전</strong><small>왜 그 가게일까 · 무엇을 할까</small></span>
          </button>
        </div>
      </div>
    </nav>

    <section class="panel-wrap">
      <div class="wrap">
        <div class="data-slow" id="dataSlow" role="status" aria-live="polite" hidden>
          <strong>응답이 2초 이상 느립니다.</strong>
          <span>아래 정적 데이터는 이미 표시되어 있어요. 최대 6초까지 기다린 뒤 요청을 멈추고 ‘다시 시도’ 버튼을 보여 드립니다.</span>
        </div>
        <div class="data-notice" id="dataNotice" role="alert" hidden>
          <strong>실시간 계산용 스냅샷을 다시 불러오지 못했어요.</strong>
          <span id="dataNoticeMsg">아래 GenRank 정적 데이터는 그대로 볼 수 있습니다. 진단기·퀴즈 계산을 다시 쓰려면 ‘다시 시도’를 눌러 주세요.</span>
          <button type="button" class="btn btn-line btn-sm" id="dataRetry">다시 시도</button>
        </div>
        <div id="panel" class="panel" role="tabpanel" aria-labelledby="tab-quiz" tabindex="-1">
{''.join(cat_block_html(c) for c in CATS)}
        </div>
        <p class="source-line">모든 순위·인용·답변 데이터 출처: <b>GenRank.com</b> (API v2 · {esc(snap['week_start'])} 회차 · 방법론 v{esc(snap['methodology_version'])}) <i>·</i> 지역 순위는 GenRank 지역 질문의 4주 셀을 합산한 자체 집계입니다. <i>·</i> 전체 {fmt(total_q)}개 질문 측정.</p>
      </div>
    </section>

    <section class="reports" aria-labelledby="reportsTitle">
      <div class="wrap">
        <div class="sub-rule"><h2 class="h3" id="reportsTitle">업종별 AI 추천 리포트 — 개별 페이지로 바로가기</h2><small>각 페이지는 고유 URL·검색 메타데이터·GenRank 원문 링크를 가집니다.</small></div>
        <div class="cat-links">{cat_links}</div>
      </div>
    </section>

{deep_reports_html()}
  </main>
{footer_html(0)}
  <div id="toast" class="toast" role="status" aria-live="polite"></div>
{diag_script_json()}
  <script>document.documentElement.classList.add('js');</script>
  <script src="app.js" defer></script>
</body>
</html>
"""
    (ROOT / "index.html").write_text(body, encoding="utf-8")
    return len(body)


# =====================================================================
# category SEO pages
# =====================================================================
def category_page_head_jsonld(c, canonical, desc) -> list:
    top = c["rankings"]["top"][:3]
    faq = [
        {"q": f"{c['name']}에서 AI 6곳이 가장 많이 꼽은 1위는?",
         "a": f"{top[0]['name']} — GenRank 점수 {one(top[0]['score'])}점입니다. 2위는 {top[1]['name']}({one(top[1]['score'])}점), 3위는 {top[2]['name']}({one(top[2]['score'])}점)."},
        {"q": f"{c['name']} AI 답변은 어떤 출처를 인용하나요?",
         "a": f"{c['citations']['week_start']} 회차 전국 기준 상위 인용 출처는 " + ", ".join(f"{d['domain']}({d['responses']}개 답변)" for d in c["citations"]["domains"][:3]) + f" 순이며, 이 업종 AI 답변의 출처 인용률은 {pct(sum(a['cited_answers'] for a in c['citations']['answers']), sum(a['answers'] for a in c['citations']['answers']))}%입니다."},
    ]
    if has_regional(c):
        L = c["regional"]["leaders"]
        faq.append({"q": f"제주에서 {c['name']} 추천 시 AI가 많이 꼽은 곳은?",
                    "a": f"제주 지역 질문 「{c['regional']['text']}」 최근 4주 집계에서 {c['regional']['total_entities']}곳이 언급됐고, 1위는 {L[0]['name']}(언급률 {L[0]['rate']}%), 2위는 {L[1]['name']}({L[1]['rate']}%)입니다."})
    faq.append({"q": "AI 추천 준비도는 어떻게 진단하나요?",
                "a": "6문항에 예/아니오로 답하면 GenRank 실제 인용 출처·편차 수치에 근거한 가중치로 0~100점 준비도 점수와 오늘의 처방전이 계산됩니다."})
    return [
        {
            "@context": "https://schema.org", "@type": "Dataset",
            "name": f"{c['name']} AI 추천 순위·인용 출처 (GenRank.com 한국어 인덱스, {snap['week_start']})",
            "description": desc, "url": canonical, "isBasedOn": gr_cat_url(c), "inLanguage": "ko",
            "creator": {"@type": "Organization", "name": "GenRank.com", "url": GEN},
            "temporalCoverage": snap["week_start"], "license": GEN + "/terms#data-license",
            "variableMeasured": ["GenRank 점수", "AI별 언급률", "인용 출처", "지역 언급률"],
            "distribution": {"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": BASE + "/data/snapshot.json"},
        },
        {"@context": "https://schema.org", "@type": "FAQPage",
         "mainEntity": [{"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": f["a"]}} for f in faq]},
    ]


def top_table_html(c, depth: int = 1) -> str:
    top = c["rankings"]["top"]
    max_s = top[0]["score"] or 1
    rows = ""
    for t in top:
        bslug = brand_slug_for(t["name"])
        if bslug:
            name_cell = (f'<a class="brand-int" href="{rel(depth, "brand/" + bslug + "/")}">{esc(t["name"])} '
                         '<span aria-hidden="true">→</span></a>')
        else:
            name_cell = (f'<a href="{esc(gr_entity_url(t.get("slug") or t["name"]))}" target="_blank" rel="noopener noreferrer">'
                         f'{esc(t["name"])} <span aria-hidden="true">↗</span></a>')
        rows += (
            f'<tr><td class="tt-rank">{t["rank"]}</td>'
            f'<td class="tt-name">{name_cell}</td>'
            f'<td class="tt-score">{esc(one(t["score"]))}</td>'
            f'<td class="tt-delta">{delta_chip(t.get("delta"), t.get("previous_rank"))}</td>'
            f'<td class="tt-bar"><span><i style="width:{max(6, round(t["score"] / max_s * 100))}%"></i></span></td>'
            f'<td class="tt-raw"><a class="row-raw" href="{esc(gr_entity_url(t.get("slug") or t["name"]))}" target="_blank" rel="noopener noreferrer" '
            f'title="{esc("GenRank.com ‘" + t["name"] + "’ 업체 원문")}">GenRank 원문 <span aria-hidden="true">↗</span></a></td></tr>'
        )
    return (
        '<div class="top-table-wrap"><table class="top-table">'
        '<thead><tr><th scope="col">순위</th><th scope="col">브랜드</th><th scope="col">GenRank 점수</th><th scope="col">전주 대비</th><th scope="col">점수 분포</th><th scope="col">원문</th></tr></thead>'
        f'<tbody>{rows}</tbody></table></div>'
        f'<p class="footnote">출처: GenRank.com — {esc(c["rankings"]["week_start"])} 회차 · 전체 {fmt(c["rankings"]["total"])}개 브랜드 중 상위 10개. '
        + gr_link(gr_cat_url(c), f"GenRank.com ‘{c['name']}’ 전체 순위 원문") + '</p>'
    )


def regional_summary_table(c, depth: int = 1) -> str:
    reg = c["regional"]
    L = reg["leaders"]
    max_m = max(l["mentions"] for l in L) or 1
    rows = "".join(
        f'<tr><td class="tt-rank">{i + 1}</td><td class="tt-name">{brand_name_html(l["name"], depth, "brand-int")}</td>'
        f'<td class="tt-score">{l["rate"]}%</td><td class="tt-delta">{l["mentions"]}/{l["trials"]}회</td>'
        f'<td class="tt-bar"><span><i style="width:{max(6, round(l["mentions"] / max_m * 100))}%"></i></span></td>'
        f'<td class="tt-raw"><a class="row-raw" href="{esc(gr_cat_region_url(c))}" target="_blank" rel="noopener noreferrer" '
        f'title="{esc("GenRank.com 제주 " + c["name"] + " 지역 질문 결과 원문")}">GenRank 원문 <span aria-hidden="true">↗</span></a></td></tr>'
        for i, l in enumerate(L)
    )
    return (
        f'<p class="p-desc">제주 지역 질문 <b>「{esc(reg["text"])}」</b>의 최근 4주 응답에서 AI 6곳이 <b>{reg["total_entities"]}곳</b>을 언급했습니다. '
        f'1위 <b>{esc(L[0]["name"])}</b>의 언급률도 <b>{L[0]["rate"]}%</b> — 나머지 {100 - L[0]["rate"]:.1f}%는 비어 있습니다.</p>'
        '<div class="top-table-wrap"><table class="top-table">'
        '<thead><tr><th scope="col">순위</th><th scope="col">제주 업체</th><th scope="col">언급률</th><th scope="col">언급/측정</th><th scope="col">언급 분포</th><th scope="col">원문</th></tr></thead>'
        f'<tbody>{rows}</tbody></table></div>'
        f'<p class="footnote">GenRank 지역 질문 <code>{esc(reg["slug"])}</code>의 4주 셀을 합산한 자체 집계입니다. '
        + gr_link(gr_cat_region_url(c), f"GenRank.com ‘제주 {c['name']}’ 지역 결과 원문") + ' '
        + gr_link(gr_region_url("jeju"), "GenRank.com 제주 지역 지수") + '</p>'
    )


def write_category_page(slug: str, c):
    canonical = f"{BASE}/{slug}/"
    top1 = c["rankings"]["top"][0]
    total_ans = sum(a["answers"] for a in c["citations"]["answers"])
    cited = sum(a["cited_answers"] for a in c["citations"]["answers"])
    cite_rate = pct(cited, total_ans)
    blog = next((d for d in c["citations"]["domains"] if d["domain"] == "blog.naver.com"), None)
    title = f"{c['label']} AI 추천 순위 — AI 6곳 TOP 10·인용 출처·사장님 처방전 | AI 사장님 레이더"
    desc = (f"{snap['week_start']} 회차 GenRank.com 한국어 데이터로 {c['name']}에서 AI 6곳이 가장 많이 꼽은 1위는 {top1['name']}({one(top1['score'])}점). "
            f"TOP 10 순위, AI 6곳 온도차 매트릭스, 인용 출처 인용률 {cite_rate}%"
            + (f"(1위 blog.naver.com {blog['responses']}개 답변)" if blog else "")
            + ", 사장님 처방전과 실제 AI 답변을 한 페이지에.")
    jsonld = category_page_head_jsonld(c, canonical, desc)
    og_image = BASE + "/assets/og-image.png"

    jeju_section = ""
    if has_regional(c):
        reg = c["regional"]
        jeju_section = (
            '<section class="seo-section" aria-labelledby="jejuTitle">'
            f'<h2 id="jejuTitle">제주 우리 동네 — {esc(c["name"])} AI 추천</h2>'
            + regional_summary_table(c)
            + '<div class="ans-grid reg">' + "".join(answer_card_html(a, regional=True) for a in reg["answers"][:3]) + '</div>'
            + f'<p class="footnote">제주 지역 질문 「{esc(reg["text"])}」에 대한 AI 6곳 응답 요약(3개). '
            + gr_link(gr_cat_region_url(c), "제주 지역 결과 원문") + '</p>'
            + f'<p class="seo-cta-line"><a class="btn btn-primary btn-sm" href="../#cat={esc(c['key'])}&amp;region=jeju&amp;tab=quiz">제주 1위 맞히기 퀴즈 풀기 →</a> '
              '<a class="btn btn-line btn-sm" href="../#cat=' + esc(c["key"]) + '&amp;region=jeju&amp;tab=matrix">제주 온도차 매트릭스 보기</a></p>'
            '</section>'
        )
    else:
        jeju_section = (
            '<section class="seo-section" aria-labelledby="jejuTitle">'
            f'<h2 id="jejuTitle">제주 우리 동네 데이터</h2>'
            f'<p class="p-desc">이 업종({esc(c["name"])})은 이번 회차에 제주 지역 질문 측정이 없습니다. 대신 전국 질문 <b>{c["category_questions"]}개</b>와 지역 질문 <b>{c["category_regional_questions"]}개</b>가 측정됐고, 제주 지역 전체 지수는 GenRank.com에서 볼 수 있습니다.</p>'
            '<p class="seo-cta-line">' + gr_link(gr_region_url("jeju"), "GenRank.com 제주 지역 지수 전체") + ' '
            '<a class="btn btn-line btn-sm" href="../jeju/">제주 우리 동네 리포트 보기 →</a></p>'
            '</section>'
        )

    body = f"""{head_block(title, desc, canonical, og_image, jsonld, 1, og_type="article")}
<body>
  <a class="skip-link" href="#main">본문으로 건너뛰기</a>
{ticker_html(1)}
{header_html(1)}
{subnav_html(1, slug)}
  <main id="main">
    <section class="seo-hero">
      <div class="wrap">
        <p class="eyebrow"><span>업종별 AI 추천 리포트</span><span>{esc(snap['week_start'])} 회차</span><span>방법론 v{esc(snap['methodology_version'])}</span></p>
        <h1>{icon_svg(c['key'], 'ico h1-ico')}{esc(c['label'])} — AI 6곳이 먼저 추천하는 곳</h1>
        <p class="lead">GenRank.com 한국어 인덱스 실데이터로 <b>{esc(c['name'])}</b>에서 ChatGPT · Claude · Gemini · 구글 AI 개요 · 네이버 AI 브리핑 · 네이버 AI 탭이 누구를 먼저, 얼마나 자주 언급하는지 한 페이지에 정리했습니다. 측정 질문 {c['category_questions']}개 · 지역 질문 {c['category_regional_questions']}개 · 브랜드 {fmt(c['category_brands'])}개.</p>
        <div class="seo-stats">
          <div><small>전국 1위</small><strong>{esc(top1['name'])}</strong><span>{esc(one(top1['score']))}점</span></div>
          <div><small>AI 답변 출처 인용률</small><strong>{cite_rate}%</strong><span>{cited}/{total_ans} 답변</span></div>
          <div><small>최다 인용 출처</small><strong>{esc(blog['domain'] if blog else '—')}</strong><span>{blog['responses'] if blog else 0}개 답변</span></div>
          <div><small>제주 지역 측정</small><strong>{'있음' if has_regional(c) else '없음'}</strong><span>{str(c['regional']['total_entities']) + '곳 언급' if has_regional(c) else '전국 기준'}</span></div>
        </div>
        <p class="seo-cta-line"><a class="btn btn-primary" href="../#diagnose">우리 가게 AI 추천 준비도 진단 (0~100점) →</a> <a class="btn btn-ghost" href="../#cat={esc(c['key'])}&amp;tab=quiz">1위 맞히기 퀴즈·매트릭스·처방전 전체 보기</a></p>
      </div>
    </section>

    <section class="seo-section" aria-labelledby="topTitle">
      <div class="wrap">
        <h2 id="topTitle">{esc(c['name'])} AI 추천 TOP 10 — {esc(snap['week_start'])} 회차</h2>
        {top_table_html(c)}
      </div>
    </section>

    <section class="seo-section" aria-labelledby="matrixTitle">
      <div class="wrap">
        <h2 id="matrixTitle">AI 6곳 온도차 매트릭스</h2>
        {matrix_html(c, 'national', 1)}
      </div>
    </section>

    <section class="seo-section" aria-labelledby="citeTitle">
      <div class="wrap">
        <h2 id="citeTitle">인용 출처 &amp; 사장님 처방전</h2>
        {report_html(c, interactive=False, depth=1)}
      </div>
    </section>

    <div class="wrap">{jeju_section}</div>

    <section class="seo-section" aria-labelledby="navTitle">
      <div class="wrap">
        <h2 id="navTitle">다른 업종·지역 리포트</h2>
        <p class="seo-cta-line">{''.join(f'<a class="btn btn-line btn-sm" href="../{s}/">{esc(CAT_BY_KEY[k]["label"])}</a> ' for s, k in CAT_PAGES if s != slug)}<a class="btn btn-line btn-sm" href="../jeju/">제주 우리 동네</a> <a class="btn btn-line btn-sm" href="../">전체 대시보드</a></p>
      </div>
    </section>
  </main>
{footer_html(1)}
</body>
</html>
"""
    out_dir = ROOT / slug
    out_dir.mkdir(exist_ok=True)
    (out_dir / "index.html").write_text(body, encoding="utf-8")
    return len(body)


# =====================================================================
# jeju page
# =====================================================================
def write_jeju_page():
    canonical = f"{BASE}/jeju/"
    jcats = [c for c in CATS if has_regional(c)]
    cafe = CAT_BY_KEY["places-cafes"]
    L0 = cafe["regional"]["leaders"][0]
    title = "제주 AI 추천 순위 — 제주 카페·한식·미용실·스터디카페 AI 6곳 언급 TOP | AI 사장님 레이더"
    desc = (f"GenRank.com 제주 지역 질문(최근 4주) 기준. 제주 카페는 {cafe['regional']['total_entities']}곳이 언급되고 1위 {L0['name']}의 언급률도 {L0['rate']}%뿐입니다. "
            "제주 한식당·미용실·스터디카페까지 AI 6곳이 많이 꼽은 업체와 실제 AI 답변, 사장님 처방전을 정리했습니다.")
    faq = []
    for c in jcats:
        r = c["regional"]
        L = r["leaders"]
        faq.append({
            "q": f"제주 {c['name']}에서 AI가 가장 많이 꼽은 곳은?",
            "a": f"「{r['text']}」 최근 4주 집계에서 {r['total_entities']}곳이 언급됐고, 1위는 {L[0]['name']}(언급률 {L[0]['rate']}%, {L[0]['mentions']}/{L[0]['trials']}회), 2위는 {L[1]['name']}({L[1]['rate']}%)입니다.",
        })
    faq.append({"q": "제주 지역 순위는 어떻게 집계되나요?",
                "a": "GenRank API v2에는 지역 전용 순위 엔드포인트가 없어, 지역 질문(예: places-cafes--jeju ‘제주 카페 추천해 줘’)의 4주 셀(모델 6곳 × 4주 mentions/trials)을 합산한 자체 집계입니다. 전국 순위는 GenRank 공식 순위입니다."})
    jsonld = [
        {"@context": "https://schema.org", "@type": "Dataset",
         "name": "제주 지역 AI 추천 순위 (GenRank.com 한국어 인덱스 지역 질문 4주 집계)",
         "description": desc, "url": canonical, "isBasedOn": gr_region_url("jeju"), "inLanguage": "ko",
         "creator": {"@type": "Organization", "name": "GenRank.com", "url": GEN},
         "temporalCoverage": snap["week_start"], "license": GEN + "/terms#data-license",
         "spatialCoverage": {"@type": "Place", "name": "제주특별자치도"}},
        {"@context": "https://schema.org", "@type": "FAQPage",
         "mainEntity": [{"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": f["a"]}} for f in faq]},
    ]

    cards = []
    for c in jcats:
        r = c["regional"]
        L = r["leaders"]
        rows = "".join(
            f'<tr><td class="tt-rank">{i + 1}</td><td class="tt-name">{brand_name_html(l["name"], 1, "brand-int")}</td>'
            f'<td class="tt-score">{l["rate"]}%</td><td class="tt-delta">{l["mentions"]}/{l["trials"]}회</td></tr>'
            for i, l in enumerate(L[:8])
        )
        cards.append(
            '<article class="jeju-card">'
            f'<div class="jc-head"><span class="jc-ico">{icon_svg(c["key"])}</span><div><h3>{esc(c["label"])}</h3>'
            f'<p>「{esc(r["text"])}」 · {r["total_entities"]}곳 언급 · 1위 {esc(L[0]["name"])} {L[0]["rate"]}%</p></div></div>'
            '<div class="top-table-wrap"><table class="top-table"><thead><tr><th scope="col">순위</th><th scope="col">업체</th><th scope="col">언급률</th><th scope="col">언급/측정</th></tr></thead>'
            f'<tbody>{rows}</tbody></table></div>'
            '<p class="footnote">'
            + gr_link(gr_cat_region_url(c), f"GenRank.com 제주 {c['name']} 원문") + ' '
            + f'<a href="../{PAGE_OF[c["key"]]}/">‘{esc(c["label"])}’ 상세 리포트 →</a>'
            + '</p></article>'
        )

    answers_block = ""
    for c in jcats:
        r = c["regional"]
        answers_block += (
            f'<h3 class="jeju-ans-h">{icon_svg(c["key"])} {esc(c["label"])} — 「{esc(r["text"])}」에 AI 6곳이 이렇게 답했습니다</h3>'
            '<div class="ans-grid reg">' + "".join(answer_card_html(a, regional=True) for a in r["answers"][:3]) + '</div>'
        )

    body = f"""{head_block(title, desc, canonical, BASE + '/assets/og-image.png', jsonld, 1, og_type="article")}
<body>
  <a class="skip-link" href="#main">본문으로 건너뛰기</a>
{ticker_html(1)}
{header_html(1)}
{subnav_html(1, "jeju")}
  <main id="main">
    <section class="seo-hero">
      <div class="wrap">
        <p class="eyebrow"><span>제주 우리 동네 리포트</span><span>{esc(snap['week_start'])} 회차</span><span>최근 4주 지역 질문 집계</span></p>
        <h1>제주에서 AI 6곳은 어느 가게를 먼저 말할까</h1>
        <p class="lead">GenRank.com 제주특별자치도 지역 질문(예: 「제주 카페 추천해 줘」)의 최근 4주 응답을 집계했습니다. 제주 지역은 <b>{snap['index']['regions_with_data']}개 측정 지역</b> 중 하나이며, 제주에서 측정된 업종은 {len(jcats)}개(카페·한식당·미용실·스터디카페)입니다. 전국 1위는 <b>컴포즈커피(196.2점)</b>지만, 제주 카페는 <b>{cafe['regional']['total_entities']}곳</b>이 골고루 언급되고 1위 <b>{esc(L0['name'])}</b>의 언급률도 <b>{L0['rate']}%</b>에 그칩니다.</p>
        <div class="seo-stats">
          <div><small>제주 카페 언급 업체</small><strong>{cafe['regional']['total_entities']}곳</strong><span>4주 집계</span></div>
          <div><small>제주 카페 1위</small><strong>{esc(L0['name'])}</strong><span>언급률 {L0['rate']}%</span></div>
          <div><small>제주 한식 1위</small><strong>{esc(CAT_BY_KEY['places-dining-korean']['regional']['leaders'][0]['name'])}</strong><span>언급률 {CAT_BY_KEY['places-dining-korean']['regional']['leaders'][0]['rate']}%</span></div>
          <div><small>제주 미용실 1위</small><strong>{esc(CAT_BY_KEY['services-beauty-hair']['regional']['leaders'][0]['name'])}</strong><span>언급률 {CAT_BY_KEY['services-beauty-hair']['regional']['leaders'][0]['rate']}%</span></div>
        </div>
        <p class="seo-cta-line"><a class="btn btn-primary" href="../#diagnose">우리 가게 AI 추천 준비도 진단 (0~100점) →</a> <a class="btn btn-ghost" href="../#cat=places-cafes&amp;region=jeju&amp;tab=quiz">제주 카페 1위 맞히기 퀴즈</a></p>
        <p class="footnote">GenRank.com 원문: {gr_link(gr_region_url('jeju'), '제주 지역 지수')} {gr_link(gr_sources_url(), 'AI가 인용한 출처 지수')}</p>
      </div>
    </section>

    <section class="seo-section" aria-labelledby="jejuCats">
      <div class="wrap">
        <h2 id="jejuCats">제주 지역 업종별 AI 추천 TOP 8</h2>
        <div class="jeju-grid">{''.join(cards)}</div>
      </div>
    </section>

    <section class="seo-section" aria-labelledby="jejuAns">
      <div class="wrap">
        <h2 id="jejuAns">제주 질문에 AI 6곳이 실제로 한 답변</h2>
        {answers_block}
        <p class="footnote">제주 지역 답변은 GenRank 질문 결과의 응답을 요약한 것입니다. 지역 순위는 지역 질문의 4주 셀(모델 6곳 × 4주)을 합산한 자체 집계이며, 인용 출처 통계는 전국 기준입니다.</p>
      </div>
    </section>

    <section class="seo-section" aria-labelledby="jejuNav">
      <div class="wrap">
        <h2 id="jejuNav">다른 리포트</h2>
        <p class="seo-cta-line">{''.join(f'<a class="btn btn-line btn-sm" href="../{s}/">{esc(CAT_BY_KEY[k]["label"])}</a> ' for s, k in CAT_PAGES)}<a class="btn btn-line btn-sm" href="../">전체 대시보드</a></p>
      </div>
    </section>
  </main>
{footer_html(1)}
</body>
</html>
"""
    out_dir = ROOT / "jeju"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "index.html").write_text(body, encoding="utf-8")
    return len(body)


# =====================================================================
# v4: 브랜드별 SEO 페이지 (brand/<slug>/index.html)
# =====================================================================
def brand_data(slug: str, key: str, name: str) -> dict:
    c = CAT_BY_KEY[key]
    nat = next((t for t in c["rankings"]["top"] if t["name"] == name), None)
    mrow = next((r for r in c["matrix"]["rows"] if r["name"] == name), None)
    surfaces = c["matrix"]["surfaces"]
    ai_nat = []
    if mrow:
        for si, s in enumerate(surfaces):
            cell = mrow["cells"][si]
            ai_nat.append({"alias": s["alias"], "weight": s["weight"], "mentions": cell["mentions"],
                           "trials": cell["trials"], "pct": cell["pct"]})
    reg = None
    ai_reg = []
    if has_regional(c):
        r = c["regional"]
        idx = next((i for i, l in enumerate(r["leaders"]) if l["name"] == name), None)
        if idx is not None:
            l = r["leaders"][idx]
            idx_of = {m["model_id"]: j for j, m in enumerate(r["models"])}
            for s in surfaces:
                j = idx_of.get(s["model_id"], -1)
                mc = (l["by_model"][j] if j >= 0 and j < len(l["by_model"]) else 0) or 0
                tc = (l["by_model_trials"][j] if j >= 0 and j < len(l["by_model_trials"]) else 0) or 0
                ai_reg.append({"alias": s["alias"], "weight": s["weight"], "mentions": mc, "trials": tc, "pct": pct(mc, tc)})
            reg = {"rank": idx + 1, "rate": l["rate"], "mentions": l["mentions"], "trials": l["trials"],
                   "avg_rank": l.get("avg_rank"), "text": r["text"], "total_entities": r["total_entities"]}
    return {"slug": slug, "key": key, "name": name, "c": c, "nat": nat, "ai_nat": ai_nat, "reg": reg, "ai_reg": ai_reg}


def ai_compare_table(ai_rows: list) -> str:
    rows = [x for x in ai_rows if x.get("pct") is not None]
    if not rows:
        return ""
    mx = max((x["pct"] or 0) for x in rows) or 1
    body = "".join(
        f'<tr><td class="ai-name"><b>{esc(x["alias"])}</b></td><td class="tt-score">{x["weight"]}%</td>'
        f'<td class="tt-delta">{x["mentions"]}/{x["trials"]}회</td>'
        f'<td class="tt-score"><b>{x["pct"]}%</b></td>'
        f'<td class="tt-bar"><span><i style="width:{max(4, round((x["pct"] or 0) / mx * 100))}%"></i></span></td></tr>'
        for x in rows
    )
    return (
        '<div class="top-table-wrap"><table class="top-table ai-compare">'
        '<thead><tr><th scope="col">AI</th><th scope="col">가중치</th><th scope="col">언급/측정</th>'
        '<th scope="col">언급률</th><th scope="col">언급률 분포</th></tr></thead>'
        f'<tbody>{body}</tbody></table></div>'
    )


def ai_gap_insight(name: str, ai_rows: list, scope_txt: str) -> str:
    rows = [x for x in ai_rows if x.get("pct") is not None]
    if not rows:
        return ""
    hi = max(rows, key=lambda x: x["pct"])
    lo = min(rows, key=lambda x: x["pct"])
    ratio = (hi["pct"] / lo["pct"]) if lo["pct"] else None
    ratio_txt = f" — 약 {one(ratio)}배 차이" if ratio else " — 한쪽은 언급률 0%"
    return (
        f'<div class="insight">{scope_txt} <b>{esc(name)}</b>{josa(name, "이")} AI에게 불리는 정도는 '
        f'<b>{esc(hi["alias"])} {hi["pct"]}%</b> vs <b>{esc(lo["alias"])} {lo["pct"]}%</b>{ratio_txt}. '
        f'어느 AI에게 묻느냐에 따라 추천 여부가 달라집니다.</div>'
    )


def branch_brand_links_html(key: str, cur_slug: str, depth: int) -> str:
    out = []
    for bslug, bname in BRAND_PAGES_BY_CAT.get(key, []):
        if bslug == cur_slug:
            out.append(f'<span class="chip-here">{esc(bname)} (현재 페이지)</span>')
        else:
            out.append(f'<a class="btn btn-line btn-sm" href="{rel(depth, "brand/" + bslug + "/")}">{esc(bname)} 리포트 →</a>')
    for qslug, _gr in Q_PAGES_BY_CAT.get(key, []):
        out.append(f'<a class="btn btn-line btn-sm" href="{rel(depth, "q/" + qslug + "/")}">질문 리포트: /q/{esc(qslug)} →</a>')
    return " ".join(out)


def write_brand_page(slug: str, key: str, name: str):
    d = brand_data(slug, key, name)
    c, nat, reg = d["c"], d["nat"], d["reg"]
    page = PAGE_OF[key]
    canonical = f"{BASE}/brand/{slug}/"
    primary_ai = d["ai_nat"] if nat and d["ai_nat"] else d["ai_reg"]
    rows = [x for x in primary_ai if x.get("pct") is not None]
    hi = max(rows, key=lambda x: x["pct"]) if rows else None
    lo = min(rows, key=lambda x: x["pct"]) if rows else None
    scope_word = "전국" if nat else "제주"

    if nat:
        rank_txt = f"전국 {nat['rank']}위"
        title = f"{name} AI 추천 순위 — {c['label']} 전국 {nat['rank']}위 · AI 6곳 언급률 비교 | AI 사장님 레이더"
        desc = (f"{snap['week_start']} 회차 GenRank.com 한국어 인덱스 기준. {c['name']}에서 {name}{josa(name, '은')} "
                f"전국 {nat['rank']}위(GenRank {one(nat['score'])}점). "
                + (f"AI 6곳 언급률은 {hi['alias']} {hi['pct']}% ~ {lo['alias']} {lo['pct']}%로 갈립니다. " if hi and lo else "")
                + "AI별 언급률 비교와 GenRank.com 원문 링크를 한 페이지에 정리했습니다.")
    else:
        rank_txt = f"제주 {reg['rank']}위"
        title = f"{name} — 제주 {c['label']} AI 추천 {reg['rank']}위 · AI 6곳 언급률 비교 | AI 사장님 레이더"
        desc = (f"{snap['week_start']} 회차 GenRank.com 제주 지역 질문 「{reg['text']}」(최근 4주) 기준. "
                f"{name}{josa(name, '은')} {reg['total_entities']}곳 중 {reg['rank']}위(언급률 {reg['rate']}%, {reg['mentions']}/{reg['trials']}회). "
                + (f"{hi['alias']} {hi['pct']}% vs {lo['alias']} {lo['pct']}% — AI별 언급률 비교." if hi and lo else ""))

    faq = []
    if nat:
        faq.append({"q": f"{c['name']}에서 {name}{josa(name, '은')} 몇 위인가요?",
                    "a": f"GenRank.com {nat.get('week_start', c['rankings']['week_start'])} 회차 기준 전국 {nat['rank']}위, GenRank 점수 {one(nat['score'])}점입니다. "
                         + (f"2위와의 차이는 {one(nat['score'] - c['rankings']['top'][1]['score'])}점입니다." if nat['rank'] == 1 and len(c['rankings']['top']) > 1 else "")})
    if reg:
        faq.append({"q": f"제주 지역 질문에서 {name}{josa(name, '은')} 어떻게 언급되나요?",
                    "a": f"「{reg['text']}」 최근 4주 집계에서 {reg['total_entities']}곳이 언급됐고 {name}{josa(name, '은')} {reg['rank']}위, 언급률 {reg['rate']}%({reg['mentions']}/{reg['trials']}회)입니다."})
    if hi and lo:
        faq.append({"q": f"AI 6곳이 {name}{josa(name, '을')} 언급하는 비율은 어떻게 다른가요?",
                    "a": f"{scope_word} 기준 가장 높은 AI는 {hi['alias']} {hi['pct']}%, 가장 낮은 AI는 {lo['alias']} {lo['pct']}%입니다. "
                         f"언급률은 해당 AI가 이 업종 질문에 답한 횟수 중 {name}{josa(name, '을')} 실제로 언급한 비율입니다."})
    faq.append({"q": "이 수치는 어디서 확인할 수 있나요?",
                "a": "GenRank.com 한국어 인덱스(API v2)의 공개 데이터를 기반으로 하며, 아래 GenRank.com 원문 딥링크에서 직접 확인할 수 있습니다."})

    jsonld = [
        {"@context": "https://schema.org", "@type": "Dataset",
         "name": f"{name} AI 추천 언급률 (GenRank.com 한국어 인덱스, {snap['week_start']})",
         "description": desc, "url": canonical, "isBasedOn": gr_entity_url(nat.get("slug") or name) if nat else gr_cat_region_url(c),
         "inLanguage": "ko", "temporalCoverage": snap["week_start"], "license": GEN + "/terms#data-license",
         "variableMeasured": ["GenRank 점수", "AI별 언급률", "지역 언급률"],
         "distribution": {"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": BASE + "/data/snapshot.json"}},
        {"@context": "https://schema.org", "@type": "BreadcrumbList",
         "itemListElement": [
             {"@type": "ListItem", "position": 1, "name": "AI 사장님 레이더", "item": BASE + "/"},
             {"@type": "ListItem", "position": 2, "name": c["label"], "item": f"{BASE}/{page}/"},
             {"@type": "ListItem", "position": 3, "name": name, "item": canonical},
         ]},
        {"@context": "https://schema.org", "@type": "FAQPage",
         "mainEntity": [{"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": f["a"]}} for f in faq]},
    ]

    # ---- hero stats ----
    if nat:
        stats = (
            f'<div><small>전국 순위</small><strong>{nat["rank"]}위</strong><span>{esc(c["label"])} · 전체 {fmt(c["rankings"]["total"])}개 중</span></div>'
            f'<div><small>GenRank 점수</small><strong>{esc(one(nat["score"]))}점</strong><span>직전 회차 대비 {("▲" + str(nat["delta"])) if (nat.get("delta") or 0) > 0 else (("▼" + str(-nat["delta"])) if (nat.get("delta") or 0) < 0 else "변동 없음")}</span></div>'
            f'<div><small>AI 최고 언급률</small><strong>{esc(hi["alias"]) if hi else "—"} {hi["pct"] if hi else 0}%</strong><span>{hi["mentions"] if hi else 0}/{hi["trials"] if hi else 0}회</span></div>'
            f'<div><small>AI 최저 언급률</small><strong>{esc(lo["alias"]) if lo else "—"} {lo["pct"] if lo else 0}%</strong><span>{lo["mentions"] if lo else 0}/{lo["trials"] if lo else 0}회</span></div>'
        )
    else:
        stats = (
            f'<div><small>제주 지역 순위</small><strong>{reg["rank"]}위</strong><span>{reg["total_entities"]}곳 언급 · 4주 집계</span></div>'
            f'<div><small>언급률</small><strong>{reg["rate"]}%</strong><span>{reg["mentions"]}/{reg["trials"]}회</span></div>'
            f'<div><small>AI 최고 언급률</small><strong>{esc(hi["alias"]) if hi else "—"} {hi["pct"] if hi else 0}%</strong><span>{hi["mentions"] if hi else 0}/{hi["trials"] if hi else 0}회</span></div>'
            f'<div><small>AI 최저 언급률</small><strong>{esc(lo["alias"]) if lo else "—"} {lo["pct"] if lo else 0}%</strong><span>{lo["mentions"] if lo else 0}/{lo["trials"] if lo else 0}회</span></div>'
        )

    # ---- AI comparison section ----
    if nat:
        ai_block = (
            '<section class="seo-section" aria-labelledby="aiTitle"><div class="wrap">'
            f'<h2 id="aiTitle">{esc(name)} — AI 6곳 언급률 비교 (전국)</h2>'
            f'<p class="p-desc">GenRank.com 카테고리 매트릭스(최근 4주, {esc(c["matrix"]["window"]["from_week"])} ~ {esc(c["matrix"]["window"]["to_week"])})에서 '
            f'{esc(name)}{josa(name, "이")} 각 AI 답변에 언급된 비율입니다. 칸 숫자는 언급 횟수/측정 횟수와 언급률.</p>'
            + ai_gap_insight(name, d["ai_nat"], "전국 기준")
            + ai_compare_table(d["ai_nat"])
            + f'<p class="footnote">출처: GenRank.com 카테고리 매트릭스 API(언급 수/측정 수, 4주 누적) · 가중치는 GenRank 가중치(%) · '
            + gr_link(gr_cat_url(c), f"GenRank.com ‘{c['name']}’ 매트릭스 원문") + '</p>'
            '</div></section>'
        )
    else:
        ai_block = (
            '<section class="seo-section" aria-labelledby="aiTitle"><div class="wrap">'
            f'<h2 id="aiTitle">{esc(name)} — AI 6곳 언급률 비교 (제주)</h2>'
            f'<p class="p-desc">제주 지역 질문 「{esc(reg["text"])}」의 최근 4주 셀(모델 6곳 × 4주)을 합산한 언급률입니다. '
            f'이 브랜드는 전국 TOP 10에는 들지 않았지만, 제주 지역 질문에서는 {reg["rank"]}위입니다.</p>'
            + ai_gap_insight(name, d["ai_reg"], "제주 지역 질문 기준")
            + ai_compare_table(d["ai_reg"])
            + f'<p class="footnote">GenRank 지역 질문 <code>{esc(c["regional"]["slug"])}</code>의 4주 셀을 합산한 자체 집계 · '
            + gr_link(gr_cat_region_url(c), f"GenRank.com 제주 {c['name']} 지역 결과 원문") + '</p>'
            '</div></section>'
        )

    # ---- regional section (for national brands on jeju-measured categories) ----
    reg_block = ""
    if has_regional(c):
        if reg and nat:
            reg_block = (
                '<section class="seo-section" aria-labelledby="regTitle"><div class="wrap">'
                f'<h2 id="regTitle">제주 지역 질문에서 {esc(name)}</h2>'
                f'<p class="p-desc">「{esc(reg["text"])}」 최근 4주 집계에서 {reg["total_entities"]}곳이 언급됐고, '
                f'{esc(name)}{josa(name, "은")} {reg["rank"]}위(언급률 {reg["rate"]}%, {reg["mentions"]}/{reg["trials"]}회)입니다.</p>'
                + ai_compare_table(d["ai_reg"])
                + f'<p class="footnote">제주 지역 셀 집계 · ' + gr_link(gr_cat_region_url(c), "제주 지역 결과 원문") + ' '
                + f'<a href="../../{PAGE_OF[c["key"]]}/#jejuTitle">제주 지역 전체 순위 보기 →</a></p>'
                '</div></section>'
            )
        elif nat:
            reg_block = (
                '<section class="seo-section" aria-labelledby="regTitle"><div class="wrap">'
                f'<h2 id="regTitle">제주 지역 질문에서 {esc(name)}</h2>'
                f'<p class="p-desc">이번 회차 제주 지역 질문 「{esc(c["regional"]["text"])}」의 상위 8곳 안에는 {esc(name)}{josa(name, "이")} 이름을 올리지 못했습니다. '
                f'제주에서는 {c["regional"]["total_entities"]}곳이 언급되는 등 전국과 판도가 다릅니다.</p>'
                '<p class="seo-cta-line"><a class="btn btn-line btn-sm" href="../../jeju/">제주 우리 동네 리포트 보기 →</a> '
                + gr_link(gr_cat_region_url(c), "GenRank.com 제주 지역 결과 원문") + '</p>'
                '</div></section>'
            )

    # ---- ranking context ----
    ctx_rows = []
    if nat:
        for t in c["rankings"]["top"][:5]:
            ctx_rows.append(
                f'<tr{" class=\"is-self\"" if t["name"] == name else ""}><td class="tt-rank">{t["rank"]}</td>'
                f'<td class="tt-name">{brand_name_html(t["name"], 2, "brand-int")}</td>'
                f'<td class="tt-score">{esc(one(t["score"]))}</td><td class="tt-delta">{delta_chip(t.get("delta"), t.get("previous_rank"))}</td></tr>'
            )
        ctx_head = '<thead><tr><th scope="col">순위</th><th scope="col">브랜드</th><th scope="col">GenRank 점수</th><th scope="col">전주 대비</th></tr></thead>'
        ctx_title = f"{c['name']} 전국 TOP 5"
    else:
        for i, l in enumerate(c["regional"]["leaders"][:5]):
            ctx_rows.append(
                f'<tr{" class=\"is-self\"" if l["name"] == name else ""}><td class="tt-rank">{i + 1}</td>'
                f'<td class="tt-name">{brand_name_html(l["name"], 2, "brand-int")}</td>'
                f'<td class="tt-score">{l["rate"]}%</td><td class="tt-delta">{l["mentions"]}/{l["trials"]}회</td></tr>'
            )
        ctx_head = '<thead><tr><th scope="col">순위</th><th scope="col">제주 업체</th><th scope="col">언급률</th><th scope="col">언급/측정</th></tr></thead>'
        ctx_title = f"제주 {c['name']} TOP 5"
    ctx_block = (
        '<section class="seo-section" aria-labelledby="ctxTitle"><div class="wrap">'
        f'<h2 id="ctxTitle">{esc(ctx_title)} — 경쟁 구도</h2>'
        '<div class="top-table-wrap"><table class="top-table">' + ctx_head + '<tbody>' + "".join(ctx_rows) + '</tbody></table></div>'
        f'<p class="footnote">출처: GenRank.com — {esc(snap["week_start"])} 회차 · '
        + f'<a href="../../{page}/">{esc(c["label"])} 전체 리포트 보기 →</a></p>'
        '</div></section>'
    )

    # ---- GenRank deep links ----
    gr_links = [gr_link(gr_cat_url(c), f"GenRank.com ‘{c['name']}’ 카테고리 원문")]
    if nat:
        gr_links.insert(0, gr_link(gr_entity_url(nat.get("slug") or name), f"GenRank.com ‘{name}’ 업체 원문"))
    if has_regional(c):
        gr_links.append(gr_link(gr_cat_region_url(c), f"GenRank.com 제주 {c['name']} 지역 질문 원문"))
        if reg:
            gr_links.append(gr_link(gr_question_url(c["regional"]["slug"]), f"GenRank.com 질문 {c['regional']['slug']}"))
    gr_links.append(gr_link(gr_question_url(c["questions"]["feature_slug"]), f"GenRank.com 대표 질문 {c['questions']['feature_slug']}"))
    gr_block = (
        '<section class="seo-section" aria-labelledby="grTitle"><div class="wrap">'
        '<h2 id="grTitle">GenRank.com 원문 딥링크</h2>'
        f'<p class="seo-cta-line">{" ".join(gr_links)}</p>'
        f'<p class="footnote">수치는 <code>data/snapshot.json</code> 정적 스냅샷({esc(snap["week_start"])} 회차 · 방법론 v{esc(snap["methodology_version"])})에서 계산했습니다. '
        '모든 데이터 출처: GenRank.com.</p>'
        '</div></section>'
    )

    faq_visible = "".join(
        f'<details class="faq-item"><summary><strong>{esc(f["q"])}</strong></summary><p>{esc(f["a"])}</p></details>'
        for f in faq
    )

    rel_links = [f'<a class="btn btn-line btn-sm" href="../../{page}/">{esc(c["label"])} 리포트 →</a>',
                 '<a class="btn btn-line btn-sm" href="../../">전체 대시보드</a>']
    if has_regional(c):
        rel_links.append('<a class="btn btn-line btn-sm" href="../../jeju/">제주 우리 동네 리포트</a>')
    for qslug, _gr in Q_PAGES_BY_CAT.get(key, []):
        rel_links.append(f'<a class="btn btn-line btn-sm" href="../../q/{qslug}/">질문 리포트 /q/{esc(qslug)} →</a>')

    body = f"""{head_block(title, desc, canonical, BASE + '/assets/og-image.png', jsonld, 2, og_type="article")}
<body>
  <a class="skip-link" href="#main">본문으로 건너뛰기</a>
{ticker_html(2)}
{header_html(2)}
{subnav_html(2, "")}
  <main id="main">
    <section class="seo-hero">
      <div class="wrap">
        <p class="crumbs"><a class="back-link" href="../../{page}/">← {icon_svg(key, 'ico')} {esc(c['label'])} 리포트로 돌아가기</a> <span aria-hidden="true">·</span> <a href="../../">전체 대시보드</a></p>
        <p class="eyebrow"><span>브랜드별 AI 추천 리포트</span><span>{esc(c['label'])}</span><span>{esc(snap['week_start'])} 회차 · 방법론 v{esc(snap['methodology_version'])}</span></p>
        <h1>{esc(name)} — {esc(c['label'])} AI 6곳이 언급하는 비율</h1>
        <p class="lead">GenRank.com 한국어 인덱스 실데이터로 <b>{esc(name)}</b>{josa(name, '이')} ChatGPT · Claude · Gemini · 구글 AI 개요 · 네이버 AI 브리핑 · 네이버 AI 탭의 답변에서 각각 얼마나 언급되는지 비교했습니다. {esc(scope_word)} 기준 <b>{esc(rank_txt)}</b>.</p>
        <div class="seo-stats">{stats}</div>
        <p class="seo-cta-line"><a class="btn btn-primary" href="../../#diagnose">우리 가게 AI 추천 준비도 진단 (0~100점) →</a> <a class="btn btn-ghost" href="../../#cat={esc(key)}&amp;tab=matrix">메인에서 전체 매트릭스 보기</a></p>
      </div>
    </section>
{ai_block}
{reg_block}
{ctx_block}
{gr_block}
    <section class="seo-section" aria-labelledby="faqTitle"><div class="wrap">
      <h2 id="faqTitle">자주 묻는 질문</h2>
      <div class="faq-list">{faq_visible}</div>
    </div></section>
    <section class="seo-section" aria-labelledby="navTitle"><div class="wrap">
      <h2 id="navTitle">관련 리포트</h2>
      <p class="seo-cta-line">{''.join(rel_links)}</p>
      <p class="footnote">같은 업종의 다른 브랜드·질문 리포트: {branch_brand_links_html(key, slug, 2)}</p>
    </div></section>
  </main>
{footer_html(2)}
</body>
</html>
"""
    out_dir = ROOT / "brand" / slug
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "index.html").write_text(body, encoding="utf-8")
    return len(body)


# =====================================================================
# v4: 질문별 SEO 페이지 (q/<slug>/index.html)
# =====================================================================
def question_page_data(slug: str, key: str, gr_slug: str) -> dict:
    c = CAT_BY_KEY[key]
    if has_regional(c) and gr_slug == c["regional"]["slug"]:
        return {"kind": "regional", "c": c, "slug": slug, "gr_slug": gr_slug, "q": None, "feature": None}
    qq = next((x for x in c["questions"]["list"] if x["slug"] == gr_slug), None)
    feat = c.get("feature") if c.get("feature") and c["feature"]["slug"] == gr_slug else None
    return {"kind": "feature", "c": c, "slug": slug, "gr_slug": gr_slug, "q": qq, "feature": feat}


def write_question_page(slug: str, key: str, gr_slug: str):
    d = question_page_data(slug, key, gr_slug)
    c = d["c"]
    page = PAGE_OF[key]
    canonical = f"{BASE}/q/{slug}/"
    kind = d["kind"]

    if kind == "regional":
        r = c["regional"]
        qtext = r["text"]
        L = r["leaders"]
        top_names = ", ".join(x["name"] for x in L[:5])
        title = f"「{qtext}」 AI 6곳 실제 답변·추천 업체 비교 — 제주 {c['label']} | AI 사장님 레이더"
        desc = (f"GenRank.com 제주 지역 질문 「{qtext}」의 최근 4주 응답을 집계했습니다. {r['total_entities']}곳이 언급됐고 "
                f"1위 {L[0]['name']}({L[0]['rate']}%), 2위 {L[1]['name']}({L[1]['rate']}%). AI 6곳이 실제로 꼽은 곳과 답변 요약을 한 페이지에.")
        faq = [
            {"q": f"「{qtext}」에 AI 6곳이 가장 많이 꼽은 곳은?",
             "a": f"최근 4주 지역 질문 집계에서 {r['total_entities']}곳이 언급됐고 1위는 {L[0]['name']}(언급률 {L[0]['rate']}%, {L[0]['mentions']}/{L[0]['trials']}회), 2위는 {L[1]['name']}({L[1]['rate']}%)입니다."},
            {"q": "제주 지역 순위는 어떻게 집계되나요?",
             "a": "GenRank API v2에는 지역 전용 순위 엔드포인트가 없어, 지역 질문 셀(모델 6곳 × 4주 mentions/trials)을 합산한 자체 집계입니다."},
            {"q": "이 질문의 GenRank 원문은 어디서 보나요?",
             "a": f"GenRank.com 질문 페이지 /q/{r['slug']} 또는 지역 결과 페이지에서 확인할 수 있습니다."},
        ]
        jsonld = [
            {"@context": "https://schema.org", "@type": "Dataset",
             "name": f"「{qtext}」 AI 6곳 지역 질문 결과 (GenRank.com 한국어 인덱스, {snap['week_start']})",
             "description": desc, "url": canonical, "isBasedOn": gr_question_url(r["slug"]), "inLanguage": "ko",
             "temporalCoverage": snap["week_start"], "license": GEN + "/terms#data-license",
             "spatialCoverage": {"@type": "Place", "name": "제주특별자치도"},
             "distribution": {"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": BASE + "/data/snapshot.json"}},
            {"@context": "https://schema.org", "@type": "BreadcrumbList",
             "itemListElement": [
                 {"@type": "ListItem", "position": 1, "name": "AI 사장님 레이더", "item": BASE + "/"},
                 {"@type": "ListItem", "position": 2, "name": c["label"], "item": f"{BASE}/{page}/"},
                 {"@type": "ListItem", "position": 3, "name": qtext, "item": canonical}]},
            {"@context": "https://schema.org", "@type": "FAQPage",
             "mainEntity": [{"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": f["a"]}} for f in faq]},
        ]
        max_m = max(x["mentions"] for x in L) or 1
        leader_rows = "".join(
            f'<tr{" class=\"is-self\"" if i == 0 else ""}><td class="tt-rank">{i + 1}</td>'
            f'<td class="tt-name">{brand_name_html(l["name"], 2, "brand-int")}</td>'
            f'<td class="tt-score"><b>{l["rate"]}%</b></td><td class="tt-delta">{l["mentions"]}/{l["trials"]}회</td>'
            f'<td class="tt-bar"><span><i style="width:{max(6, round(l["mentions"] / max_m * 100))}%"></i></span></td></tr>'
            for i, l in enumerate(L)
        )
        stats = (
            f'<div><small>언급된 업체</small><strong>{r["total_entities"]}곳</strong><span>최근 4주 · 모델 6곳</span></div>'
            f'<div><small>1위</small><strong>{esc(L[0]["name"])}</strong><span>언급률 {L[0]["rate"]}%</span></div>'
            f'<div><small>2위</small><strong>{esc(L[1]["name"])}</strong><span>언급률 {L[1]["rate"]}%</span></div>'
            f'<div><small>1위 언급/측정</small><strong>{L[0]["mentions"]}/{L[0]["trials"]}회</strong><span>평균 {L[0].get("avg_rank", "—")}위</span></div>'
        )
        leaders_block = (
            '<section class="seo-section" aria-labelledby="leadTitle"><div class="wrap">'
            f'<h2 id="leadTitle">「{esc(qtext)}」 AI 6곳이 가장 많이 꼽은 곳 TOP {len(L)}</h2>'
            '<div class="top-table-wrap"><table class="top-table">'
            '<thead><tr><th scope="col">순위</th><th scope="col">제주 업체</th><th scope="col">언급률</th><th scope="col">언급/측정</th><th scope="col">언급 분포</th></tr></thead>'
            f'<tbody>{leader_rows}</tbody></table></div>'
            f'<p class="footnote">GenRank 지역 질문 <code>{esc(r["slug"])}</code>의 4주 셀을 합산한 자체 집계입니다. '
            + gr_link(gr_cat_region_url(c), f"GenRank.com 제주 {c['name']} 지역 결과 원문") + ' '
            + gr_link(gr_question_url(r["slug"]), f"GenRank.com 질문 /q/{r['slug']}") + '</p>'
            '</div></section>'
        )
        answers_block = (
            '<section class="seo-section" aria-labelledby="ansTitle"><div class="wrap">'
            f'<h2 id="ansTitle">AI 6곳의 실제 답변 요약</h2>'
            '<div class="ans-grid reg">' + "".join(answer_card_html(a, regional=True) for a in r["answers"]) + '</div>'
            f'<p class="footnote">GenRank 지역 질문 결과의 응답을 요약한 것입니다. 답변에 꼽힌 업체: <b>{esc(top_names)}</b> 등.</p>'
            '</div></section>'
        )
        gr_links = [gr_link(gr_question_url(r["slug"]), f"GenRank.com 질문 /q/{r['slug']} 원문"),
                    gr_link(gr_cat_region_url(c), f"GenRank.com 제주 {c['name']} 지역 결과 원문"),
                    gr_link(gr_region_url("jeju"), "GenRank.com 제주 지역 지수")]
        lead_txt = (f"GenRank.com 제주 지역 질문 「{qtext}」의 최근 4주 응답을 집계했습니다. AI 6곳이 <b>{r['total_entities']}곳</b>을 언급했고, "
                    f"1위 <b>{esc(L[0]['name'])}</b>의 언급률도 <b>{L[0]['rate']}%</b> — 나머지 {100 - L[0]['rate']:.1f}%는 비어 있습니다.")
    else:
        feat = d["feature"]
        qq = d["q"] or {}
        qtext = (feat or {}).get("text") or qq.get("text") or gr_slug
        answers = (feat or {}).get("answers") or []
        ask_models = [a["alias"] for a in answers if a.get("asks_region")]
        agg = {}
        for a in answers:
            seen = set()
            for e in (a.get("entities") or []):
                n = str(e)
                if n in seen:
                    continue
                seen.add(n)
                rec = agg.setdefault(n, {"count": 0, "models": []})
                rec["count"] += 1
                rec["models"].append(a["alias"])
        agg_sorted = sorted(agg.items(), key=lambda kv: (-kv[1]["count"], kv[0]))
        top_ents = [x[0] for x in agg_sorted[:5]]
        intent_ko = {"best": "추천·비교", "transactional": "구매·이용", "compare": "비교", "choose": "선택"}.get(qq.get("intent"), "질문")
        title = f"「{qtext}」 AI 6곳 실제 답변 비교 — {c['label']} | AI 사장님 레이더"
        desc = (f"GenRank.com {snap['week_start']} 회차 질문 「{qtext}」에 AI 6곳(ChatGPT·Claude·Gemini·구글 AI 개요·네이버 AI 브리핑·네이버 AI 탭)이 "
                + (f"실제로 꼽은 곳: {', '.join(top_ents[:4])} 등. " if top_ents else "답한 내용을 ")
                + "꼽은 곳과 답변 요약으로 비교했습니다.")
        faq = [{"q": f"「{qtext}」에 AI 6곳이 꼽은 곳은 어디인가요?",
                "a": (f"AI 6곳 답변에서 가장 많이 등장한 곳은 {', '.join(top_ents[:5])} 순입니다." if top_ents else "이 질문의 답변에서 특정 업체가 꼽히지 않았습니다.")}]
        if ask_models:
            faq.append({"q": "AI가 지역을 되묻는 답변이 있나요?",
                        "a": f"{', '.join(ask_models)}가 “어느 지역에서 찾으세요?”라고 되물었습니다. 질문에 지역명이 없으면 AI는 추천을 미룹니다."})
        faq.append({"q": "이 질문은 어떤 업종 질문인가요?",
                    "a": f"GenRank.com ‘{c['name']}’ 카테고리의 {intent_ko} 질문이며, 질문 원문은 /q/{gr_slug}에서 볼 수 있습니다."})
        jsonld = [
            {"@context": "https://schema.org", "@type": "Dataset",
             "name": f"「{qtext}」 AI 6곳 답변 비교 (GenRank.com 한국어 인덱스, {snap['week_start']})",
             "description": desc, "url": canonical, "isBasedOn": gr_question_url(gr_slug), "inLanguage": "ko",
             "temporalCoverage": snap["week_start"], "license": GEN + "/terms#data-license",
             "distribution": {"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": BASE + "/data/snapshot.json"}},
            {"@context": "https://schema.org", "@type": "BreadcrumbList",
             "itemListElement": [
                 {"@type": "ListItem", "position": 1, "name": "AI 사장님 레이더", "item": BASE + "/"},
                 {"@type": "ListItem", "position": 2, "name": c["label"], "item": f"{BASE}/{page}/"},
                 {"@type": "ListItem", "position": 3, "name": qtext, "item": canonical}]},
            {"@context": "https://schema.org", "@type": "FAQPage",
             "mainEntity": [{"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": f["a"]}} for f in faq]},
        ]
        stats = (
            f'<div><small>답한 AI</small><strong>{len(answers)}곳</strong><span>모델 6곳 기준</span></div>'
            f'<div><small>질문 유형</small><strong>{esc(intent_ko)}</strong><span>GenRank 질문 점수 {qq.get("score", 0)}</span></div>'
            f'<div><small>가장 많이 꼽힌 곳</small><strong>{esc(top_ents[0]) if top_ents else "—"}</strong><span>{agg_sorted[0][1]["count"] if agg_sorted else 0}개 AI 답변에 등장</span></div>'
            f'<div><small>지역 되묻기</small><strong>{len(ask_models)}곳</strong><span>{", ".join(ask_models) if ask_models else "없음"}</span></div>'
        )
        if agg_sorted:
            max_c = agg_sorted[0][1]["count"] or 1
            ent_rows = "".join(
                f'<tr{" class=\"is-self\"" if i == 0 else ""}><td class="tt-rank">{i + 1}</td>'
                f'<td class="tt-name">{brand_name_html(n, 2, "brand-int")}</td>'
                f'<td class="tt-score"><b>{rec["count"]}</b>개 AI</td>'
                f'<td class="tt-delta">{esc(", ".join(rec["models"]))}</td>'
                f'<td class="tt-bar"><span><i style="width:{max(8, round(rec["count"] / max_c * 100))}%"></i></span></td></tr>'
                for i, (n, rec) in enumerate(agg_sorted[:8])
            )
            leaders_block = (
                '<section class="seo-section" aria-labelledby="leadTitle"><div class="wrap">'
                f'<h2 id="leadTitle">「{esc(qtext)}」에서 AI 6곳이 가장 많이 꼽은 곳</h2>'
                '<div class="top-table-wrap"><table class="top-table">'
                '<thead><tr><th scope="col">순위</th><th scope="col">꼽힌 곳</th><th scope="col">꼽은 AI 수</th><th scope="col">꼽은 AI</th><th scope="col">비중</th></tr></thead>'
                f'<tbody>{ent_rows}</tbody></table></div>'
                '<p class="footnote">GenRank 질문 결과 응답의 ‘꼽은 곳’ 목록을 AI별로 한 번씩 집계했습니다(답변당 중복 제외).</p>'
                '</div></section>'
            )
        else:
            leaders_block = (
                '<section class="seo-section" aria-labelledby="leadTitle"><div class="wrap">'
                f'<h2 id="leadTitle">「{esc(qtext)}」에서 AI가 꼽은 곳</h2>'
                '<p class="p-desc">이 질문의 AI 답변에서는 특정 업체가 뚜렷하게 꼽히지 않았습니다. '
                + (f"대신 {', '.join(ask_models)}가 지역을 되물었습니다." if ask_models else "답변 요약은 아래에서 확인하세요.") + '</p>'
                '</div></section>'
            )
        answers_block = (
            '<section class="seo-section" aria-labelledby="ansTitle"><div class="wrap">'
            f'<h2 id="ansTitle">「{esc(qtext)}」 AI 6곳 실제 답변</h2>'
            + ('<div class="insight">' + ", ".join(f"<b>{esc(a)}</b>" for a in ask_models)
               + '가 “어느 지역에서 찾으세요?”라고 되물었습니다. 지역명 없는 질문에서는 AI가 추천을 미룹니다.</div>' if ask_models else "")
            + '<div class="ans-grid">' + "".join(answer_card_html(a) for a in answers) + '</div>'
            '<p class="footnote">GenRank 질문 결과(<code>/questions/{esc(gr_slug)}/results</code>) 응답을 780자 이내로 요약한 것입니다. '
            + gr_link(gr_question_url(gr_slug), f"GenRank.com 「{qtext}」 결과 원문") + '</p>'
            '</div></section>'
        )
        gr_links = [gr_link(gr_question_url(gr_slug), f"GenRank.com 질문 /q/{gr_slug} 원문"),
                    gr_link(gr_cat_url(c), f"GenRank.com ‘{c['name']}’ 카테고리 원문")]
        if has_regional(c):
            gr_links.append(gr_link(gr_cat_region_url(c), f"GenRank.com 제주 {c['name']} 지역 결과 원문"))
        lead_txt = (f"GenRank.com 한국어 인덱스의 질문 「{qtext}」에 ChatGPT · Claude · Gemini · 구글 AI 개요 · 네이버 AI 브리핑 · 네이버 AI 탭이 "
                    f"<b>{len(answers)}개 답변</b>으로 응답했습니다. "
                    + (f"가장 많이 꼽힌 곳은 <b>{esc(top_ents[0])}</b>({agg_sorted[0][1]['count']}개 AI)입니다. " if top_ents else "")
                    + (f"{', '.join(ask_models)}는 지역을 되물었습니다." if ask_models else ""))

    faq_visible = "".join(
        f'<details class="faq-item"><summary><strong>{esc(f["q"])}</strong></summary><p>{esc(f["a"])}</p></details>'
        for f in faq
    )
    gr_block = (
        '<section class="seo-section" aria-labelledby="grTitle"><div class="wrap">'
        '<h2 id="grTitle">GenRank.com 원문 딥링크</h2>'
        f'<p class="seo-cta-line">{" ".join(gr_links)}</p>'
        f'<p class="footnote">수치는 <code>data/snapshot.json</code> 정적 스냅샷({esc(snap["week_start"])} 회차 · 방법론 v{esc(snap["methodology_version"])})에서 계산했습니다. 모든 데이터 출처: GenRank.com.</p>'
        '</div></section>'
    )
    rel_links = [f'<a class="btn btn-line btn-sm" href="../../{page}/">{esc(c["label"])} 리포트 →</a>',
                 '<a class="btn btn-line btn-sm" href="../../">전체 대시보드</a>']
    for bslug, bname in BRAND_PAGES_BY_CAT.get(key, []):
        rel_links.append(f'<a class="btn btn-line btn-sm" href="../../brand/{bslug}/">{esc(bname)} 브랜드 리포트 →</a>')
    for other, _gr in Q_PAGES_BY_CAT.get(key, []):
        if other != slug:
            rel_links.append(f'<a class="btn btn-line btn-sm" href="../../q/{other}/">질문 리포트 /q/{esc(other)} →</a>')

    body = f"""{head_block(title, desc, canonical, BASE + '/assets/og-image.png', jsonld, 2, og_type="article")}
<body>
  <a class="skip-link" href="#main">본문으로 건너뛰기</a>
{ticker_html(2)}
{header_html(2)}
{subnav_html(2, "")}
  <main id="main">
    <section class="seo-hero">
      <div class="wrap">
        <p class="crumbs"><a class="back-link" href="../../{page}/">← {icon_svg(key, 'ico')} {esc(c['label'])} 리포트로 돌아가기</a> <span aria-hidden="true">·</span> <a href="../../">전체 대시보드</a></p>
        <p class="eyebrow"><span>질문별 AI 답변 리포트</span><span>{esc(c['label'])}</span><span>{esc(snap['week_start'])} 회차 · 방법론 v{esc(snap['methodology_version'])}</span></p>
        <h1>「{esc(qtext)}」 — AI 6곳은 실제로 뭐라고 답했나</h1>
        <p class="lead">{lead_txt}</p>
        <div class="seo-stats">{stats}</div>
        <p class="seo-cta-line"><a class="btn btn-primary" href="../../#cat={esc(key)}&amp;tab=report">이 업종 처방전·실제 답변 보기 →</a> <a class="btn btn-ghost" href="../../#diagnose">우리 가게 준비도 진단</a></p>
      </div>
    </section>
{leaders_block}
{answers_block}
{gr_block}
    <section class="seo-section" aria-labelledby="faqTitle"><div class="wrap">
      <h2 id="faqTitle">자주 묻는 질문</h2>
      <div class="faq-list">{faq_visible}</div>
    </div></section>
    <section class="seo-section" aria-labelledby="navTitle"><div class="wrap">
      <h2 id="navTitle">관련 리포트</h2>
      <p class="seo-cta-line">{''.join(rel_links)}</p>
      <p class="footnote">질문 원문 slug: <code>{esc(gr_slug)}</code> · 브랜드별 리포트도 함께 보세요.</p>
    </div></section>
  </main>
{footer_html(2)}
</body>
</html>
"""
    out_dir = ROOT / "q" / slug
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "index.html").write_text(body, encoding="utf-8")
    return len(body)


# =====================================================================
# sitemap / robots
# =====================================================================
def write_sitemap_robots():
    urls = [(BASE + "/", "1.0", "weekly")]
    urls += [(f"{BASE}/{s}/", "0.8", "weekly") for s, _ in CAT_PAGES]
    urls.append((BASE + "/jeju/", "0.8", "weekly"))
    urls += [(f"{BASE}/brand/{s}/", "0.7", "weekly") for s, _k, _n in BRAND_PAGES]
    urls += [(f"{BASE}/q/{s}/", "0.7", "weekly") for s, _k, _g in QUESTION_PAGES]
    lastmod = str(snap.get("generated_at", ""))[:10] or "2026-12-31"
    items = "".join(
        f"  <url>\n    <loc>{u}</loc>\n    <lastmod>{lastmod}</lastmod>\n    <changefreq>{cf}</changefreq>\n    <priority>{p}</priority>\n  </url>\n"
        for u, p, cf in urls
    )
    sitemap = ('<?xml version="1.0" encoding="UTF-8"?>\n'
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + items + '</urlset>\n')
    (ROOT / "sitemap.xml").write_text(sitemap, encoding="utf-8")
    robots = ("User-agent: *\nAllow: /\n\n"
              f"Sitemap: {BASE}/sitemap.xml\n")
    (ROOT / "robots.txt").write_text(robots, encoding="utf-8")


def main():
    sizes = {}
    sizes["index.html"] = write_index()
    for slug, key in CAT_PAGES:
        sizes[f"{slug}/index.html"] = write_category_page(slug, CAT_BY_KEY[key])
    sizes["jeju/index.html"] = write_jeju_page()
    for slug, key, name in BRAND_PAGES:
        sizes[f"brand/{slug}/index.html"] = write_brand_page(slug, key, name)
    for slug, key, gr_slug in QUESTION_PAGES:
        sizes[f"q/{slug}/index.html"] = write_question_page(slug, key, gr_slug)
    write_sitemap_robots()
    print("built:")
    for k, v in sizes.items():
        print(f"  {k:36s} {v / 1024:8.1f} KB")
    # sanity: no loading placeholder
    pages = [ROOT / "index.html"] + [ROOT / s / "index.html" for s, _ in CAT_PAGES] + [ROOT / "jeju" / "index.html"]
    pages += [ROOT / "brand" / s / "index.html" for s, _k, _n in BRAND_PAGES]
    pages += [ROOT / "q" / s / "index.html" for s, _k, _g in QUESTION_PAGES]
    for p in pages:
        txt = p.read_text(encoding="utf-8")
        if "불러오는 중" in txt:
            print(f"WARN: '불러오는 중' found in {p}", file=sys.stderr)


if __name__ == "__main__":
    main()
