#!/usr/bin/env python3
"""AI 사장님 레이더 — GenRank API v2 데이터 수집 → data/snapshot.json 변환 스크립트

흐름:  scripts/genrank_api.py (GET https://www.genrank.com/api/v2/...)  →  이 스크립트가 가공  →  data/snapshot.json

- 실제 HTTP 호출·인증·재시도·스키마 검증은 `scripts/genrank_api.py` 의 `GenRankClient` 한 곳에서만 한다.
- GENRANK_API_KEY 는 `scripts/genrank_api.py` 가 환경변수(또는 .env)에서만 읽고, 어떤 파일·로그·스냅샷에도 남기지 않는다.
- 응답 원문은 `.cache/api/` 에 캐시된다( .gitignore 대상, 배포 금지 ). 재실행 시 캐시를 재사용한다.
- 결과물: `data/snapshot.json` (정적 웹앱이 fetch 하는 유일한 데이터 파일 — source_api·fetched_at·week 기록)

사용법:
    export GENRANK_API_KEY=...        # 또는 .env 파일에 기재
    python3 scripts/fetch_data.py
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.parse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from genrank_api import (  # `python3 scripts/fetch_data.py` 로 실행할 때
        API_BASE,
        GenRankAPIError,
        GenRankClient,
        GenRankConfigError,
        GenRankError,
        load_dotenv,
    )
except ImportError:  # `python3 -m scripts.fetch_data` 형태로 부를 때
    from scripts.genrank_api import (  # type: ignore
        API_BASE,
        GenRankAPIError,
        GenRankClient,
        GenRankConfigError,
        GenRankError,
        load_dotenv,
    )

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / ".cache" / "api"
OUT_PATH = ROOT / "data" / "snapshot.json"
LANG = "ko"
REGION_SLUG = "jeju"
KST = timezone(timedelta(hours=9))

# 소상공인 친화 대표 업종 — 모두 GenRank 한국어 인덱스에 실제 존재하고,
# 2026-12-27 회차 기준 전국·제주 지역 질문이 함께 측정된 카테고리만 골랐다.
CATEGORIES = [
    {"key": "places-cafes", "emoji": "☕", "label": "카페·베이커리", "blurb": "동네 카페·베이커리·디저트"},
    {"key": "places-dining-korean", "emoji": "🍚", "label": "한식당", "blurb": "한식당·백반·국밥·고기집"},
    {"key": "services-beauty-hair", "emoji": "💇", "label": "미용실", "blurb": "헤어살롱·바버 주변 경쟁"},
    {"key": "services-health-dental", "emoji": "🦷", "label": "치과", "blurb": "동네 치과·임플란트·교정"},
    {"key": "services-fitness-gyms", "emoji": "🏋️", "label": "헬스장", "blurb": "헬스·크로스핏·피트니스"},
    {"key": "places-study-cafes", "emoji": "📚", "label": "스터디카페", "blurb": "스터디카페·독서실·조용한 공간"},
    {"key": "services-pets-grooming", "emoji": "🐕", "label": "반려동물 미용", "blurb": "트리밍·목욕·펫살롱"},
    {"key": "services-beauty-nails", "emoji": "💅", "label": "네일샵", "blurb": "네일아트·젤네일·속눈썹"},
]

# 지역(제주) 데이터는 회차 호출을 아껴 대표 4개 업종에만 붙인다.
REGIONAL_KEYS = {"places-cafes", "places-dining-korean", "services-beauty-hair", "places-study-cafes"}

MODEL_ALIASES = {
    "openai/gpt-6-luna": "ChatGPT",
    "anthropic/claude-haiku-5.5": "Claude",
    "google/gemini-3.5-flash-lite": "Gemini",
    "serpapi/google-ai-overview": "구글 AI 개요",
    "serpapi/naver-ai-overview": "네이버 AI 브리핑",
    "serpapi/naver-ai-mode": "네이버 AI 탭",
}

# 이 스크립트가 따로 세는 값(일부 엔드포인트는 질문 수만큼 쿼터를 차감) — 요청/재시도 통계는 GenRankClient.stats 에 있다.
STATE = {"quota_units": 0}
CLIENT: GenRankClient | None = None


def api_get(path: str, *, ttl_days: int = 30) -> dict:
    """GenRank API v2 GET 한 건 — 실제 호출은 `scripts/genrank_api.py` 의 GenRankClient 가 한다.

        GET https://www.genrank.com/api/v2{path}
        Authorization: Bearer <GENRANK_API_KEY>   (환경변수에서만 읽음)

    캐시(.cache/api, TTL 30일) → 분당 한도 대기 → 재시도(429 RATE_LIMITED·5xx·네트워크) →
    JSON·스키마 검증 → 캐시 저장 → 반환. 실패는 GenRankError 로 올라와 여기서 종료한다.
    """
    global CLIENT
    if CLIENT is None:
        CLIENT = GenRankClient(cache_dir=CACHE_DIR, ttl_days=ttl_days)
    try:
        return CLIENT.get(path)
    except (GenRankConfigError, GenRankAPIError, GenRankError) as e:
        raise SystemExit(str(e))


def clean_text(s: str, limit: int) -> str:
    s = (s or "").replace("\r", "").replace("**", "")
    lines = []
    for ln in s.split("\n"):
        # 마크다운 표 구분선(|---|---|)은 응답 요약에서 걸러낸다
        if "-" in ln and re.fullmatch(r"\s*\|?[\s:\-|]+\|?\s*", ln):
            continue
        ln = re.sub(r"^\s{0,3}#{1,4}\s+", "", ln).rstrip()
        lines.append(ln)
    s = "\n".join(lines)
    s = re.sub(r"[ \t]+\n", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    if len(s) > limit:
        cut = s[:limit].rsplit(" ", 1)[0].rstrip()
        s = cut + "…"
    return s


def alias_of(model_id: str, name: str) -> str:
    return MODEL_ALIASES.get(model_id, name)


# --------------------------------------------------------------------------- #
# 변환
# --------------------------------------------------------------------------- #

def build_snapshot() -> dict:
    runs = api_get(f"/runs?language={LANG}")
    cats_all = api_get(f"/categories?language={LANG}")
    regions = api_get(f"/regions?language={LANG}")

    # 최신 완료 회차 (가장 질문이 많이 완료된 run)
    completed = [r for r in runs.get("runs", []) if r.get("status") == "completed"]
    completed.sort(key=lambda r: (r.get("week_start") or "", r.get("questions_completed") or 0), reverse=True)
    latest = completed[0] if completed else {}
    week_start = latest.get("week_start")

    cat_index = {c["key"]: c for c in cats_all.get("categories", [])}
    region_list = regions.get("regions", [])
    region_by_slug = {r["slug"]: r for r in region_list}
    jeju = region_by_slug.get(REGION_SLUG, {})
    jeju_id = jeju.get("id")

    out_categories = []
    national_slugs: list[str] = []
    regional_slugs: list[str] = []
    question_meta: dict[str, dict] = {}
    methodology_version = None

    for cfg in CATEGORIES:
        key = cfg["key"]
        if key not in cat_index:
            print(f"  ! 카테고리 없음, 건너뜀: {key}", file=sys.stderr)
            continue

        rankings = api_get(f"/categories/{key}/rankings?language={LANG}&limit=12")
        if methodology_version is None:
            methodology_version = rankings.get("methodology_version")
        matrix = api_get(f"/categories/{key}/matrix?language={LANG}&limit=10")
        citations = api_get(f"/categories/{key}/citations?language={LANG}&limit=8&urls=2")
        questions = api_get(f"/categories/{key}/questions?language={LANG}&limit=30")

        # ---- 순위
        top = []
        for r in rankings.get("rankings", [])[:10]:
            prev = r.get("previous_rank")
            rank = r.get("rank")
            delta = (prev - rank) if prev is not None else None
            top.append({
                "rank": rank,
                "name": r.get("name"),
                "slug": r.get("slug"),
                "score": round(r.get("score") or 0, 1),
                "previous_rank": prev,
                "delta": delta,
            })

        # ---- 매트릭스
        surfaces_raw = matrix.get("surfaces", [])
        surfaces = []
        for s in surfaces_raw:
            surfaces.append({
                "model_id": s.get("model_id"),
                "name": s.get("name"),
                "alias": alias_of(s.get("model_id", ""), s.get("name", "")),
                "weight": s.get("weight"),
                "role": s.get("role"),
            })
        alias_by_model = {s["model_id"]: s["alias"] for s in surfaces}
        rows = []
        for row in matrix.get("rows", [])[:10]:
            cells = []
            for c in row.get("cells", []):
                trials = c.get("trials") or 0
                mentions = c.get("mentions") or 0
                cells.append({
                    "model_id": c.get("model_id"),
                    "alias": alias_by_model.get(c.get("model_id"), c.get("model_id")),
                    "mentions": mentions,
                    "trials": trials,
                    "pct": round((mentions / trials * 100), 1) if trials else None,
                })
            tot = row.get("total") or {}
            rows.append({
                "rank": row.get("rank"),
                "name": row.get("name"),
                "slug": row.get("slug"),
                "cells": cells,
                "total_mentions": tot.get("mentions"),
                "total_trials": tot.get("trials"),
            })

        # ---- 인용 출처
        answers = []
        for a in citations.get("answers", []):
            answers.append({
                "model_id": a.get("model_id"),
                "alias": alias_of(a.get("model_id", ""), a.get("model_id", "")),
                "asked": a.get("asked"),
                "answers": a.get("answers"),
                "cited_answers": a.get("cited_answers"),
            })
        types = []
        for t in citations.get("types", []):
            resp_sum = sum((m.get("responses") or 0) for m in t.get("by_model", []))
            ans_sum = sum((m.get("answers") or 0) for m in t.get("by_model", []))
            if resp_sum > 0:
                types.append({"type": t.get("type"), "responses": resp_sum, "answers": ans_sum})
        types.sort(key=lambda x: x["responses"], reverse=True)

        domains = []
        for d in citations.get("domains", [])[:8]:
            by_model = []
            for m in d.get("by_model", []):
                if (m.get("responses") or 0) > 0:
                    by_model.append({
                        "alias": alias_of(m.get("model_id", ""), m.get("model_id", "")),
                        "responses": m.get("responses"),
                    })
            urls = [
                {"url": u.get("url"), "title": clean_text(u.get("title") or "", 90), "responses": u.get("responses")}
                for u in (d.get("urls") or [])[:2]
            ]
            domains.append({
                "domain": d.get("domain"),
                "type": d.get("type"),
                "responses": d.get("responses"),
                "questions": d.get("questions"),
                "models": d.get("models"),
                "by_model": by_model,
                "urls": urls,
            })

        # ---- 질문
        q_list = [q for q in questions.get("questions", []) if q.get("status") == "active" and not q.get("region_id")]
        q_list.sort(key=lambda q: ((q.get("rank") or {}).get("score") or 0, q.get("weeks_measured") or 0), reverse=True)
        q_best = [q for q in q_list if q.get("intent") == "best"] or q_list
        feature_q = q_best[0] if q_best else None
        feature_slug = feature_q.get("slug") if feature_q else None
        if feature_slug:
            national_slugs.append(feature_slug)
            question_meta[feature_slug] = {"key": key, "text": feature_q.get("text"), "scope": "national"}

        q_brief = [
            {
                "slug": q.get("slug"),
                "text": q.get("text"),
                "intent": q.get("intent"),
                "weeks_measured": q.get("weeks_measured"),
                "score": round((q.get("rank") or {}).get("score") or 0, 1),
            }
            for q in q_list[:5]
        ]

        # ---- 지역(제주) 질문
        regional = None
        if key in REGIONAL_KEYS:
            rq = api_get(f"/categories/{key}/questions?language={LANG}&region_id={REGION_SLUG}&limit=10")
            rq_list = [q for q in rq.get("questions", []) if q.get("status") == "active"]
            rq_list.sort(key=lambda q: ((q.get("gate") or {}).get("published") is True, q.get("weeks_measured") or 0), reverse=True)
            if rq_list:
                rqq = rq_list[0]
                regional = {
                    "region_slug": REGION_SLUG,
                    "region_name": jeju.get("name_ko", "제주특별자치도"),
                    "slug": rqq.get("slug"),
                    "text": rqq.get("text"),
                    "gate": rqq.get("gate"),
                    "weeks_measured": rqq.get("weeks_measured"),
                }
                regional_slugs.append(rqq.get("slug"))
                question_meta[rqq.get("slug")] = {"key": key, "text": rqq.get("text"), "scope": "regional"}

        out_categories.append({
            "key": key,
            "emoji": cfg["emoji"],
            "label": cfg["label"],
            "blurb": cfg["blurb"],
            "name": rankings.get("category", {}).get("name_ko") or cat_index[key].get("name_ko"),
            "name_en": rankings.get("category", {}).get("name_en") or cat_index[key].get("name_en"),
            "level": rankings.get("category", {}).get("level"),
            "category_questions": cat_index[key].get("questions"),
            "category_regional_questions": cat_index[key].get("regional_questions"),
            "category_brands": cat_index[key].get("brands"),
            "rankings": {
                "week_start": rankings.get("week_start"),
                "previous_week": rankings.get("previous_week"),
                "total": rankings.get("total"),
                "top": top,
            },
            "matrix": {
                "window": matrix.get("window"),
                "surfaces": surfaces,
                "rows": rows,
            },
            "citations": {
                "week_start": citations.get("week_start"),
                "weeks": (citations.get("weeks") or [])[:10],
                "answers": answers,
                "types": types[:5],
                "domains": domains,
            },
            "questions": {
                "feature_slug": feature_slug,
                "list": q_brief,
            },
            "regional": regional,
            "_feature_text": feature_q.get("text") if feature_q else None,
        })

    # ---- 대표 질문 실제 AI 6곳 답변 (벌크 1회)
    def fetch_results(slugs: list[str], region: str | None) -> dict:
        if not slugs:
            return {}
        path = "/questions/results?slugs=" + urllib.parse.quote(",".join(slugs)) + f"&language={LANG}"
        if region:
            path += f"&region_id={region}"
        res = api_get(path)
        # 벌크는 질문 수만큼 일일 쿼터를 소모한다 (문서 기준)
        STATE["quota_units"] += len(slugs) - 1
        return {r["question"]["slug"]: r for r in res.get("results", [])}

    national_results = fetch_results(national_slugs, None)
    regional_results = fetch_results(regional_slugs, REGION_SLUG)

    for cat in out_categories:
        key = cat["key"]
        fslug = cat["questions"]["feature_slug"]
        res = national_results.get(fslug)
        feature = None
        if res:
            models_meta = {m["model_id"]: m for m in res.get("models", [])}
            surf_meta = {s["model_id"]: s for s in cat["matrix"]["surfaces"]}
            answers_out = []
            for resp in res.get("responses", []):
                mid = resp.get("model_id")
                mname = (models_meta.get(mid) or {}).get("name", mid)
                ents = sorted(resp.get("entities") or [], key=lambda e: e.get("rank") or 99)[:6]
                doms = []
                for c in resp.get("citations") or []:
                    dom = c.get("domain")
                    if dom and dom not in doms:
                        doms.append(dom)
                    if len(doms) >= 4:
                        break
                answers_out.append({
                    "model_id": mid,
                    "alias": alias_of(mid, mname),
                    "name": mname,
                    "status": resp.get("status"),
                    "excerpt": clean_text(resp.get("response_text") or "", 780),
                    "asks_region": len((resp.get("response_text") or "").strip()) < 240
                    and ("어느 지역" in (resp.get("response_text") or "") or "지역을 알려" in (resp.get("response_text") or "")),
                    "entities": [e.get("name") for e in ents],
                    "domains": doms,
                })
            order = {s["model_id"]: i for i, s in enumerate(cat["matrix"]["surfaces"])}
            answers_out.sort(key=lambda a: order.get(a["model_id"], 99))
            feature = {
                "slug": fslug,
                "text": res.get("question", {}).get("text") or cat.get("_feature_text"),
                "week_start": res.get("week_start"),
                "models_count": len(res.get("models", [])),
                "answers": answers_out,
            }
        cat["feature"] = feature
        cat.pop("_feature_text", None)

        # ---- 지역 결과 집계 (제주)
        reg = cat.get("regional")
        if reg and reg.get("slug") in regional_results:
            rres = regional_results[reg["slug"]]
            models_meta = {m["model_id"]: m for m in rres.get("models", [])}
            model_ids = [m["model_id"] for m in rres.get("models", [])]
            models_list = [
                {"model_id": mid, "name": models_meta[mid].get("name"), "alias": alias_of(mid, models_meta[mid].get("name", mid)), "weight": models_meta[mid].get("weight")}
                for mid in model_ids
            ]
            name_by_id = {e["id"]: e["name"] for e in rres.get("entities", [])}
            agg = defaultdict(lambda: {"mentions": 0, "trials": 0, "rank_w": 0.0, "rank_n": 0, "by_model": defaultdict(int), "by_model_trials": defaultdict(int)})
            for cell in rres.get("cells_4w", {}).get("cells", []):
                eid = cell.get("entity_id")
                mid = cell.get("model_id")
                m = cell.get("mentions") or 0
                t = cell.get("trials") or 0
                a = agg[eid]
                a["mentions"] += m
                a["trials"] += t
                a["by_model"][mid] += m
                a["by_model_trials"][mid] += t
                if cell.get("mean_rank") is not None and m > 0:
                    a["rank_w"] += float(cell["mean_rank"]) * m
                    a["rank_n"] += m
            leaders = []
            for eid, a in agg.items():
                if a["mentions"] <= 0:
                    continue
                leaders.append({
                    "name": name_by_id.get(eid, "(알 수 없음)"),
                    "mentions": a["mentions"],
                    "trials": a["trials"],
                    "rate": round(a["mentions"] / a["trials"] * 100, 1) if a["trials"] else None,
                    "avg_rank": round(a["rank_w"] / a["rank_n"], 2) if a["rank_n"] else None,
                    "by_model": [a["by_model"].get(mid, 0) for mid in model_ids],
                    "by_model_trials": [a["by_model_trials"].get(mid, 0) for mid in model_ids],
                })
            leaders.sort(key=lambda x: (-x["mentions"], x["avg_rank"] if x["avg_rank"] is not None else 99, x["name"]))
            top_leaders = leaders[:8]

            per_model = []
            for mid in model_ids:
                mx = 0
                for eid, a in agg.items():
                    mx = max(mx, a["by_model"].get(mid, 0))
                tops = [
                    {"name": name_by_id.get(eid, ""), "mentions": a["by_model"].get(mid, 0)}
                    for eid, a in agg.items() if a["by_model"].get(mid, 0) > 0
                ]
                tops.sort(key=lambda x: (-x["mentions"], x["name"]))
                per_model.append({
                    "model_id": mid,
                    "alias": alias_of(mid, models_meta[mid].get("name", mid)),
                    "leaders": tops[:3],
                })

            answers_out = []
            for resp in rres.get("responses", []):
                mid = resp.get("model_id")
                answers_out.append({
                    "model_id": mid,
                    "alias": alias_of(mid, models_meta.get(mid, {}).get("name", mid)),
                    "status": resp.get("status"),
                    "excerpt": clean_text(resp.get("response_text") or "", 320),
                })

            reg.update({
                "week_start": rres.get("week_start"),
                "total_entities": len(rres.get("entities", [])),
                "models": models_list,
                "mentioned_entities": len(leaders),
                "leaders": top_leaders,
                "per_model": per_model,
                "answers": answers_out,
            })
        cat["regional"] = reg

    # ---- 지역/인덱스 요약
    regions_out = []
    for r in region_list:
        leaves = r.get("leaves") or []
        if not leaves:
            continue
        regions_out.append({
            "slug": r.get("slug"),
            "name": r.get("name_ko"),
            "level": r.get("level"),
            "leaves": len(leaves),
            "weeks_measured_max": max((l.get("weeks_measured") or 0) for l in leaves),
            "is_focus": r.get("slug") == REGION_SLUG,
        })
    regions_out.sort(key=lambda x: (not x["is_focus"], -x["leaves"], x["name"]))

    prev_week = out_categories[0]["rankings"]["previous_week"] if out_categories else None
    generated_at = datetime.now(KST).isoformat(timespec="seconds")
    # fetched_at = 이 스냅샷이 사용한 GenRank API 응답을 실제로 받아 온 시각(캐시면 그 캐시의 수집 시각)
    api_fetched_at = (CLIENT.stats.get("latest_fetched_at") if CLIENT else None) or generated_at
    snapshot = {
        "source": "GenRank.com",
        "source_url": "https://www.genrank.com",
        "source_api": API_BASE,  # 실제 호출 베이스: https://www.genrank.com/api/v2 (scripts/genrank_api.py)
        "api": "GenRank API v2",
        "language": LANG,
        "fetched_at": api_fetched_at,
        "week": week_start,
        "generated_at": generated_at,
        "week_start": week_start,
        "previous_week": prev_week,
        "methodology_version": methodology_version,
        "run": {
            "week_start": latest.get("week_start"),
            "status": latest.get("status"),
            "trigger_type": latest.get("trigger_type"),
            "questions_total": latest.get("questions_total"),
            "questions_completed": latest.get("questions_completed"),
            "completed_at": latest.get("completed_at"),
            "runs_this_week": sum(1 for r in runs.get("runs", []) if r.get("week_start") == week_start),
        },
        "index": {
            "categories_total": len(cats_all.get("categories", [])),
            "regions_total": len(region_list),
            "regions_with_data": len(regions_out),
            "regional_pairs": sum(len(r.get("leaves") or []) for r in region_list),
        },
        "regions": regions_out,
        "categories": out_categories,
        "notes": {
            "regional_method": "제주 지역은 API에 전용 순위 엔드포인트가 없어, 지역 질문(`{leaf}--jeju`)의 4주 셀(모델별 mentions/trials)을 합산해 집계했습니다. 전국 순위는 GenRank 공식 순위입니다.",
            "aliases": "모델명 표기는 GenRank 응답의 name을 기준으로 하되, 읽기 쉽게 짧은 별칭(ChatGPT 등)을 함께 표시합니다.",
        },
    }
    return snapshot


def main() -> None:
    load_dotenv(ROOT)
    t0 = time.time()
    snap = build_snapshot()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(snap, ensure_ascii=False, indent=1), encoding="utf-8")
    size = OUT_PATH.stat().st_size
    st = CLIENT.stats if CLIENT else {}
    print(f"snapshot.json 저장 완료 · {size/1024:.1f} KB · source_api {snap['source_api']} · week {snap['week']}")
    print(f"카테고리 {len(snap['categories'])}개 · week_start {snap['week_start']} · 질문 {snap['run'].get('questions_completed')}건 완료 회차")
    print(f"이번 실행 네트워크 요청 {st.get('requests', 0)}건 · 캐시 적중 {st.get('cache_hits', 0)}건 · 재시도 {st.get('retries', 0)}회 · 일일쿼터 소모 추정 {st.get('requests', 0) + max(0, STATE['quota_units'])} · 남은 일일쿼터 {st.get('quota_remaining')} · {time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
