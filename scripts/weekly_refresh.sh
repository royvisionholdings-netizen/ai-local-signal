#!/usr/bin/env bash
# AI 사장님 레이더 — 주간 데이터 갱신 스크립트 (매주 월요일 09:00 KST 권장)
#
#   1) GenRank API v2 호출 → data/snapshot.json   (scripts/genrank_api.py → scripts/fetch_data.py)
#   2) 정적 페이지·sitemap 재생성                  (scripts/build_pages.py)
#   3) 달라진 내용이 있으면 git commit + push → GitHub Pages 자동 배포
#
# 사용법:
#   export GENRANK_API_KEY=...            # 또는 저장소 루트 .env (gitignore 대상)
#   bash scripts/weekly_refresh.sh        # 갱신 + 커밋 + 푸시
#   DRY_RUN=1 bash scripts/weekly_refresh.sh   # 갱신만 하고 커밋은 생략
#
# crontab 예시 (매주 월요일 09:00 KST = 00:00 UTC):
#   0 0 * * 1 cd /path/to/ai-local-signal && /usr/bin/env bash scripts/weekly_refresh.sh >> .cache/weekly_refresh.log 2>&1
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -z "${GENRANK_API_KEY:-}" ] && [ ! -f .env ]; then
  echo "[weekly_refresh] GENRANK_API_KEY 가 없습니다. export GENRANK_API_KEY=... 또는 .env 로 넣어 주세요." >&2
  exit 2
fi

python3 scripts/fetch_data.py
python3 scripts/build_pages.py

if [ "${DRY_RUN:-0}" = "1" ]; then
  echo "[weekly_refresh] DRY_RUN=1 — 갱신만 하고 커밋은 생략했습니다."
  exit 0
fi

git add data/snapshot.json index.html sitemap.xml \
  cafe dental gym hair jeju korean nail pet studycafe brand q assets 2>/dev/null || true

if git diff --cached --quiet; then
  echo "[weekly_refresh] 변경 없음 — 새 회차 데이터가 아직 없습니다."
  exit 0
fi

WEEK="$(python3 -c "import json;print(json.load(open('data/snapshot.json'))['week'])")"
git commit -m "🔄 AI 사장님 레이더 주간 갱신 — GenRank API v2 ${WEEK} 회차"
git push origin HEAD
echo "[weekly_refresh] 완료 — ${WEEK} 회차 커밋·푸시 (GitHub Pages 자동 배포)"
