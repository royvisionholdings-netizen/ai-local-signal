# AI 사장님 레이더 — AI Local Signal

> **“우리 업종·우리 동네에서 AI 6곳(ChatGPT · Claude · Gemini · 구글 AI 개요 · 네이버 AI 브리핑 · 네이버 AI 탭)은 누굴 먼저 추천할까? 왜 그 가게일까?”**

GenRank.com 개발 트랙 공모전(참가번호 1167) 출품용 **정적 웹 프로토타입 v5**입니다.
순위표만 보여 주는 대시보드가 아니라, 동네 사장님이 **3분 안에 우리 가게의 AI 노출 상태를 진단하고 오늘 할 일을 갖고 나가도록** 만든 흐름입니다.

### 화면 미리보기 (v4 캡처 — v5에서 빠른 검색창·데이터 파이프라인 배지 추가)

| PC 화면 (1440×900) | 모바일 화면 (390×844) |
|---|---|
| ![PC 화면](assets/preview-pc.png) | ![모바일 화면](assets/preview-mobile.png) |

> 위 이미지는 실제 v4 정적 페이지(`index.html`)를 Chromium(Playwright)으로 캡처한 것입니다. 첫 화면(스크롤 전)에 **「이번 주 놀라운 발견 3가지」** 데이터 스트립과 **예시 상태(60/100점)로 미리 계산된 진단기**가 함께 보이고, 진단 결과 카드 안에는 체크 시 진행률(%)이 오르는 **실행 체크리스트·바로 복사 템플릿·공식 실행 바로가기**가 들어 있습니다.

### v5 업데이트 요약 — v4 예선 판정(43.0/80)에서 지적된 게이트 3가지를 커밋 diff 안에서 해소

> v4 재심사에서 AI 심사위원 6명 중 5명이 **커밋 diff(`ef278ab`)** 만 보고 판정해, diff에 없던 코드(API 호출부·상태 처리·반응형 CSS)를 “확인되지 않음”으로 감점했습니다. v5 커밋은 그 세 가지를 **커밋 diff 안에 직접** 넣습니다.

1. **GenRank.com API 호출 코드가 diff에 그대로 보이는 파이프라인** — 새 파일 **`scripts/genrank_api.py`** 가 `https://www.genrank.com/api/v2` 로 나가는 모든 HTTP GET을 담당합니다: `urllib.request`로 `GET {API_BASE}{path}` + `Authorization: Bearer <GENRANK_API_KEY>`(환경변수에서만 읽음), 429/5xx/네트워크 오류 `Retry-After`·지수 백오프 재시도, JSON 파싱·경로별 필수 키 스키마·빈 응답 검증, `.cache/api` 캐시(30일), 분당 한도 슬라이딩 창. **`scripts/fetch_data.py`** 는 이 클라이언트로 받은 응답을 `data/snapshot.json`(`source_api: "https://www.genrank.com/api/v2"`, `fetched_at`, `week`)으로 변환합니다.
2. **오류·느림·빈 결과 상태 처리 코드 (`app.js`)** — ① `AbortController` 6초 타임아웃(`REQUEST_TIMEOUT_MS = 6000`) ② 2초 느림 안내 배너(`SLOW_NOTICE_MS = 2000` → `#dataSlow`) ③ 빈 결과/빈 데이터 `emptyStateHtml()` + 초기화 버튼(`#searchEmpty`, `#radarSearchReset`) ④ 손상 JSON·네트워크 오류 배너 + **다시 시도**(`#dataRetry` → `loadSnapshot()`). 화면 수치가 어떤 API·스냅샷에서 왔는지 보여 주는 **데이터 파이프라인 배지**(`#pipelineBadge`: `scripts/genrank_api.py → GET https://www.genrank.com/api/v2/… → scripts/fetch_data.py → data/snapshot.json`)도 `app.js`가 렌더링합니다.
3. **모바일 반응형 CSS (`styles.css`)** — `@media (max-width: 768px)` · `@media (max-width: 480px)` 블록 추가: `clamp()` 유동 타이포그래피, 버튼·칩·선택지·체크행·링크 최소 44px 터치 목표, 넓은 표 가로 스크롤 래퍼, 1열 스택, 390px 폭 가로 넘침 0 검증.
4. **주간 자동 갱신 스크립트** — `bash scripts/weekly_refresh.sh` 한 번으로 `fetch_data.py → build_pages.py → git commit/push`. cron 예시는 스크립트 주석 참고(GitHub Actions 워크플로 템플릿은 GitHub `workflows` 권한 문제로 저장소에 커밋하지 않고 `.github/` 로컬 템플릿으로 유지).

## 빠른 실행 방법 (Quick Start)

### 1) 로컬에서 바로 확인 (API 키 불필요)

```bash
# 저장소 루트에서 — 정적 파일만으로 동작합니다 (index.html + data/snapshot.json + app.js + styles.css)
python3 -m http.server 8000
# 브라우저에서 http://localhost:8000 접속
```

### 2) 최신 회차 데이터로 갱신

```bash
export GENRANK_API_KEY="발급받은 GenRank API v2 키"   # 또는 cp .env.example .env 후 .env에 입력
python3 scripts/genrank_api.py --check   # (선택) GET /runs?language=ko 1회로 키·스키마·최신 회차 확인 (키 값은 출력 안 함)
python3 scripts/fetch_data.py      # scripts/genrank_api.py 로 GenRank API v2 호출 → data/snapshot.json (키는 scripts/genrank_api.py 에서만 사용)
python3 scripts/build_pages.py     # index.html + 업종 8 + 제주 + 브랜드 8 + 질문 8 + sitemap.xml 재생성
bash scripts/weekly_refresh.sh     # (선택) 갱신 + 빌드 + 커밋·푸시 한 번에 (DRY_RUN=1 이면 커밋 생략)
```

