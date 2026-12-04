#!/bin/sh
# NAS에서 실행하는 배포 스크립트.
# origin/main 커밋이 바뀐 경우에만 이미지를 다시 빌드하고 컨테이너를 교체한다.
#
# 사용 예:
#   /bin/sh /share/.../telegram_notice_bot/scripts/nas_deploy.sh
# 환경변수: REPO_DIR, BRANCH(기본 main), LOG_FILE
set -eu

REPO_DIR=${REPO_DIR:-$(cd "$(dirname "$0")/.." && pwd)}
BRANCH=${BRANCH:-main}
LOG_FILE=${LOG_FILE:-$REPO_DIR/deploy.log}

cd "$REPO_DIR"

log() {
    printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" | tee -a "$LOG_FILE"
}

# cron과 수동 실행이 겹치지 않게 막는다. (flock이 없는 환경이면 그냥 진행)
if command -v flock >/dev/null 2>&1; then
    exec 9>"$REPO_DIR/.deploy.lock"
    if ! flock -n 9; then
        log "다른 배포가 실행 중입니다. 건너뜁니다."
        exit 0
    fi
fi

if ! command -v git >/dev/null 2>&1; then
    log "ERROR: git을 찾을 수 없습니다."
    exit 1
fi

REMOTE=$(git ls-remote origin "$BRANCH" | awk 'NR==1 {print $1}')
if [ -z "$REMOTE" ]; then
    log "ERROR: origin/$BRANCH 커밋을 가져오지 못했습니다."
    exit 1
fi

LOCAL=$(git rev-parse HEAD)

# 변경이 없으면 네트워크 조회 1회로 종료 (부하 최소화)
if [ "$REMOTE" = "$LOCAL" ]; then
    exit 0
fi

log "업데이트 발견: $(echo "$LOCAL" | cut -c1-7) -> $(echo "$REMOTE" | cut -c1-7)"

if ! git fetch --quiet origin "$BRANCH"; then
    log "ERROR: git fetch 실패"
    exit 1
fi

if ! git merge --ff-only "origin/$BRANCH"; then
    log "ERROR: git merge 실패 (NAS 저장소에 로컬 변경이 있는지 확인하세요)"
    exit 1
fi

if docker compose version >/dev/null 2>&1; then
    COMPOSE="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then
    COMPOSE="docker-compose"
else
    log "ERROR: docker compose를 찾을 수 없습니다."
    exit 1
fi

log "이미지 빌드 시작"
if ! $COMPOSE build; then
    log "ERROR: 이미지 빌드 실패 (기존 컨테이너는 그대로 동작 중)"
    exit 1
fi

if ! $COMPOSE up -d; then
    log "ERROR: 컨테이너 교체 실패"
    exit 1
fi

log "배포 완료: $(git rev-parse --short HEAD)"
