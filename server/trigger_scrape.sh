#!/bin/bash
# GitHub 예약 실행이 밀릴 때를 대비해 고정 IP 서버가 15분마다 수집을 직접 시작시킨다.
# 토큰은 서버의 ~/.toss_env 에 있는 GITHUB_TOKEN 을 쓴다 (Actions 읽기·쓰기 권한 필요). 저장소에는 넣지 않는다.
# crontab: 3,18,33,48 * * * * /home/ubuntu/hotdeal/server/trigger_scrape.sh >> /home/ubuntu/trigger.log 2>&1
set -a; . "$HOME/.toss_env"; set +a
code=$(curl -sS -m 20 -o /dev/null -w '%{http_code}' -X POST \
  -H "Authorization: Bearer $GITHUB_TOKEN" -H "Accept: application/vnd.github+json" \
  https://api.github.com/repos/inves5025-create/hotdeal/actions/workflows/scrape.yml/dispatches -d '{"ref":"main"}')
echo "$(date '+%F %T') 수집 시작 요청: HTTP $code"
case "$code" in 200|204) ;; *) exit 1 ;; esac