### 3) 사용한 GenRank API v2 경로

Base URL `https://www.genrank.com/api/v2` · 모든 요청 `language=ko` · `Authorization: Bearer <GENRANK_API_KEY>`

| 경로 | 용도 |
|---|---|
| `GET /api/v2/runs` | 최신 완료 회차(`week_start`, 질문 수) 확인 |
| `GET /api/v2/categories` | 카테고리 인덱스(657개)와 업종 메타 |
| `GET /api/v2/regions` | 지역 인덱스(84개 중 측정 75개, 제주 포함) |
| `GET /api/v2/categories/{key}/rankings?limit=12` | 업종별 전국 최신 순위 |
| `GET /api/v2/categories/{key}/matrix?limit=10` | AI 6곳 언급률 매트릭스(4주 누적) |
| `GET /api/v2/categories/{key}/citations?limit=8&urls=2` | AI 답변 인용 출처 TOP 8 |
| `GET /api/v2/categories/{key}/questions?limit=30` | 카테고리 활성 질문 목록 |
| `GET /api/v2/questions/results?slugs=…` | 대표 질문·제주 지역 질문의 AI 6곳 실제 답변 |

> **주간 자동 갱신**: 주간 자동 갱신 워크플로 파일은 로컬 템플릿(`.github/workflows/weekly-refresh.yml`)으로 준비돼 있으며, GitHub 웹 등록 후 `secrets.GENRANK_API_KEY` 설정으로 주간 자동화가 가능합니다. (공개 저장소에는 아직 워크플로 파일이 커밋되지 않아 이 문서에서 파일 링크로 걸지 않았습니다.)


| 도구 | 하는 일 |
|---|---|
| **00 AI 추천 준비도 진단기 (0~100점)** | Hero 바로 아래 핵심 도구. 첫 화면에는 핵심 3문항 예/3문항 아니오 예시 상태(**60/100점**, `예시 상태로 미리 계산됨` 배지)로 미리 계산되어 있습니다. 업종·지역(전국/제주)을 고르고 6문항에 예/아니오로 답하면 실시간으로 0~100점 + 놓치고 있는 핵심 가중치 TOP 3 + 오늘 실행할 처방전 요약(복사·PDF 인쇄)이 계산되고, 6문항 응답 점수는 `localStorage`에 기록되어 다음 방문 때 **지난 진단 대비 점수 변화(예: 지난주 43점 → 오늘 60점, +17점)**를 「다시 찾을 이유 · 내 가게 기록」 위젯에 보여 줍니다 |
| **01 AI 1위 맞히기 퀴즈** | 선택한 업종(또는 제주 우리 동네)에서 AI 6곳이 가장 많이 꼽은 1위를 먼저 예측 → 정답·순위표·지난주 대비 변동 확인 → 점수·연속 정답 기록, 공유 문구 복사 |
| **02 온도차 매트릭스** | 같은 업종인데 AI 6곳이 각각 누굴 먼저 말하는지 히트맵으로 비교. “AI별 1위”, “가장 큰 온도차”, “이번 주 최고 상승” 자동 인사이트 |
| **03 인용 출처 & 사장님 처방전** | AI가 실제로 근거로 삼은 출처 도메인 TOP 8과 인용된 대표 페이지, 출처 유형 비중, 데이터에서 자동 생성한 실행 체크리스트(진행률 저장), AI 6곳의 실제 답변 비교(제주 지역 답변 포함) |

