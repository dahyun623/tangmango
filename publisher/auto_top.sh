#!/usr/bin/env bash
# 오늘(한국 시간) 1위 후보가 승인도 거절도 안 된 채 기다리고 있으면,
# 그 승인 대기를 취소하고 바로 인스타그램·스레드에 게시한다.
# 이미 승인됐거나(게시됨) 거절됐으면 아무것도 안 한다.
set -euo pipefail

TODAY=$(TZ=Asia/Seoul date +%F)
SLUG="${SLUG:-}"
if [ -z "$SLUG" ]; then
  SLUG=$(python3 - "$TODAY" <<'PY'
import json, pathlib, sys
today = sys.argv[1]
for p in sorted(pathlib.Path("studio/drafts").glob(f"{today}-*.json")):
    try:
        spec = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        continue
    if spec.get("rank") == 1:
        print(p.stem)
        break
PY
)
fi
[ -n "$SLUG" ] || { echo "오늘($TODAY) 1위 후보 없음"; exit 0; }
[ -d "posts/$SLUG" ] || { echo "아직 그려지지 않음: $SLUG"; exit 0; }

COMMIT=$(git log --diff-filter=A -1 --format=%H -- "studio/drafts/$SLUG.json")
read -r RUN_ID STATUS CONCLUSION < <(
  gh run list --workflow card-news.yml --commit "$COMMIT" --limit 20 \
    --json databaseId,status,conclusion,displayTitle |
  python3 -c '
import json, sys
slug = sys.argv[1]
runs = json.load(sys.stdin)
named = [r for r in runs if r["displayTitle"] == slug]
r = (named or runs or [None])[0]
print(r["databaseId"], r["status"], r["conclusion"] or "-") if r else print("- - -")
' "$SLUG"
)
echo "1위: $SLUG / 실행 $RUN_ID / 상태 $STATUS $CONCLUSION"
PENDING=$(gh api "repos/$REPO/actions/runs/$RUN_ID/pending_deployments" --jq 'length' 2>/dev/null || echo 0)
# 이미 승인했는데 인스타그램이나 스레드가 거절해서(HTTP 4xx) 못 올라갔으면, 못 올라간 곳에만 한 번 더 올린다
JOB=$(gh api "repos/$REPO/actions/runs/$RUN_ID/jobs" --jq '.jobs[]|select(.name=="publish" and .conclusion=="failure")|.id' 2>/dev/null | head -1 || true)
if [ "$PENDING" = "0" ] && [ -n "$JOB" ]; then
  WHY=$(gh api "repos/$REPO/check-runs/$JOB/annotations" --jq '.[].message' || true)
  IG=$(grep -cE '인스타그램 게시 실패: .*HTTP 4[0-9][0-9]' <<<"$WHY" || true)
  TH=$(grep -cE '스레드 게시 실패: .*HTTP 4[0-9][0-9]' <<<"$WHY" || true)
  if [ "$IG" = "0" ] && [ "$TH" = "0" ]; then
    # 승인·거절 기록이 없으면 게시 단계는 승인을 기다리다 끝난 것(아무 데도 안 올라감) → 아래에서 처음부터 게시
    REVIEWED=$(gh api "repos/$REPO/actions/runs/$RUN_ID/approvals" --jq 'length' 2>/dev/null || echo "?")
    if [ "$REVIEWED" != "0" ]; then echo "::error::게시에 실패했는데 다시 올려도 되는지 알 수 없어서 그대로 둠"; exit 1; fi
    echo "승인 기록 없이 게시 단계가 끝남(게시 시도 없음) → 처음부터 게시"
    PENDING=fresh
  else
    ONLY=all; [ "$TH" = "0" ] && ONLY=instagram; [ "$IG" = "0" ] && ONLY=threads
    echo "못 올라간 곳에 다시 게시: $ONLY"
    if [ "${DRY_RUN:-false}" = "true" ]; then echo "시험 실행이라 게시는 하지 않음"; exit 0; fi
    SHA=$(git rev-parse HEAD) python3 publisher/publish.py "posts/$SLUG" "$ONLY"
    exit 0
  fi
fi
if [ "$PENDING" = "0" ]; then
  echo "승인 대기가 아니라(이미 승인·거절됨) 그대로 둠"
  exit 0
fi

# 기다리는 사이에 먼데이 앱에서 자동 게시를 껐으면 올리지 않는다
STATE=$(gh api "repos/$REPO/actions/workflows/auto-top.yml" --jq .state || echo active)
if [ "$STATE" != "active" ]; then echo "자동 게시가 꺼져 있어서 그대로 둠"; exit 0; fi

if [ "$PENDING" != "fresh" ]; then gh run cancel "$RUN_ID"; fi
if [ "${DRY_RUN:-false}" = "true" ]; then
  echo "시험 실행이라 게시는 하지 않음"
  exit 0
fi
SHA=$(git rev-parse HEAD) python3 publisher/publish.py "posts/$SLUG"
