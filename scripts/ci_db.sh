#!/bin/bash
# GitHub Actions의 빈 DB에 계정·스키마·표를 만든다 (내 컴퓨터에서는 쓰지 않는다).
set -euo pipefail

bash infra/db/init/01_init.sh

run() { # run 계정 비밀번호 파일…: 그 계정으로 SQL 파일을 차례로 실행
  local user=$1 password=$2
  shift 2
  for file in "$@"; do
    PGPASSWORD=$password psql -v ON_ERROR_STOP=1 -q -U "$user" -d "$POSTGRES_DB" -f "$file"
  done
}

run auth_user "$AUTH_DB_PASSWORD" infra/db/auth/*.sql
run messaging_user "$MESSAGING_DB_PASSWORD" infra/db/messaging/*.sql
run agent_user "$AGENT_DB_PASSWORD" infra/db/agent/*.sql
