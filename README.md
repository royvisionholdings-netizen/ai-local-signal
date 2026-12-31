# AI 사장님 레이더 — AI Local Signal

> **“우리 업종·우리 동네에서 AI 6곳(ChatGPT · Claude · Gemini · 구글 AI 개요 · 네이버 AI 브리핑 · 네이버 AI 탭)은 누굴 먼저 추천할까? 왜 그 가게일까?”**

GenRank.com 개발 트랙 공모전(참가번호 1167) 출품용 **정적 웹 프로토타입 v2**입니다.
순위표만 보여 주는 대시보드가 아니라, 동네 사장님이 **3분 안에 우리 가게의 AI 노출 상태를 진단하고 오늘 할 일을 갖고 나가도록** 만든 흐름입니다.

| 도구 | 하는 일 |
|---|---|
| **00 AI 추천 준비도 진단기 (0~100점)** | Hero 바로 아래 핵심 도구. 업종·지역(전국/제주)을 고르고 GenRank 실제 인용 출처·편차 수치에 근거한 6문항에 예/아니오로 답하면 실시간으로 0~100점 + 놓치고 있는 핵심 가중치 TOP 3 + 오늘 실행할 처방전 요약(복사·PDF 인쇄)이 계산됩니다 |
| **01 AI 1위 맞히기 퀴즈** | 선택한 업종(또는 제주 우리 동네)에서 AI 6곳이 가장 많이 꼽은 1위를 먼저 예측 → 정답·순위표·지난주 대비 변동 확인 → 점수·연속 정답 기록, 공유 문구 복사 |
| **02 온도차 매트릭스** | 같은 업종인데 AI 6곳이 각각 누굴 먼저 말하는지 히트맵으로 비교. “AI별 1위”, “가장 큰 온도차”, “이번 주 최고 상승” 자동 인사이트 |
| **03 인용 출처 & 사장님 처방전** | AI가 실제로 근거로 삼은 출처 도메인 TOP 8과 인용된 대표 페이지, 출처 유형 비중, 데이터에서 자동 생성한 실행 체크리스트(진행률 저장), AI 6곳의 실제 답변 비교(제주 지역 답변 포함) |

**모든 데이터의 출처: [GenRank.com](https://www.genrank.com) — 한국어 인덱스(`language=ko`), API v2.**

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

- `GENRANK_API_KEY`는 **`scripts/fetch_data.py`에서만 환경변수(또는 `.env`)로 읽습니다.**
- 브라우저 JS(`app.js`), `index.html`, `data/snapshot.json`, `README.md`, 배포 파일 어디에도 키가 들어가지 않습니다.
- `.env`와 `.cache/`는 `.gitignore`에 포함되어 커밋되지 않습니다.
- 저장소 전체 검사:

```bash
# 키 접두 문자열(문서에 안내된 3글자+밑줄, 정규식 이스케이프) 전수 검사 → 0건이어야 함
grep -rnP --exclude-dir=.cache "g\x72k_" .
grep -rn "GENRANK_API_KEY" --exclude-dir=.cache .   # scripts/fetch_data.py, .env.example, README.md 만 등장
```

---

## 4. 데이터 수집 (`scripts/fetch_data.py`)

### 요구 사항
- Python 3.9+ (표준 라이브러리만 사용, `pip install` 불필요)

### 실행
```bash
cp .env.example .env
# .env 파일에 GENRANK_API_KEY=<발급받은 키> 입력  (또는 셸 환경변수로 지정)

python3 scripts/fetch_data.py
# → data/snapshot.json 생성 (약 320 KB)
```

- `.env.example`에는 키가 아닌 **자리표시자**만 있습니다.
- 스크립트는 응답을 `.cache/api/`에 캐시합니다(30일). 새 회차로 갱신하려면 `.cache/api/`를 지우고 다시 실행하세요.
- 분당 한도(`X-RateLimit-Limit`)를 읽어 슬라이딩 창으로 간격을 조절하고, 429가 오면 `Retry-After`만큼 기다립니다.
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

### 생성 파일 구조 (v2)
```
index.html                 메인 대시보드 (진단기 + 8개 업종 전체 프리렌더)
cafe/ … nail/ index.html   업종별 SEO 랜딩 (8개)
jeju/index.html            제주 전용 SEO 랜딩
assets/og-image.png        1200×630 OG/Twitter 카드
sitemap.xml · robots.txt
styles.css · app.js · data/snapshot.json
scripts/fetch_data.py · scripts/build_pages.py · scripts/make_og.py
```

---

## 5. 로컬 실행 · 정적 페이지 빌드

`scripts/build_pages.py`가 `data/snapshot.json`을 읽어 모든 HTML·`sitemap.xml`·`robots.txt`를 **정적 프리렌더**합니다. 스냅샷을 갱신했다면 반드시 빌드를 다시 실행하세요.

```bash
cd work/genrank-radar
python3 scripts/build_pages.py      # index.html + 9개 하위 페이지 + sitemap.xml + robots.txt 생성
python3 scripts/make_og.py          # assets/og-image.png (1200×630) 재생성 (필요할 때)
python3 -m http.server 8000
# 브라우저에서 http://localhost:8000 접속
```

- 외부 CDN·폰트·라이브러리 의존성 **0** (순수 HTML/CSS/Vanilla JS + 로컬 `snapshot.json`).
- **JS 없이도 본문 데이터가 그대로 보입니다.** JS는 진단기 계산·퀴즈·업종/지역/탭 전환·체크리스트 저장·복사/인쇄만 담당합니다.
- 퀴즈 기록·처방전 체크·진단 답변·마지막 선택은 `localStorage`에 저장됩니다.
- 딥링크: `#cat=places-cafes&tab=report&region=jeju`, `#diagnose`.

---

## 6. 배포 (GitHub Pages)

```bash
git add -A && git commit -m "…" && git push origin main
# https://royvisionholdings-netizen.github.io/ai-local-signal/  (branch main / root)
```

- 배포 전 확인: `data/snapshot.json`, 프리렌더된 `index.html`·`cafe/`…`jeju/`·`styles.css`·`app.js`·`assets/og-image.png`·`sitemap.xml`·`robots.txt`. `.cache/`·`.env`·`.cacheqa_extra.py`는 올리지 마세요.
- 검증 예: `curl -s https://royvisionholdings-netizen.github.io/ai-local-signal/ | grep -c "불러오는 중"` → 0, 안에 `컴포즈커피`·`196.2`·`커피 템플`·`blog.naver.com`·`89.6%`·`genrank.com/` 포함.

---

## 7. QA 기록 (v2, 2026-12-31)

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
- 다음 단계: 제주 지역 사장님 대상 피드백 반영 → 업종 확장 → 진단 결과 공유 카드 이미지.

---

**출처: GenRank.com** — 본 프로젝트는 GenRank.com API v2의 공개 데이터를 인용해 만든 공모전 출품 프로토타입이며, GenRank.com이 보증하거나 제휴한 서비스가 아닙니다. 데이터 이용 시 GenRank.com을 출처로 표기하며, 인덱스 자체를 재판매·재배포하지 않습니다.
