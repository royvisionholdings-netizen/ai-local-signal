#!/usr/bin/env python3
"""GenRank.com API v2 클라이언트 — AI 사장님 레이더의 유일한 GenRank API 호출 지점.

이 파일 하나가 `https://www.genrank.com/api/v2` 로 나가는 모든 HTTP 요청을 담당한다.

  1) 인증   : 환경변수 `GENRANK_API_KEY` (또는 로컬 `.env`, .gitignore 대상)에서만 읽는다.
              키는 Authorization: Bearer 헤더에만 쓰고 로그·캐시·스냅샷·화면에는 절대 남기지 않는다.
  2) 호출   : urllib.request 로 `GET {API_BASE}{path}` (예: /runs?language=ko,
              /categories/places-cafes/rankings?language=ko&limit=12)
  3) 검증   : JSON 파싱 실패 · 오류 응답({"error","code"}) · 필수 키 누락(스키마 불일치) ·
              빈 응답을 각각 구분해 예외(GenRankResponseError)로 올린다.
  4) 재시도 : 429(RATE_LIMITED) · 5xx(UNAVAILABLE 등) · 네트워크 타임아웃은
              Retry-After 또는 지수 백오프(1s → 2s → 4s)로 최대 max_retries 회 재시도한다.
              400/401/403/404 와 429 QUOTA_EXCEEDED(일·월 쿼터 소진)는 즉시 실패한다.
  5) 캐시   : 응답 원문은 `.cache/api/*.json`(TTL 30일, .gitignore)에 저장해 재실행 시 API를 다시 부르지 않는다.
  6) 속도   : 분당 한도(응답 헤더 X-RateLimit-Limit, 기본 30회)를 슬라이딩 62초 창으로 자체 조절한다.
  7) 진단   : `python3 scripts/genrank_api.py --check` → GET /runs?language=ko 1회로
              키·스키마·최신 완료 회차를 확인한다. 키 값은 어떤 경우에도 출력하지 않는다.

사용 예:
    from genrank_api import GenRankClient, API_BASE
    client = GenRankClient(cache_dir=Path(".cache/api"))
    runs = client.get("/runs?language=ko")        # GET https://www.genrank.com/api/v2/runs?language=ko
    cats = client.get("/categories?language=ko")  # GET https://www.genrank.com/api/v2/categories?language=ko
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

API_BASE = "https://www.genrank.com/api/v2"
API_SOURCE = "GenRank.com"
API_DOCS = "https://www.genrank.com/api/v2/docs.md"
KEY_ENV = "GENRANK_API_KEY"
DEFAULT_LANGUAGE = "ko"
USER_AGENT = "ai-local-signal/5.0 (+https://github.com/royvisionholdings-netizen/ai-local-signal)"
KST = timezone(timedelta(hours=9))

# 이 앱이 실제로 호출하는 GenRank API v2 경로 (README 「사용한 GenRank API v2 경로」 표와 1:1)
ENDPOINTS = {
    "/runs": "최신 완료 회차(week_start·질문 수) 확인",
    "/categories": "카테고리 인덱스·업종 메타",
    "/regions": "지역 인덱스(제주 포함)",
    "/categories/{key}/rankings": "업종별 전국 최신 순위",
    "/categories/{key}/matrix": "AI 6곳 언급률 매트릭스(4주 누적)",
    "/categories/{key}/citations": "AI 답변 인용 출처 TOP 8",
    "/categories/{key}/questions": "업종 활성 질문 목록(region_id=jeju 로 제주 지역 질문)",
    "/questions/results": "대표 질문·제주 질문의 AI 6곳 실제 답변",
}

# 응답 스키마 검증 규칙: (요청 경로 정규식, 반드시 있어야 하는 최상위 키, 비어 있으면 실패로 볼 키)
SCHEMA_RULES = (
    (r"^/runs(?:\?|$)", ("runs",), ("runs",)),
    (r"^/categories(?:\?|$)", ("categories",), ("categories",)),
    (r"^/regions(?:\?|$)", ("regions",), ("regions",)),
    (r"^/categories/[^/]+/rankings(?:\?|$)", ("week_start", "rankings"), ("rankings",)),
    (r"^/categories/[^/]+/matrix(?:\?|$)", ("surfaces", "rows"), ("surfaces", "rows")),
    (r"^/categories/[^/]+/citations(?:\?|$)", ("answers", "domains"), ()),
    (r"^/categories/[^/]+/questions(?:\?|$)", ("questions",), ()),
    (r"^/questions/results(?:\?|$)", ("results",), ()),
)


class GenRankError(RuntimeError):
    """GenRank API 클라이언트 예외의 공통 상위 클래스."""


class GenRankConfigError(GenRankError):
    """GENRANK_API_KEY 환경변수가 없을 때."""


class GenRankAPIError(GenRankError):
    """API가 오류 상태(4xx/5xx/네트워크)를 돌려줬을 때. 메시지에 키는 절대 넣지 않는다."""

    def __init__(self, status: int, path: str, code: str = "", detail: str = "", retry_after: float | None = None):
        self.status = status
        self.path = path
        self.code = code
        self.detail = detail
        self.retry_after = retry_after
        msg = f"GenRank API 오류 {status or 'NETWORK'} ({code or 'ERROR'}) — GET {API_BASE}{path}"
        if detail:
            msg += f" — {detail[:300]}"
        super().__init__(msg)


class GenRankResponseError(GenRankError):
    """응답이 JSON이 아니거나 스키마·빈 데이터 검증을 통과하지 못했을 때."""


def load_dotenv(root: Path | None = None) -> None:
    """로컬 `.env`(있으면)에서 KEY=VALUE 를 읽어 환경변수에 채운다. 이미 있는 값은 덮어쓰지 않는다."""
    roots = [Path(root)] if root else [Path.cwd(), Path(__file__).resolve().parent.parent]
    for r in roots:
        env_file = Path(r) / ".env"
        if not env_file.is_file():
            continue
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
        return


def api_key_present() -> bool:
    return bool(os.environ.get(KEY_ENV, "").strip())


def redact(text: str, secret: str = "") -> str:
    """오류 메시지·로그에 키 같은 비밀값이 섞여 나가지 않도록 지운다."""
    out = str(text)
    if secret:
        out = out.replace(secret, "***")
    return re.sub(r"[A-Za-z0-9]{2,}_[A-Za-z0-9_-]{16,}", "***", out)


def cache_key(path: str) -> str:
    """경로별 캐시 파일 이름 — scripts/fetch_data.py v1~v4 캐시와 호환되는 형식."""
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", path)[:80]
    short = hashlib.sha1(path.encode("utf-8")).hexdigest()[:8]
    return f"{safe}__{short}.json"


def validate_payload(path: str, data: object, expect: str | None = None) -> None:
    """경로별 필수 키·타입·빈 데이터를 검증한다. 실패하면 GenRankResponseError."""
    if not isinstance(data, dict):
        raise GenRankResponseError(f"응답이 JSON 객체가 아닙니다 — GET {path}")
    if isinstance(data.get("error"), str) and data.get("error"):
        raise GenRankResponseError(f"API 오류 본문 — GET {path} — {str(data.get('error'))[:200]}")
    for pattern, required, non_empty in SCHEMA_RULES:
        if not re.match(pattern, path):
            continue
        for k in required:
            if k not in data:
                raise GenRankResponseError(f"응답 스키마 불일치: '{k}' 키가 없습니다 — GET {path}")
        for k in non_empty:
            v = data.get(k)
            if isinstance(v, (list, dict, str)) and len(v) == 0:
                raise GenRankResponseError(f"빈 응답: '{k}' 가 비어 있습니다 — GET {path}")
        break
    if expect and expect not in data:
        raise GenRankResponseError(f"응답 스키마 불일치: '{expect}' 키가 없습니다 — GET {path}")


class GenRankClient:
    """`https://www.genrank.com/api/v2` GET 전용 클라이언트.

    모든 요청은 `get()` 한 곳을 지난다:
      캐시 확인 → (미스 시) 분당 한도 대기 → Authorization: Bearer <GENRANK_API_KEY> 로 GET
      → 429/5xx/네트워크 오류는 Retry-After·지수 백오프로 재시도 → JSON·스키마 검증 → 캐시 저장 → 반환
    """

    def __init__(self, *, base_url: str = API_BASE, language: str = DEFAULT_LANGUAGE, timeout: float = 60.0,
                 max_retries: int = 3, per_minute_limit: int = 30, ttl_days: int = 30,
                 cache_dir: str | Path | None = None):
        self.base_url = base_url.rstrip("/")
        self.language = language
        self.timeout = timeout
        self.max_retries = max_retries
        self.per_minute_limit = per_minute_limit
        self.ttl_days = ttl_days
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.stats = {
            "requests": 0, "cache_hits": 0, "retries": 0, "errors": 0,
            "quota_units": 0, "quota_remaining": None, "rate_limit_limit": per_minute_limit,
            "oldest_fetched_at": None, "latest_fetched_at": None,
        }
        self._recent: list[float] = []
        self._key = ""

    # -- 키: 환경변수에서만 읽는다 (로그·캐시·스냅샷·화면에 절대 쓰지 않음) ------
    def _api_key(self) -> str:
        if not self._key:
            self._key = os.environ.get(KEY_ENV, "").strip()
            if not self._key:
                load_dotenv()
                self._key = os.environ.get(KEY_ENV, "").strip()
        if not self._key:
            raise GenRankConfigError(
                f"{KEY_ENV} 환경변수가 없습니다. `export {KEY_ENV}=...` 또는 .env 파일로 넣어 주세요."
            )
        return self._key

    # -- 캐시 -----------------------------------------------------------------
    def _cache_path(self, path: str) -> Path | None:
        if not self.cache_dir:
            return None
        return self.cache_dir / cache_key(path)

    def _read_cache(self, path: str, ttl_days: int) -> dict | None:
        cfile = self._cache_path(path)
        if not cfile or not cfile.is_file():
            return None
        try:
            cached = json.loads(cfile.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        age = time.time() - float(cached.get("fetched_ts") or 0)
        if age < ttl_days * 86400 and isinstance(cached.get("data"), dict):
            fetched_at = cached.get("fetched_at") or datetime.fromtimestamp(
                float(cached.get("fetched_ts") or 0), KST).isoformat(timespec="seconds")
            self._note_fetched_at(fetched_at)
            return cached["data"]
        return None

    def _note_fetched_at(self, iso: str) -> None:
        """이번 실행이 사용한 API 응답의 실제 수집 시각(가장 오래된/최신)을 기록한다."""
        if not iso:
            return
        cur_old, cur_new = self.stats.get("oldest_fetched_at"), self.stats.get("latest_fetched_at")
        if not cur_old or iso < cur_old:
            self.stats["oldest_fetched_at"] = iso
        if not cur_new or iso > cur_new:
            self.stats["latest_fetched_at"] = iso

    def _write_cache(self, path: str, url: str, data: dict) -> None:
        cfile = self._cache_path(path)
        if not cfile:
            return
        cfile.parent.mkdir(parents=True, exist_ok=True)
        cfile.write_text(json.dumps({
            "path": path,
            "url": url,
            "fetched_ts": time.time(),
            "fetched_at": datetime.now(KST).isoformat(timespec="seconds"),
            "source": API_SOURCE,
            "data": data,
        }, ensure_ascii=False), encoding="utf-8")

    # -- 분당 한도 슬라이딩 윈도 -------------------------------------------------
    def _throttle(self) -> None:
        window = 62.0
        while True:
            now = time.time()
            self._recent = [t for t in self._recent if now - t < window]
            if len(self._recent) < self.per_minute_limit:
                return
            wait = window - (now - self._recent[0]) + 0.4
            time.sleep(max(wait, 0.5))

    # -- 실제 HTTP GET ----------------------------------------------------------
    def get(self, path: str, *, ttl_days: int | None = None, use_cache: bool = True,
            expect: str | None = None) -> dict:
        """GET {API_BASE}{path}. 캐시(TTL)가 있으면 네트워크를 부르지 않는다."""
        if not path.startswith("/"):
            path = "/" + path
        ttl = self.ttl_days if ttl_days is None else ttl_days
        if use_cache:
            cached = self._read_cache(path, ttl)
            if cached is not None:
                validate_payload(path, cached, expect)
                self.stats["cache_hits"] += 1
                return cached

        key = self._api_key()
        url = self.base_url + path
        attempt = 0
        while True:
            self._throttle()
            req = urllib.request.Request(url, method="GET", headers={
                "Authorization": f"Bearer {key}",
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            })
            self._recent.append(time.time())
            self.stats["requests"] += 1
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as res:
                    self._absorb_headers(res.headers)
                    body = res.read().decode("utf-8", "replace")
                data = self._handle_body(path, url, body, expect)
                self._note_fetched_at(datetime.now(KST).isoformat(timespec="seconds"))
                return data
            except urllib.error.HTTPError as e:
                err = self._http_error(e, path)
                if self._should_retry(e.code, err.code) and attempt < self.max_retries:
                    wait = err.retry_after if err.retry_after is not None else float(2 ** attempt)
                    wait = min(max(wait, 0.5), 120.0)
                    attempt += 1
                    self.stats["retries"] += 1
                    print(f"  · GenRank API {e.code} {err.code or ''} — {wait:.0f}s 뒤 재시도({attempt}/{self.max_retries}) {path}", file=sys.stderr)
                    time.sleep(wait)
                    continue
                self.stats["errors"] += 1
                raise GenRankAPIError(e.code, path, err.code, redact(err.detail, key), err.retry_after) from None
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                reason = getattr(e, "reason", e)
                if attempt < self.max_retries:
                    wait = float(2 ** attempt)
                    attempt += 1
                    self.stats["retries"] += 1
                    print(f"  · GenRank API 네트워크 오류({redact(reason, key)}) — {wait:.0f}s 뒤 재시도({attempt}/{self.max_retries}) {path}", file=sys.stderr)
                    time.sleep(wait)
                    continue
                self.stats["errors"] += 1
                raise GenRankAPIError(0, path, "NETWORK", redact(str(reason), key)) from None

    def _handle_body(self, path: str, url: str, body: str, expect: str | None) -> dict:
        if not body.strip():
            raise GenRankResponseError(f"빈 응답 본문 — GET {path}")
        try:
            data = json.loads(body)
        except ValueError as e:
            raise GenRankResponseError(f"JSON 파싱 실패({e}) — GET {path}") from None
        validate_payload(path, data, expect)
        self._write_cache(path, url, data)
        return data

    def _absorb_headers(self, headers) -> None:
        lim = headers.get("X-RateLimit-Limit") if headers else None
        if lim and lim.isdigit():
            self.per_minute_limit = max(1, int(lim))
            self.stats["rate_limit_limit"] = self.per_minute_limit
        qr = headers.get("X-Quota-Remaining") if headers else None
        if qr and qr.isdigit():
            self.stats["quota_remaining"] = int(qr)

    @staticmethod
    def _http_error(e: urllib.error.HTTPError, path: str) -> GenRankAPIError:
        detail, code = "", ""
        try:
            raw = e.read().decode("utf-8", "replace")
            try:
                payload = json.loads(raw)
                detail = str(payload.get("error") or "")
                code = str(payload.get("code") or "")
            except (ValueError, AttributeError):
                detail = raw
        except Exception:
            pass
        retry_after = None
        ra = e.headers.get("Retry-After") if e.headers else None
        if ra:
            try:
                retry_after = float(ra)
            except ValueError:
                retry_after = None
        return GenRankAPIError(e.code, path, code, detail, retry_after)

    @staticmethod
    def _should_retry(status: int, code: str) -> bool:
        if status == 429:
            return code != "QUOTA_EXCEEDED"  # 분당 한도 초과만 재시도, 일·월 쿼터 소진은 즉시 실패
        return status in (500, 502, 503, 504)


def _check() -> int:
    """`python3 scripts/genrank_api.py --check` — GET /runs?language=ko 로 키·스키마·최신 회차 확인."""
    load_dotenv()
    if not api_key_present():
        print(f"[check] {KEY_ENV} 없음 — 환경변수(또는 .env)로 넣어 주세요. (키 값은 출력하지 않습니다)")
        return 2
    client = GenRankClient(cache_dir=None)
    try:
        runs = client.get(f"/runs?language={DEFAULT_LANGUAGE}", use_cache=False)
    except GenRankError as e:
        print(f"[check] 실패: {e}", file=sys.stderr)
        return 1
    completed = [r for r in runs.get("runs", []) if r.get("status") == "completed"]
    completed.sort(key=lambda r: (r.get("week_start") or "", r.get("questions_completed") or 0), reverse=True)
    latest = completed[0] if completed else {}
    print(f"[check] OK · GET {API_BASE}/runs?language={DEFAULT_LANGUAGE} · {len(runs.get('runs', []))}개 회차")
    print(f"[check] 최신 완료 회차 {latest.get('week_start')} · 질문 {latest.get('questions_completed')}건 · 상태 {latest.get('status')}")
    print(f"[check] 요청 {client.stats['requests']}건 · 남은 일일쿼터 {client.stats['quota_remaining']}")
    return 0


if __name__ == "__main__":
    if "--check" in sys.argv:
        raise SystemExit(_check())
    print(__doc__)
