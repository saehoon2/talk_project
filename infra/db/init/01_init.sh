#!/bin/bash
# 컨테이너를 처음 만들 때 한 번만 실행된다 (데이터 볼륨이 비어 있을 때).
# 구성 요소별 계정 3개와 스키마 3개, 그리고 벡터 확장(pgvector)을 만든다.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<SQL
CREATE ROLE auth_user LOGIN PASSWORD '${AUTH_DB_PASSWORD}';
CREATE ROLE messaging_user LOGIN PASSWORD '${MESSAGING_DB_PASSWORD}';
CREATE ROLE agent_user LOGIN PASSWORD '${AGENT_DB_PASSWORD}';

CREATE SCHEMA auth AUTHORIZATION auth_user;
CREATE SCHEMA messaging AUTHORIZATION messaging_user;
CREATE SCHEMA agent AUTHORIZATION agent_user;

ALTER ROLE auth_user SET search_path = auth, public;
ALTER ROLE messaging_user SET search_path = messaging, public;
ALTER ROLE agent_user SET search_path = agent, public;

CREATE EXTENSION IF NOT EXISTS vector;
SQL