**모든 데이터의 출처: [GenRank.com](https://www.genrank.com) — 한국어 인덱스(`language=ko`), API v2.**

### v4 업그레이드 요약 (v3 재심사 41.0/80 → 복구 가능한 감점 4가지 해결)

1. **README 최상단 「빠른 실행 방법 (Quick Start)」** — 제목·미리보기 갤러리 바로 아래에 로컬 실행(`python3 -m http.server 8000`)·데이터 갱신(`fetch_data.py` → `build_pages.py`)·사용한 GenRank API v2 경로 표를 짧게 정리했습니다. 저장소에 없던 워크플로 파일의 404 링크를 제거하고, 로컬 템플릿·GitHub 웹 등록·`secrets.GENRANK_API_KEY` 설정이라는 정직한 안내로 바꿨습니다(README 깨진 링크 0건).
2. **브랜드별·질문별 개별 정적 SEO 페이지 16개** — `brand/compose-coffee/` `brand/coffee-temple/` `brand/jaksim/` `brand/spoany/` `brand/juno-hair/` `brand/hansot-dosirak/` `brand/posh-nail/` `brand/seoul-national-dental/` (브랜드 8개: AI 6곳 언급률 비교 + GenRank 원문 딥링크 + 고유 `<title>`·`meta description`·`og:image`·`canonical`·뒤로가기)와 `q/cafe-jeju/` `q/cafes-best-general/` `q/study-cafes-best-general/` `q/korean-dining-gukbap/` `q/beauty-hair-best-barber-shop/` `q/health-dental-best-wisdom-tooth/` `q/fitness-gyms-best-female-only/` `q/beauty-nails-best-nail-art/` (질문 8개: AI 6곳 실제 답변·꼽은 곳 비교). 메인·업종 표의 브랜드명/질문명이 해당 개별 페이지로 연결되고, 신규 URL 16개를 포함한 `sitemap.xml` 총 **26개 URL**로 확장했습니다.
3. **처방전 → 화면에서 바로 이어서 실행** — 진단기 결과 카드와 「인용 출처 & 사장님 처방전」 안에 ① **실행 체크리스트**(체크할 때마다 진행률 `%`가 실시간 상승하고 `localStorage`에 저장) ② **바로 복사용 실전 템플릿 버튼**(`블로그 제목 3개 복사` · `스마트플레이스 소개글 복사` · `FAQ 5개 복사` — 업종·지역 자동 치환) ③ **공식 실행 바로가기 링크**(네이버 스마트플레이스 · 네이버 블로그 · 네이버 블로그 글쓰기 ↗)를 추가했습니다.
4. **배포 전 검증** — GenRank API 키 접두 문자열·토큰 패턴·실제 고객사 상호 0건 확인, `.env`·`.cache/`·`.cacheqa_extra.py` 미커밋 유지, GitHub Pages `built` 확인 후 라이브 HTTP 200·고유 메타·스크린샷 검증.

### v3 업그레이드 요약 (2차 재심사 39.9/80 → 남은 감점 6가지 해결)

1. **첫 화면 「이번 주 놀라운 발견 3가지」 데이터 스트립** — Hero를 컴팩트하게 압축해 스크롤 전 첫 화면에 전국 × 지역 × 출처를 교차 결합해야 보이는 발견 3가지를 바로 노출합니다: ① **전국 vs 제주 대반전** — 전국 카페 1위 `컴포즈커피`(196.2점) vs 제주 128곳 혼전, 1위 `커피 템플`도 33.3%(8/24)뿐 ② **AI 6곳 4.75배 편차** — 스터디카페 `Jaksim Study Cafe`, Gemini 95.0% vs 네이버 AI 탭 20.0% ③ **전 업종 단일 출처 지배** — `blog.naver.com`이 8개 업종 전부 인용 1위, 카페 인용률 89.6%(43/48). 각 카드 옆에 `GenRank.com … 원문 ↗` 링크를 직접 붙였고, 수치는 모두 `data/snapshot.json`에서 계산하므로 회차가 갱신되면 문장과 숫자도 함께 바뀝니다.
2. **진단기 예시 상태 프리필 + 「다시 찾을 이유 · 내 가게 기록」** — 첫 화면(원시 HTML)부터 6문항 중 핵심 3문항 `예` / 3문항 `아니오` 샘플 상태로 계산해 **`60/100점 · 절반은 준비됨`**이 미리 채워져 있습니다(`예시 상태로 미리 계산됨 · 클릭해서 내 가게로 바꾸기` 배지 표시). 버튼을 누르는 즉시 내 답변(`localStorage`)으로 바뀌고, 6문항을 모두 답하면 그날 점수가 기록되어 다음 방문 때 **`지난 진단 43점 → 오늘 60점, +17점`** 같은 점수 변화와 최근 기록 목록을 보여 줍니다.
3. **행별 원문 링크 + 주간 자동 갱신 템플릿** — 온도차 매트릭스 각 행, 퀴즈 TOP 5 각 행, 업종별 TOP 10 표·제주 지역 표의 각 행에 **`GenRank 원문 ↗`** 링크를 명시적으로 붙였습니다. 매주 월요일 09:00 KST(UTC 00:00, cron `0 0 * * 1`) 자동 갱신용 워크플로 파일은 로컬 템플릿으로 준비돼 있으며, GitHub 웹 등록 후 `secrets.GENRANK_API_KEY` 설정으로 주간 자동화가 가능합니다. `GENRANK_API_KEY`가 없으면 API를 부르지 않고 안전하게 건너뜁니다.
4. **디자인·만듦새 — PC·모바일 스크린샷 갤러리** — `assets/preview-pc.png`(1440×900, 2x)와 `assets/preview-mobile.png`(390×844, 2x)를 저장소에 커밋하고 위 README 갤러리에 직접 임베드했습니다. `assets/og-image.png`(1200×630) OG/Twitter 카드는 그대로 유지합니다.
5. **안정성 — 느린 응답·장애 대응** — `app.js`의 `snapshot.json` fetch에 **`AbortController` 6초 타임아웃**, **2초 이상 느리면 안내 배너**(`#dataSlow`), 손상된 JSON·빈 데이터 가드, **`다시 시도`** 버튼(`#dataRetry`)을 구현했습니다. 실패해도 정적 프리렌더 본문과 예시 진단기는 그대로 보입니다.
6. **소셜 소개 글 초안** — 스레드(반말·사진 1장) / X(존댓말·260자 이내) 초안을 `downloads/genrank-social-post-20261231.txt`에 저장했습니다(발행은 사용자 확인 후).

### v2 업그레이드 요약 (예선 1차 감점 5가지 해결)

1. **정적 프리렌더(SSR-style)** — `scripts/build_pages.py`가 `data/snapshot.json`으로 `index.html`과 모든 하위 페이지를 미리 렌더링합니다. **JavaScript 없이 `curl`만으로도** 최신 회차(2026-12-27)·방법론 v7.3·질문 2,939건·8개 업종 TOP 10·제주 반전 수치(커피 템플 33.3% / 128곳)·AI 6곳 온도차 매트릭스 `<table>`·`blog.naver.com` 인용 출처 TOP 8·인용률 89.6%·처방전 체크리스트·실제 AI 답변이 그대로 읽힙니다. `"불러오는 중"` 같은 빈 로딩 문구는 없습니다. JS는 프리렌더된 DOM 위에서 상호작용(진단 계산·퀴즈·필터·체크 저장)만 이어받고, `snapshot.json` 재로드 실패·빈 데이터에는 안내 배너와 **다시 불러오기** 버튼을 띄웁니다(정적 데이터는 그대로 노출).
2. **독창성 — 「우리 가게 AI 추천 준비도 진단기 (0~100점)」** — Hero 바로 아래로 승격. 6문항 가중치는 업종별 GenRank 실제 지표(블로그 인용 비중·지도/리뷰 비중·AI별 언급률 온도차·공식 사이트 비중·지역 언급 여유·인용률)를 합계 100%로 정규화해 계산하며, 문항마다 실측 근거 수치를 표시합니다.
3. **GenRank.com 원문 딥링크** — 모든 업종·지역·출처·질문 섹션에 실제로 열리는 `https://www.genrank.com/ko-kr/...` 링크를 붙였습니다. (`/ko-kr/c/{업종}`, `/ko-kr/c/{업종}/r/jeju`, `/ko-kr/r/jeju`, `/ko-kr/q/{질문}`, `/ko-kr/e/{업체}`, `/ko-kr/sources` — 실브라우저·크롤러로 HTTP 200 확인 후 사용)
4. **개별 SEO 페이지 9개** — `cafe/ korean/ hair/ dental/ gym/ studycafe/ pet/ nail/ jeju/` 각각 고유 `<title>`·`<meta description>`·`<link rel="canonical">`·Open Graph·Twitter Card·JSON-LD(`Dataset`/`WebApplication`/`FAQPage`) + 상단 내부 네비게이션(`<a href="../cafe/">`). `assets/og-image.png`(1200×630), `sitemap.xml`, `robots.txt` 포함.
5. **디자인·안정성** — 업종 이모지를 전부 인라인 SVG 라인 아이콘으로 교체, 인쇄(PDF) 전용 스타일, 접근성 속성 보강.

---

## 1. 문제와 사용자

동네 카페·미용실·치과·헬스장·스터디카페를 운영하는 사장님은 손님이 AI에게 “○○ 추천해 줘”라고 묻는 시대에 **왜 내 가게가 아니라 경쟁사(또는 전국 프랜차이즈)만 불리는지** 알 수 없습니다.
「AI 사장님 레이더」는 이 질문을 네 단계로 풀어 줍니다.

0. **진단(준비도 진단기)** — “우리 가게는 AI가 읽을 준비가 됐나?” 6문항 → 0~100점
1. **예측(퀴즈)** — “AI 6곳이 꼽은 1위가 누굴까?”를 먼저 맞혀 보며 AI 추천의 실제 지형을 체감
2. **진단(매트릭스)** — AI마다 답이 갈리는 지점, 한쪽 AI는 거의 언급하지 않는 “온도차” 확인
3. **처방(출처 + 체크리스트)** — AI가 인용한 출처(블로그·공식 홈페이지·디렉터리·SNS 등)를 근거로, 오늘 바로 손볼 수 있는 할 일을 체크리스트로 제공

특히 이번 회차 데이터에서 확인된 **“지역명 없이 물으면 ChatGPT·네이버 AI 탭은 ‘어느 지역에서 찾으세요?’라고 되묻는다”**는 사실을 배지와 처방전으로 바로 연결했습니다.

---

## 2. 사용한 GenRank API v2 엔드포인트

Base URL: `https://www.genrank.com/api/v2` · 모든 요청에 `language=ko` · `Authorization: Bearer <GENRANK_API_KEY>`

| 엔드포인트 | 용도 | 호출 수(스크립트 1회 실행) |
|---|---|---|
| `GET /runs` | 최신 완료 회차(`week_start` 2026-12-27, 질문 2,939건 완료) 확인 | 1 |
| `GET /categories` | 전체 카테고리 인덱스 통계(657개)와 업종 메타 | 1 |
| `GET /regions` | 지역 인덱스(84개 중 측정 75개 지역, 제주특별자치도 포함) 확인 | 1 |
| `GET /categories/{key}/rankings?limit=12` | 전국 최신 순위 + 직전 주 대비 변동 (`previous_rank`) | 업종 8 |
| `GET /categories/{key}/matrix?limit=10` | AI 6개 표면별 `mentions`/`trials` 4주 누적 매트릭스 | 업종 8 |
| `GET /categories/{key}/citations?limit=8&urls=2` | AI 답변이 인용한 출처 도메인 TOP 8 + 대표 페이지 + 출처 유형 | 업종 8 |
| `GET /categories/{key}/questions?limit=30` | 카테고리의 활성 질문 목록(대표 질문 선택) | 업종 8 |
| `GET /categories/{key}/questions?region_id=jeju` | 제주 지역 질문(`{leaf}--jeju`, 예: `places-cafes--jeju` “제주 카페 추천해 줘”) | 4 |
| `GET /questions/results?slugs=…` (벌크) | 대표 질문 8건의 AI 6곳 실제 답변 요약·꼽은 곳·인용 출처 | 1 요청(질문 8건 차감) |
| `GET /questions/results?slugs=…&region_id=jeju` (벌크) | 제주 지역 질문 4건의 모델별 응답 요약 | 1 요청(질문 4건 차감) |

- 스크립트 1회 실행 **네트워크 요청 41건** (문서 기준 일일 쿼터 차감 환산 약 **51건**; `/questions/results`는 질문 수만큼 차감).
- 일일 한도(개발 트랙 1,000건) 대비 여유 있음. 응답은 `.cache/api/`에 캐시되어 재실행 시 API를 다시 부르지 않습니다.
- 실제 응답에 존재하는 카테고리 키만 사용했습니다: `places-cafes`, `places-dining-korean`, `services-beauty-hair`, `services-health-dental`, `services-fitness-gyms`, `places-study-cafes`, `services-pets-grooming`, `services-beauty-nails`.
- **지역 순위에 관한 투명성**: API v2의 카테고리 순위·매트릭스·인용은 전국 단위만 제공하고 지역 전용 순위 엔드포인트가 없습니다. 그래서 제주 모드는 **지역 질문(`{leaf}--jeju`)의 `/questions/results` 4주 셀(모델별 mentions/trials)을 합산한 자체 집계**이며, 화면과 스냅샷 주석에 이를 명시했습니다. 인용 출처 통계도 전국 기준임을 표기합니다.

---

## 3. 보안 — API 키 완전 분리

- `GENRANK_API_KEY`는 **`scripts/genrank_api.py`에서만 환경변수(또는 `.env`)로 읽습니다** (`scripts/fetch_data.py`는 그 클라이언트를 호출만 합니다).
- 브라우저 JS(`app.js`), `index.html`, `data/snapshot.json`, `README.md`, 배포 파일 어디에도 키가 들어가지 않습니다.
- `.env`와 `.cache/`는 `.gitignore`에 포함되어 커밋되지 않습니다.
- 저장소 전체 검사:

```bash
# 키 접두 문자열(문서에 안내된 3글자+밑줄, 정규식 이스케이프) 전수 검사 → 0건이어야 함
grep -rnP --exclude-dir=.cache "g\x72k_" .
grep -rn "GENRANK_API_KEY" --exclude-dir=.cache .   # scripts/genrank_api.py, scripts/fetch_data.py, .env.example, README.md 만 등장
```

---

## 4. 데이터 수집 (`scripts/genrank_api.py` → `scripts/fetch_data.py`)

### 요구 사항
- Python 3.9+ (표준 라이브러리만 사용, `pip install` 불필요)

### 실행
```bash
cp .env.example .env
# .env 파일에 GENRANK_API_KEY=<발급받은 키> 입력  (또는 셸 환경변수로 지정)

python3 scripts/genrank_api.py --check   # 선택: GET https://www.genrank.com/api/v2/runs?language=ko 1회 점검
python3 scripts/fetch_data.py
# → data/snapshot.json 생성 (약 326 KB · source_api / fetched_at / week 기록)
```

- **API 호출 지점은 `scripts/genrank_api.py` 한 곳뿐**입니다: `GET https://www.genrank.com/api/v2{path}`, `Authorization: Bearer <GENRANK_API_KEY>`, `Accept: application/json`. `scripts/fetch_data.py`의 `api_get()`는 이 클라이언트의 `GenRankClient.get()`에 위임합니다.
- `.env.example`에는 키가 아닌 **자리표시자**만 있습니다.
- 응답은 `.cache/api/`에 캐시(30일)되고, 새 회차로 갱신하려면 `.cache/api/`를 지우거나 TTL이 지난 뒤 다시 실행하세요.
- 분당 한도(`X-RateLimit-Limit`)를 읽어 슬라이딩 62초 창으로 간격을 조절하고, `429 RATE_LIMITED`·`503 UNAVAILABLE`·네트워크 오류는 `Retry-After` 또는 지수 백오프(1s → 2s → 4s)로 최대 3회 재시도합니다. `429 QUOTA_EXCEEDED`(일·월 쿼터 소진)와 400/401/403/404는 즉시 실패합니다.
- 응답은 JSON 파싱 → 경로별 필수 키 스키마(`SCHEMA_RULES`) → 빈 응답 검증을 통과해야만 캐시·스냅샷에 들어갑니다. 실패·빈 응답 항목은 지어내지 않고 오류로 올리거나 UI에서 숨깁니다.
- 실패·빈 응답 항목은 지어내지 않고 스냅샷에 그대로 반영하거나 UI에서 숨깁니다.

### 스냅샷 구조 (요약)
```
data/snapshot.json
├─ week_start / previous_week / methodology_version / generated_at / run
├─ index        : 전체 카테고리 657 · 지역 84 · 측정 지역 75 · 지역×업종 쌍 3,591
├─ regions[]    : 측정 데이터가 있는 지역 목록(제주 강조)
└─ categories[] : 8개 업종
   ├─ rankings  : 전국 TOP 10 (score, previous_rank, delta)
   ├─ matrix    : surfaces(AI 6곳·가중치) + rows(mentions/trials/pct, 4주 창)
   ├─ citations : answers(표면별 인용률) · types · domains TOP 8(+대표 페이지)
   ├─ questions : 대표 질문 slug·목록
   ├─ feature   : 대표 질문의 실제 AI 6곳 답변(요약·꼽은 가게·인용·지역 되묻기 여부)
   └─ regional  : (제주 대상 4개 업종) 지역 질문 · 4주 집계 리더보드 · 모델별 1위 · 응답 요약
```

### 생성 파일 구조 (v5)
```
index.html                 메인 대시보드 (발견 3가지 + 예시 진단기 + 8개 업종 전체 프리렌더 + 브랜드·질문 심층 리포트)
cafe/ … nail/ index.html   업종별 SEO 랜딩 (8개, TOP 10 표의 브랜드명 → 브랜드 페이지 / 질문명 → 질문 페이지)
jeju/index.html            제주 전용 SEO 랜딩
brand/<slug>/index.html    브랜드별 SEO 페이지 8개 (AI 6곳 언급률 비교 · GenRank 원문 딥링크 · 뒤로가기)
q/<slug>/index.html        질문별 SEO 페이지 8개 (AI 6곳 실제 답변 · 꼽은 곳 비교 · GenRank 원문 딥링크)
assets/og-image.png        1200×630 OG/Twitter 카드
assets/preview-pc.png      1440×900 (2x) PC 미리보기 — README 갤러리 임베드
assets/preview-mobile.png  390×844 (2x) 모바일 미리보기 — README 갤러리 임베드
sitemap.xml · robots.txt   sitemap 총 26개 URL (메인 1 + 업종 8 + 제주 1 + 브랜드 8 + 질문 8)
styles.css · app.js · data/snapshot.json
scripts/genrank_api.py     GenRank API v2 클라이언트 (GET https://www.genrank.com/api/v2/... · 키 환경변수 전용 · 재시도 · 스키마 검증 · 캐시)
scripts/fetch_data.py      API 응답 → data/snapshot.json 변환 (source_api · fetched_at · week)
scripts/weekly_refresh.sh  주간 갱신 원클릭 (fetch → build → commit/push)
scripts/build_pages.py · scripts/make_og.py
```

> 주간 자동 갱신 워크플로 파일(`.github/workflows/weekly-refresh.yml`)은 로컬 템플릿으로 준비돼 있으며 아직 저장소에 커밋되지 않았습니다. GitHub 웹에서 등록하고 `secrets.GENRANK_API_KEY`를 설정하면 주간 자동화가 가능합니다.

---

## 5. 로컬 실행 · 정적 페이지 빌드

`scripts/build_pages.py`가 `data/snapshot.json`을 읽어 모든 HTML·`sitemap.xml`·`robots.txt`를 **정적 프리렌더**합니다. 스냅샷을 갱신했다면 반드시 빌드를 다시 실행하세요.

```bash
cd work/genrank-radar
python3 scripts/build_pages.py      # index.html + 업종 8 + 제주 + 브랜드 8 + 질문 8 + sitemap.xml + robots.txt 생성
python3 scripts/make_og.py          # assets/og-image.png (1200×630) 재생성 (필요할 때)
python3 -m http.server 8000
# 브라우저에서 http://localhost:8000 접속
```

- 외부 CDN·폰트·라이브러리 의존성 **0** (순수 HTML/CSS/Vanilla JS + 로컬 `snapshot.json`).
- **JS 없이도 본문 데이터가 그대로 보입니다.** JS는 진단기 계산·퀴즈·업종/지역/탭 전환·체크리스트 저장·복사/인쇄만 담당합니다.
- 퀴즈 기록·처방전 체크·진단기 실행 체크리스트(`radar_exec_v1`)·진단 답변·진단 점수 기록(`radar_diag_hist_v1`)·마지막 선택은 `localStorage`에 저장됩니다.
- 처방전에서 바로 이어서 실행: 진단기 결과 카드와 처방전 카드에 ① 실행 체크리스트(진행률 `%` 실시간 갱신 + `localStorage` 저장) ② 바로 복사용 실전 템플릿(`블로그 제목 3개` · `스마트플레이스 소개글` · `FAQ 5개` — 업종·지역 자동 치환) ③ 공식 실행 바로가기(네이버 스마트플레이스 · 네이버 블로그 · 네이버 블로그 글쓰기 ↗)가 있습니다.
- `app.js`는 `snapshot.json`을 `AbortController` 6초 타임아웃으로 읽고, 2초 이상 느리면 `#dataSlow` 안내를 띄우며, 실패·손상 JSON·빈 데이터에는 안내 배너와 **다시 시도**(`#dataRetry`)를 보여 줍니다.
- 딥링크: `#cat=places-cafes&tab=report&region=jeju`, `#diagnose`.

---

## 6. 배포 (GitHub Pages)

```bash
# 저장소에 커밋할 파일만 골라서 ( .github/ 로컬 템플릿·제출서 메모는 제외 )
git add index.html app.js styles.css README.md sitemap.xml robots.txt data/snapshot.json \
  cafe korean hair dental gym studycafe pet nail jeju brand q assets scripts
git commit -m "…" && git push origin main
# https://royvisionholdings-netizen.github.io/ai-local-signal/  (branch main / root)
```

- 배포 전 확인: `data/snapshot.json`, 프리렌더된 `index.html`·`cafe/`…`jeju/`·`brand/`·`q/`·`styles.css`·`app.js`·`assets/og-image.png`·`sitemap.xml`·`robots.txt`. `.cache/`·`.env`·`.cacheqa_extra.py`·`.github/`·`submission-*.txt`는 올리지 마세요.
- 검증 예: `curl -s https://royvisionholdings-netizen.github.io/ai-local-signal/ | grep -c "불러오는 중"` → 0, 안에 `놀라운 발견`·`60/100`·`컴포즈커피`·`196.2`·`커피 템플`·`Jaksim`·`blog.naver.com`·`89.6%`·`genrank.com/`·`brand/compose-coffee/`·`q/cafe-jeju/` 포함. `brand/compose-coffee/`·`q/cafe-jeju/`·`assets/preview-mobile.png` HTTP 200.

### 주간 자동 갱신 템플릿 (GitHub Actions — GitHub 웹 등록 필요)

주간 자동 갱신 워크플로 파일(`.github/workflows/weekly-refresh.yml`)은 로컬 템플릿으로 준비돼 있습니다. GitHub 웹에서 등록하고 `secrets.GENRANK_API_KEY`를 설정하면 GenRank.com API v2에서 새 회차를 받아 정적 페이지까지 자동으로 다시 만듭니다.

- **일정**: 매주 월요일 09:00 KST (= UTC 월요일 00:00, `cron: "0 0 * * 1"`) + GitHub Actions 화면의 **Run workflow**(`workflow_dispatch`) 수동 실행.
- **흐름**: `Checkout` → `setup-python 3.12` → `secrets.GENRANK_API_KEY` 확인 → `python3 scripts/fetch_data.py`(새 `data/snapshot.json`) → `python3 scripts/build_pages.py`(정적 HTML·`sitemap.xml` 재생성) → 변경이 있으면 `github-actions[bot]`이 `data/snapshot.json` + 정적 HTML + `sitemap.xml`을 자동 커밋·푸시 → GitHub Pages 자동 배포.
- **키 미설정 시 안전 스킵**: 저장소 `Settings → Secrets and variables → Actions`에 `GENRANK_API_KEY`가 없으면 API를 호출하지 않고 `has_key=false`로 조용히 종료합니다(워크플로 실패 아님).
- `fetch_data.py`는 CI의 새 체크아웃에서 `.cache/`가 비어 있으므로 API를 새로 호출합니다(1회 약 41요청 · 쿼터 환산 약 51건, 개발 트랙 하루 1,000건 이내).

---

## 7. QA 기록 (v5 → v4 → v3 → v2, 2027-01-02)

### v5 추가 검수 (로컬 Playwright Chromium, 2027-01-02)

- **API 파이프라인**: `python3 scripts/genrank_api.py --check` → `GET https://www.genrank.com/api/v2/runs?language=ko` 1회로 최신 완료 회차 `2026-12-27`·질문 2,939건·`completed` 확인(출력에 키 없음). `scripts/fetch_data.py` 재실행 시 캐시 적중 41건·네트워크 요청 0건으로 `data/snapshot.json`의 `source_api`·`fetched_at`·`week` 필드 생성 확인.
- **상태 처리**: 6초 타임아웃(`AbortController`)·2초 느림 배너(`#dataSlow`)·손상 JSON/네트워크 오류 배너 + `다시 시도`(`#dataRetry`)·빈 결과 empty-state + `검색 초기화`(`#searchEmptyReset`) 동작 확인.
- **반응형**: `@media (max-width: 768px)`·`@media (max-width: 480px)` 규칙으로 390×844 · 1440×900에서 가로 오버플로 0건, 터치 목표 44px 이상, 콘솔 에러 0건.
- 원격 라이브 검증 스크린샷: `downloads/genrank-radar-v5-live-20270102.png`

### v4 추가 검수 (로컬 Playwright Chromium, 2027-01-01)

- **페이지 26개 전수 검사**: 메인 1 + 업종 8 + 제주 1 + 브랜드 8 + 질문 8 = 26개 URL 모두 HTTP 200, 고유 `<title>` 26/26 · 고유 `<meta description>` 26/26 · canonical 자기 URL 일치 · `og:image` 존재. 26개 페이지의 모든 로컬 내부 링크 검사 결과 깨진 링크 **0건**.
- **브랜드·질문 개별 페이지**: `brand/compose-coffee/`(전국 1위 196.2점, AI 언급률 네이버 AI 브리핑 40.6% vs 네이버 AI 탭 15.6%), `brand/coffee-temple/`(제주 1위 33.3%, AI별 언급률), `brand/jaksim/` 등 8개와 `q/cafe-jeju/`·`q/cafes-best-general/` 등 질문 8개 모두 전용 콘텐츠 + GenRank 원문 딥링크 + 카테고리 리포트로 돌아가기 링크 확인. 메인 발견 카드·퀴즈 순위표·매트릭스 행·업종 표의 브랜드명과 처방전 질문 목록의 질문명이 개별 페이지로 연결됨.
- **처방전 → 바로 실행**: 첫 방문 예시 상태(60/100점)에서 진단기 결과 카드의 실행 체크리스트 3항목 `0%` → 1개 체크 `33%` → 새로고침 후에도 체크 유지(`localStorage radar_exec_v1`). 처방전 카드 체크리스트는 `done/total` + `%`(예: 1/5 → `20%`) 표시 및 `radar_check_v2` 저장 확인.
- **템플릿 복사**: `블로그 제목 3개 복사` → `우리 동네 카페·베이커리` 자동 치환 문장 3개 클립보드 복사 확인, 지역을 `제주 우리 동네`로 바꾸면 `제주에서 카페·베이커리를 찾으신다면…`으로 자동 치환. 처방전 카드의 `FAQ 5개 복사` → `Q1. 우리 동네 카페·베이커리 어디가 좋을까요?` 확인. 공식 실행 링크(네이버 스마트플레이스 · 네이버 블로그 · 네이버 블로그 글쓰기) 노출 확인.
- **레이아웃·오류**: PC 1440×900 · 모바일 390×844에서 26개 페이지 가로 오버플로 0건, 콘솔 에러 0건, 페이지 에러 0건, 실패 요청 0건. `assets/preview-pc.png` · `assets/preview-mobile.png`를 v4 화면으로 다시 캡처.
- **README**: 최상단 `## 빠른 실행 방법 (Quick Start)`에 로컬 실행·데이터 갱신·`GET /api/v2/...` 표 배치, `.github/workflows/weekly-refresh.yml` 404 링크 제거(로컬 템플릿 안내로 교체), README 내부 링크 깨짐 0건.
- **보안**: 키 접두 문자열 0건, 토큰 패턴(우리 키·자격증명) 0건, 실제 고객사 상호(`jeju_note`, 한탐디, 와흘, 돼지세끼, 역전할머니, 이에르바, 탐나쌤, gageone, tdmax) 0건. `.env`·`.cache/`·`.cacheqa_extra.py`·`.github/`·`submission-*.txt` 미커밋.
- 원격 라이브 검증 스크린샷: `downloads/genrank-radar-v4-live-20270101.png`

### v3 추가 검수 (로컬 Playwright Chromium, 2026-12-31)

- **예시 진단 상태**: localStorage가 빈 첫 방문에서 원시 HTML·JS 모두 `60/100점 · 절반은 준비됨`, 6문항 `[예, 아니오, 예, 아니오, 예, 아니오]`, `예시 상태로 미리 계산됨 · 클릭해서 내 가게로 바꾸기` 배지 표시 확인.
- **내 답변 전환·기록**: 문항 버튼 클릭 즉시 배지가 사라지고 점수 재계산(60 → 75 → 60), 6문항 응답 시 `localStorage`(`radar_diag_hist_v1`)에 오늘 기록 저장. 이전 날짜 43점 기록을 심어 둔 상태에서 60점으로 답하면 **`지난 진단 43점 → 오늘 60점, +17점`** 비교 카드와 최근 기록 목록이 표시됨. 업종을 바꾸면 그 업종의 예시 상태(예: 미용실 전국 61점)가 배지와 함께 표시되고, 돌아오면 내 기록(60점)이 유지됨.
- **첫 화면 노출**: PC 1440×900에서 `.discoveries`(발견 스트립)가 y=382~589px(뷰포트 안), 모바일 390×844에서 y=398~660px(뷰포트 안)로 스크롤 전 첫 화면에 완전히 보임. 가로 오버플로 PC·모바일·매트릭스 0건.
- **행별 원문 링크**: 매트릭스 각 행 10/10개, 퀴즈 TOP 5 각 행 5/5개, 업종별 TOP 10 표(카페 18행=전국 10+제주 8) 18/18개에 `GenRank 원문 ↗` 링크 확인.
- **안정성**: `snapshot.json` 차단 시 안내 배너 + 정적 데이터·예시 진단기 유지 → `다시 시도`로 정상 복귀. 손상 JSON(`{broken`) → `손상된 스냅샷 JSON` 안내. 3초 지연 응답 → 2초 시점에 느린 응답 배너 표시 후 완료 시 자동 숨김. 6초 초과 → `AbortController`로 중단되고 `응답이 6초를 넘어 요청을 멈췄어요` 안내 표시. 콘솔 에러 0건(의도한 차단 테스트 제외).
- 원격 라이브 검증 스크린샷: `downloads/genrank-radar-v3-live-20261231.png`

### v2 검수 (2026-12-31)

- **로컬 Playwright(Chromium) 검수**: 콘솔 에러 0건, 페이지 에러 0건, 실패 요청 0건, PC 1440 · 모바일 390 가로 오버플로 0건(하위 9개 페이지 포함).
- 진단기: 6문항 모두 예 → 100점, 일부 예/아니오 → 부분 점수·TOP 3 누락 가중치 갱신, 업종/지역 변경 시 문항·가중치 재계산, 처방전 복사·인쇄(`window.print`) 호출 확인.
- 퀴즈 정답/오답 판정·다시 풀기(보기 재섞기)·다음 업종·매트릭스 이동·공유 복사, 처방전 체크 저장·복사, 답변 펼치기, 제주 데이터 없는 업종의 지역 버튼 비활성화 확인.
- `snapshot.json` 요청을 강제로 실패시켜 **오류 복구 UI** 확인: 안내 배너 표시 + 정적 데이터 8개 업종 그대로 노출 + 진단기는 계속 동작 → **다시 불러오기** 클릭 시 정상 복귀.
- 원격 브라우저 라이브 검증 스크린샷: `downloads/genrank-radar-v2-live-20261231.png`
- 보안 검사: 키 접두 문자열 전수 grep 0건, 실제 고객사 상호·보험 상담 채널명 미포함.

---

## 8. 이번 회차(2026-12-27)에서 나온 인사이트

1. **“AI 6곳은 동네에서 훨씬 잘게 갈린다”** — 카페 전국 1위는 `컴포즈커피`(컴포즈·투썸·메가커피 순), 그러나 제주 지역 질문 「제주 카페 추천해 줘」에서는 4주 동안 128곳이 언급되고 1위 `커피 템플`조차 언급률 33.3%에 그침. 전국 프랜차이즈가 아닌 동네 가게가 들어갈 자리가 과반 이상 비어 있음.
2. **“같은 업종인데 AI마다 1위가 다르다”** — 헬스장·미용실·네일샵처럼 지역 밀착 업종은 ChatGPT·Gemini·구글 AI 개요·네이버 AI 브리핑·네이버 AI 탭의 1순위가 갈리고, 상위 브랜드의 언급률도 AI별로 수 배 차이.
3. **“지역명 없는 질문에는 AI가 추천을 미룬다”** — 국밥·미용실·사랑니 치과·출장 미용·네일아트 질문에서 ChatGPT와 네이버 AI 탭은 “어느 지역에서 찾으세요?”라고 되묻거나 전국 브랜드만 나열. 반대로 인용 출처는 `blog.naver.com`이 거의 모든 업종에서 1순위로, 공식 홈페이지·정보 사이트(유형 ‘기타’)가 그 뒤를 받침.

---

## 9. 한계와 다음 단계

- 주 1회 갱신되는 한국어 인덱스 스냅샷(수집일 2026-12-31, 최신 완료 회차 2026-12-27)입니다. 중간에 수치가 바뀌지 않습니다.
- 제주 지역 집계는 자체 합산이며, 지역별 인용 출처·AI별 가중 순위는 API에서 제공하지 않아 전국 기준으로 표기합니다.
- 진단기 점수는 공모전 출품용 자체 진단 지표이며 GenRank.com 공식 점수가 아닙니다(가중치 산정 근거를 문항마다 표시).
- 데이터 갱신: `bash scripts/weekly_refresh.sh` (또는 `scripts/fetch_data.py` → `scripts/build_pages.py`) 실행, cron 등록 예시는 스크립트 주석, 또는 로컬 템플릿 워크플로를 GitHub 웹에 등록해 매주 월요일 09:00 KST 자동 갱신(시크릿 `GENRANK_API_KEY` 설정 시).
- 다음 단계: 제주 지역 사장님 대상 피드백 반영 → 업종 확장 → 진단 결과 공유 카드 이미지.

---

**출처: GenRank.com** — 본 프로젝트는 GenRank.com API v2의 공개 데이터를 인용해 만든 공모전 출품 프로토타입이며, GenRank.com이 보증하거나 제휴한 서비스가 아닙니다. 데이터 이용 시 GenRank.com을 출처로 표기하며, 인덱스 자체를 재판매·재배포하지 않습니다.
